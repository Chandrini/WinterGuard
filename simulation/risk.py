"""Deterministic physics-based risk assessment and intervention comparison (no ML)."""
from dataclasses import dataclass, field
from functools import lru_cache
from math import isfinite
from enum import Enum

from physics.data import DataClass, UnavailableResult

from .engine import CoupledScenarioComparison, HansvilleScenarioResult, LabExperiment, ScenarioId


NUMERICAL_RELATIVE_TOLERANCE = 1e-9


class RiskOutcome(str, Enum):
    """Four distinct operational risk outcomes preserved per CONSTRAINTS.md.

    Tiers: MONITOR_NOMINAL = nominal, ELEVATED_COMPONENT_WATCH = watch,
    CRITICAL_OUTAGE_OR_RESTRICTION = intervention advised, UNCERTAIN_DATA_HOLD = uncertain.
    """

    MONITOR_NOMINAL = "MONITOR_NOMINAL"
    UNCERTAIN_DATA_HOLD = "UNCERTAIN_DATA_HOLD"
    ELEVATED_COMPONENT_WATCH = "ELEVATED_COMPONENT_WATCH"
    CRITICAL_OUTAGE_OR_RESTRICTION = "CRITICAL_OUTAGE_OR_RESTRICTION"


TIER_BY_OUTCOME = {
    RiskOutcome.MONITOR_NOMINAL: "nominal",
    RiskOutcome.ELEVATED_COMPONENT_WATCH: "watch",
    RiskOutcome.CRITICAL_OUTAGE_OR_RESTRICTION: "intervention",
    RiskOutcome.UNCERTAIN_DATA_HOLD: "uncertain",
}


@dataclass(frozen=True)
class RiskThresholds:
    """HYPOTHETICAL configurable screening thresholds (no site-defined alarm limits exist).

    These are review defaults for the synthetic/sensitivity demonstrations, not
    validated alarm thresholds. Physical criteria (suction lost, ice present, wall
    below freezing) are fixed by physics and are not configurable here.
    """

    suction_margin_loss_watch_fraction: float = 0.05
    suction_margin_loss_intervention_fraction: float = 0.5
    water_inventory_increase_watch_fraction: float = 0.10
    water_inventory_increase_watch_min_kg: float = 1e-3
    wall_cooling_watch_k: float = 2.0
    flow_area_loss_watch_fraction: float = 0.25
    flow_area_loss_intervention_fraction: float = 0.5
    tank_days_to_capacity_watch: float = 90.0
    component_dp_increase_watch_fraction: float = 0.25
    basis: str = "HYPOTHETICAL_CONFIGURABLE"


DEFAULT_THRESHOLDS = RiskThresholds()


@dataclass(frozen=True)
class RiskCriterion:
    criterion_id: str
    status: str  # TRIGGERED_WATCH | TRIGGERED_INTERVENTION | CLEAR | UNEVALUABLE
    value: float | None
    threshold: float | None
    threshold_basis: str  # PHYSICAL | HYPOTHETICAL_CONFIGURABLE
    explanation: str


@dataclass(frozen=True)
class RiskAssessment:
    """Deterministic engineering risk evaluation without invented probabilities or ML."""

    scenario_id: ScenarioId
    facility_id: str
    outcome: RiskOutcome
    drivers: tuple[str, ...]
    uncertainty_notes: tuple[str, ...]
    withheld_actions: tuple[str, ...]
    data_class: DataClass
    tier: str = ""
    criteria: tuple[RiskCriterion, ...] = ()
    evidence_coverage: dict = field(default_factory=dict)


@dataclass(frozen=True)
class InterventionOption:
    """Ranked hypothetical intervention accounting for feasibility and spent energy."""

    action_id: str
    rank: int
    feasible: bool
    spent_energy_j: float
    cumulative_energy_j: float
    expected_effect: str
    withheld_reason: str | None
    deprioritized_due_to_prior_ineffectiveness: bool
    data_class: DataClass


@dataclass(frozen=True)
class InterventionComparison:
    """Ranked hypothetical actions accounting for prior ineffective actions and energy."""

    scenario_id: ScenarioId
    facility_id: str
    options: tuple[InterventionOption, ...]
    total_prior_spent_energy_j: float
    expiry_note: str
    data_class: DataClass


def _combine(criteria: list[RiskCriterion]) -> RiskOutcome:
    """Intervention dominates; otherwise any unevaluable criterion holds; then watch; else nominal."""
    statuses = {c.status for c in criteria}
    if "TRIGGERED_INTERVENTION" in statuses:
        return RiskOutcome.CRITICAL_OUTAGE_OR_RESTRICTION
    if "UNEVALUABLE" in statuses:
        return RiskOutcome.UNCERTAIN_DATA_HOLD
    if "TRIGGERED_WATCH" in statuses:
        return RiskOutcome.ELEVATED_COMPONENT_WATCH
    return RiskOutcome.MONITOR_NOMINAL


def _assessment(result, criteria, *, unavailable, masked=(), withheld=(), data_class=DataClass.SIMULATED,
                comprehensive=False, extra_notes=()) -> RiskAssessment:
    outcome = _combine(criteria)
    drivers = tuple(c.explanation for c in criteria if c.status.startswith("TRIGGERED"))
    held = tuple(c.explanation for c in criteria if c.status == "UNEVALUABLE")
    if not drivers:
        drivers = held or ("No screening criterion triggered within the evaluated scope",)
    withheld_actions = list(withheld)
    if any(c.criterion_id == "freeze_margin_evidence" and c.status == "UNEVALUABLE" for c in criteria):
        withheld_actions += ["targeted_heating_advice", "freeze_clearance"]
    if outcome == RiskOutcome.UNCERTAIN_DATA_HOLD:
        withheld_actions += ["targeted_pipe_heating", "incident_clearance"]
    return RiskAssessment(
        scenario_id=result.scenario_id,
        facility_id=result.facility_id,
        outcome=outcome,
        drivers=drivers,
        uncertainty_notes=tuple(dict.fromkeys([*unavailable, *held, *extra_notes])),
        withheld_actions=tuple(dict.fromkeys(withheld_actions)),
        data_class=data_class,
        tier=TIER_BY_OUTCOME[outcome],
        criteria=tuple(criteria),
        evidence_coverage={
            "comprehensive_assessment": comprehensive,
            "unavailable_capabilities": list(unavailable),
            "masked_measurements": [f"{a}:{f}" for a, f in masked],
            "unevaluable_criteria": [c.criterion_id for c in criteria if c.status == "UNEVALUABLE"],
            "threshold_basis": DEFAULT_THRESHOLDS.basis,
            "note": "A nominal outcome covers only the evaluated criteria; it is not a comprehensive facility assessment.",
        },
    )


def _hansville_criteria(result: HansvilleScenarioResult, th: RiskThresholds) -> list[RiskCriterion]:
    sens = result.simulated_sensitivity
    diag = result.derived_diagnostics
    out: list[RiskCriterion] = []
    if isinstance(diag.get("q4_inlet_freeze_margin_k"), UnavailableResult):
        out.append(RiskCriterion("freeze_margin_evidence", "UNEVALUABLE", None, None, "PHYSICAL",
                                 "Inlet temperature measurement masked/missing; freeze margin cannot be evaluated"))
    if "hypothetical_suction_fraction" in sens:
        frac = float(sens["hypothetical_suction_fraction"])
        status = "TRIGGERED_INTERVENTION" if frac == 0.0 else ("TRIGGERED_WATCH" if frac < 1.0 else "CLEAR")
        out.append(RiskCriterion("blower_suction_remaining_fraction", status, frac, 0.0, "PHYSICAL",
                                 f"Hypothetical blower suction reduced to {frac * 100:.0f}%"))
    if "simulated_days_to_tank_capacity" in sens:
        days = sens["simulated_days_to_tank_capacity"]
        if days is None:
            out.append(RiskCriterion("tank_days_to_capacity", "UNEVALUABLE", None, th.tank_days_to_capacity_watch,
                                     th.basis, "Tank time-to-capacity unavailable"))
        else:
            out.append(RiskCriterion(
                "tank_days_to_capacity", "TRIGGERED_WATCH" if days <= th.tank_days_to_capacity_watch else "CLEAR",
                float(days), th.tank_days_to_capacity_watch, th.basis,
                f"Hypothetical fill rate reaches tank capacity in {days:.1f} days"))
    if "hypothetical_ambient_c" in sens:
        amb = float(sens["hypothetical_ambient_c"])
        out.append(RiskCriterion("hypothetical_ambient_below_freezing", "TRIGGERED_WATCH" if amb < 0.0 else "CLEAR",
                                 amb, 0.0, "PHYSICAL",
                                 f"Hypothetical ambient {amb:.1f} C is below the freezing point of condensate"))
    if isinstance(sens.get('dp_restricted_pa'), UnavailableResult):
        out.append(RiskCriterion('component_dp_increase_fraction', 'UNEVALUABLE', None, None, 'PHYSICAL',
                                 'Pressure-drop comparison withheld: no identified gas mixture'))
    elif "dp_restricted_pa" in sens and "dp_unrestricted_pa" in sens and sens["dp_unrestricted_pa"]:
        ratio = float(sens["dp_restricted_pa"]) / float(sens["dp_unrestricted_pa"]) - 1.0
        out.append(RiskCriterion(
            "component_dp_increase_fraction", "TRIGGERED_WATCH" if ratio >= th.component_dp_increase_watch_fraction else "CLEAR",
            ratio, th.component_dp_increase_watch_fraction, th.basis,
            f"Imposed hypothetical restriction raises component pressure drop by {ratio * 100:.0f}%"))
    return out


def _coupled_criteria(result: CoupledScenarioComparison, th: RiskThresholds) -> list[RiskCriterion]:
    """Criteria evaluated only from simulated observable snapshots (never hidden state)."""
    base_obs, dis_obs = result.baseline_observations, result.disrupted_observations
    out: list[RiskCriterion] = []

    def value(obs, asset, fld):
        return obs.get(asset, {}).get(fld)

    for node in sorted(n for n, v in dis_obs.items() if "pressure_abs_pa" in v):
        p_dis, p_base = value(dis_obs, node, "pressure_abs_pa"), value(base_obs, node, "pressure_abs_pa")
        if node in ("blower",) or p_base is None:
            continue
        if p_dis is None:
            out.append(RiskCriterion(f"suction:{node}", "UNEVALUABLE", None, None, "PHYSICAL",
                                     f"{node} pressure measurement unavailable"))
            continue
        atm_base = value(base_obs, node, 'atmospheric_pa')
        atm_dis = value(dis_obs, node, 'atmospheric_pa')
        if atm_base is None or atm_dis is None:
            out.append(RiskCriterion(f'suction:{node}', 'UNEVALUABLE', None, None, 'PHYSICAL',
                                     f'{node} local atmospheric reference unavailable'))
            continue
        margin_base, margin_dis = atm_base - p_base, atm_dis - p_dis
        if margin_dis <= 0.0 < margin_base:
            out.append(RiskCriterion(f"suction:{node}", "TRIGGERED_INTERVENTION", margin_dis, 0.0, "PHYSICAL",
                                     f"Suction lost at {node}: {-margin_dis:.1f} Pa above the atmospheric reference"))
            continue
        loss = (margin_base - margin_dis) / margin_base if margin_base > 0.0 else 0.0
        status = ("TRIGGERED_INTERVENTION" if loss >= th.suction_margin_loss_intervention_fraction
                  else "TRIGGERED_WATCH" if loss >= th.suction_margin_loss_watch_fraction else "CLEAR")
        out.append(RiskCriterion(f"suction:{node}", status, loss, th.suction_margin_loss_watch_fraction, th.basis,
                                 f"Suction margin at {node} reduced by {loss * 100:.1f}% ({margin_base - margin_dis:.3g} Pa)"))

    pipes = sorted(a for a, v in dis_obs.items() if "wall_c" in v)
    for pid in pipes:
        t_dis, t_base = value(dis_obs, pid, "wall_c"), value(base_obs, pid, "wall_c")
        if t_dis is None or t_base is None:
            out.append(RiskCriterion(f"wall_temperature:{pid}", "UNEVALUABLE", None, th.wall_cooling_watch_k, th.basis,
                                     f"{pid} wall temperature measurement unavailable; thermal assessment withheld"))
            continue
        cooling = t_base - t_dis
        crossed = t_dis < 0.0 <= t_base
        status = "TRIGGERED_WATCH" if (cooling >= th.wall_cooling_watch_k or crossed) else "CLEAR"
        out.append(RiskCriterion(f"wall_temperature:{pid}", status, cooling, th.wall_cooling_watch_k,
                                 "PHYSICAL" if crossed else th.basis,
                                 f"{pid} wall cooled by {cooling:.2f} K" + (" and crossed below 0 C" if crossed else "")))

    state_d = result.disrupted_steps[-1].state
    state_b = result.baseline_steps[-1].state
    # Liquid/ice inventory and flow-area are simulated level/geometry estimates (labelled SIMULATED).
    def water(state):
        return (sum(state.freezing.liquid_mass_kg.values()) + sum(state.freezing.ice_mass_kg.values())
                + sum(state.condensate.drain_mass_kg.values()))
    w_b, w_d = water(state_b), water(state_d)
    inc = w_d - w_b
    frac = inc / w_b if w_b > 0.0 else (float("inf") if inc > 0.0 else 0.0)
    out.append(RiskCriterion(
        "retained_water_increase",
        "TRIGGERED_WATCH" if inc >= th.water_inventory_increase_watch_min_kg and frac >= th.water_inventory_increase_watch_fraction else "CLEAR",
        inc, th.water_inventory_increase_watch_fraction, th.basis,
        f"Retained water inventory changed by {inc:.4g} kg ({frac * 100:.1f}% of baseline)"))
    ice = sum(state_d.freezing.ice_mass_kg.values())
    out.append(RiskCriterion("ice_present", "TRIGGERED_WATCH" if ice > 0.0 else "CLEAR", ice, 0.0, "PHYSICAL",
                             f"Simulated ice inventory {ice:.4g} kg present; blockage is not inferred from ice alone"))
    for pid, a_eff in state_d.freezing.effective_flow_area_m2.items():
        a_bore = 3.141592653589793 * float(next(p for p in result_pipes(result) if p["id"] == pid)["id_m"]) ** 2 / 4.0
        loss = 1.0 - min(a_eff, state_d.freezing.pool_min_effective_area_m2.get(pid, a_eff)) / a_bore
        if loss > 0.0:
            out.append(RiskCriterion(
                f"flow_area_loss:{pid}",
                "TRIGGERED_INTERVENTION" if loss >= th.flow_area_loss_intervention_fraction
                else "TRIGGERED_WATCH" if loss >= th.flow_area_loss_watch_fraction else "CLEAR",
                loss, th.flow_area_loss_watch_fraction, th.basis,
                f"{pid} minimum open flow area reduced by {loss * 100:.0f}% by retained liquid/ice"))
    return out


@lru_cache(maxsize=1)
def _synthetic_pipes():
    from physics.network.partial import build_synthetic_regression_facility
    return tuple(build_synthetic_regression_facility().raw_facility["pipes"])


def result_pipes(result: CoupledScenarioComparison):
    return _synthetic_pipes()


def assess_risk(result: HansvilleScenarioResult | CoupledScenarioComparison,
                thresholds: RiskThresholds = DEFAULT_THRESHOLDS) -> RiskAssessment:
    """Classify deterministic, uncertainty-aware risk from evaluated physical criteria."""
    if isinstance(result, HansvilleScenarioResult):
        unavailable = [u.subject for u in result.unavailable_calculations]
        return _assessment(
            result, _hansville_criteria(result, thresholds), unavailable=unavailable,
            withheld=("network_wide_blockage_or_control_advice",),
            data_class=DataClass.DERIVED if not result.simulated_sensitivity.get("scope") else DataClass.SIMULATED,
            extra_notes=("Hansville component-level diagnostics only; network-wide state is UNAVAILABLE",),
        )
    if isinstance(result, CoupledScenarioComparison):
        unavailable = [u.subject for u in result.unavailable_outputs]
        if not result.baseline_steps or not result.baseline_steps[-1].converged:
            crit = [RiskCriterion("intact_baseline", "UNEVALUABLE", None, None, "PHYSICAL",
                                  "Intact baseline unavailable; no disrupted comparison is valid")]
            return _assessment(result, crit, unavailable=unavailable + ["baseline_solver_unavailable"],
                               withheld=("automated_forecast",))
        if not result.disrupted_steps or not result.disrupted_steps[-1].converged:
            crit = [RiskCriterion("disrupted_solution", "UNEVALUABLE", None, None, "PHYSICAL",
                                  "Coupled solver unavailable/non-convergent or state rejected for the disrupted case")]
            return _assessment(result, crit, unavailable=unavailable + ["solver_unavailable"],
                               withheld=("automated_forecast",))
        return _assessment(result, _coupled_criteria(result, thresholds), unavailable=unavailable,
                           masked=result.masked_measurements,
                           extra_notes=("Synthetic regression comparison only; thresholds are hypothetical and configurable",))
    raise ValueError("unsupported scenario result type")


def compare_interventions(
    result: HansvilleScenarioResult | CoupledScenarioComparison,
    *,
    prior_ineffective_actions: tuple[str, ...] = (),
    prior_spent_energy_j: float = 0.0,
) -> InterventionComparison:
    """Rank permitted hypothetical options, accounting for spent energy and ineffective trials."""
    prior_energy = float(prior_spent_energy_j)
    if not isfinite(prior_energy) or prior_energy < 0.0:
        raise ValueError("prior_spent_energy_j must be finite and non-negative")
    risk = assess_risk(result)
    ineffective = set(prior_ineffective_actions)
    missing_thermal_evidence = risk.outcome == RiskOutcome.UNCERTAIN_DATA_HOLD or isinstance(
        result, HansvilleScenarioResult
    )

    raw_candidates: list[tuple[str, float, str, str | None]] = []
    if result.scenario_id == LabExperiment.SHUTDOWN:
        raw_candidates = [
            ("inspect_blower_compound_power_and_valves", 0.0,
             "Review blower status and vent boundary; no restart authorized.", None),
        ]
    elif result.scenario_id == ScenarioId.SCENARIO_4_BLOWER_FAILURE:
        raw_candidates = [
            ("restore_or_switch_blower", 1.5e6, "Review restoration only if redundancy and safe access are verified.", None),
            ("inspect_blower_compound_power_and_valves", 0.0, "Verify electrical/VFD/valve status at BLOWER-COMP.", None),
            ("adjust_extraction_valve", 0.0, "Review remaining suction and valve constraints. No adjustment authorized.", None),
        ]
    elif result.scenario_id == ScenarioId.SCENARIO_5_TEMP_SENSOR_FAILURE:
        raw_candidates = [
            ("inspect_and_restore_temperature_sensor", 0.0, "Restore missing temperature telemetry before thermal actions.", None),
            ("maintain_ordinary_monitoring", 0.0, "Continue gas/vacuum monitoring independently.", None),
            (
                "targeted_pipe_heating",
                5.0e5,
                "Targeted external warming",
                "Withheld: missing temperature sensor evidence prohibits heating advice.",
            ),
        ]
    elif result.scenario_id in (ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION, ScenarioId.SCENARIO_3_ICE_RESTRICTION, ScenarioId.SCENARIO_2_EXTREME_COLD):
        heating_withheld = (
            "Withheld: Hansville pipe wall/cover properties and thermal profile are UNAVAILABLE."
            if missing_thermal_evidence
            else "Withheld: verified heating equipment and safety bounds are unavailable."
        )
        raw_candidates = [
            ("inspect_drain_trap_and_sump", 0.0, "Field check condensate trap/sump drainage without assuming blockage.", None),
            ("schedule_vac_truck_haul", 0.0, "Review haul feasibility subject to storage, access and operator checks.", None),
            ("targeted_pipe_heating", 5.0e5, "Thermal review only. No heating authorization.", heating_withheld),
        ]
    else:
        raw_candidates = [
            ("continue_ordinary_monitoring", 0.0, "Retain ordinary measurement and quality logging.", None),
            ("verify_missing_field_records", 0.0, "Collect calibration SOPs and missing survey data.", None),
        ]

    # Sort: feasible first, non-ineffective before prior ineffective, lower energy first
    ordered = sorted(
        raw_candidates,
        key=lambda item: (
            item[3] is not None,
            item[0] in ineffective,
            item[1],
        ),
    )
    options = tuple(
        InterventionOption(
            action_id=action_id,
            rank=idx + 1,
            feasible=(withheld_reason is None),
            spent_energy_j=energy_j,
            cumulative_energy_j=prior_energy + energy_j,
            expected_effect=effect,
            withheld_reason=withheld_reason,
            deprioritized_due_to_prior_ineffectiveness=(action_id in ineffective),
            data_class=DataClass.SIMULATED,
        )
        for idx, (action_id, energy_j, effect, withheld_reason) in enumerate(ordered)
    )
    return InterventionComparison(
        scenario_id=result.scenario_id,
        facility_id=result.facility_id,
        options=options,
        total_prior_spent_energy_j=prior_energy,
        expiry_note="Hypothetical advisory ranking only; expires upon new observation or state change; never auto-executes.",
        data_class=DataClass.SIMULATED,
    )
