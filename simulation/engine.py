"""Shared winter scenario engine (Scenarios 0-5) for Hansville sensitivity & synthetic regression."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum

from physics.condensate import (
    hansville_condensate_inventory_summary,
    hansville_single_point_saturation_limits,
    saturation_vapour_pressure_pa,
)
from physics.data import DataClass, MeasurementStatus, TrackedQuantity, UnavailableResult, not_available
from physics.data.units import INH2O_4C_TO_PA
from physics.data.weather import HYPOTHETICAL_SENSITIVITY_TAG, WeatherObservation, WeatherSeries
from physics.freezing import ICE_FREEZE_TEMP_K, hansville_freeze_margin_diagnostics
from physics.gas import (
    GasComposition,
    compute_gas_properties,
    compute_wellhead_pressure_diagnostics,
    simulate_component_hydraulic_sensitivity,
)
from physics.gas.scenario_composition import identified_dry_mix, independent_test_mix, raw_percentages
from physics.network.atmosphere import node_atmospheres
from physics.network.coupled import CoupledState, CoupledStepResult, step_coupled
from physics.network.partial import (
    CapabilityMatrix,
    PartialFacility,
    SyntheticRegressionFacility,
    assess_capabilities,
    build_hansville_partial_facility,
    build_synthetic_regression_facility,
)
from physics.condensate.film import SYNTHETIC_FILM
from physics.thermal.radiation import RadiationBoundary
from physics.thermal import extract_blower_temp_rises, screen_hansville_thermal_records


class LabExperiment(str, Enum):
    SHUTDOWN = 'lab_blower_shutdown_transition'


class ScenarioId(str, Enum):
    """Approved Phase 2 winter scenario suite."""

    SCENARIO_0_NORMAL_WINTER_BASELINE = "scenario_0_normal_winter_baseline"
    SCENARIO_1_CONDENSATE_ACCUMULATION = "scenario_1_condensate_accumulation"
    SCENARIO_2_EXTREME_COLD = "scenario_2_extreme_cold"
    SCENARIO_3_ICE_RESTRICTION = "scenario_3_ice_restriction"
    SCENARIO_4_BLOWER_FAILURE = "scenario_4_blower_failure"
    SCENARIO_5_TEMP_SENSOR_FAILURE = "scenario_5_temp_sensor_failure"


@dataclass(frozen=True)
class HansvilleScenarioResult:
    """Provenance-separated Hansville component sensitivity & baseline diagnostic result."""

    scenario_id: ScenarioId
    facility_id: str
    quarter_anchor: str
    scope: str
    real_anchors: dict[str, object]
    derived_diagnostics: dict[str, object]
    generated_inputs: tuple[object, ...]
    simulated_sensitivity: dict[str, object]
    unavailable_calculations: tuple[UnavailableResult, ...]
    limitations: str


@dataclass(frozen=True)
class CoupledScenarioComparison:
    """Baseline vs disrupted comparison on SyntheticRegressionFacility."""

    scenario_id: ScenarioId | LabExperiment
    facility_id: str
    baseline_steps: tuple[CoupledStepResult, ...]
    disrupted_steps: tuple[CoupledStepResult, ...]
    pressure_deltas_pa: dict[str, float]
    flow_deltas_kg_s: dict[str, float]
    unaffected_branch_preserved: bool
    missing_sensor_masked: bool
    unavailable_outputs: tuple[UnavailableResult, ...]
    data_class: DataClass
    baseline_observations: dict = field(default_factory=dict)
    disrupted_observations: dict = field(default_factory=dict)
    masked_measurements: tuple = ()
    hypothetical_inputs: dict = field(default_factory=dict)
    scenario_label: str = ""


def generate_hypothetical_weather_series(
    *,
    start_utc: datetime,
    hours: int,
    air_temps_c: tuple[float, ...],
    wind_m_s: float = 5.0,
    barometric_pa: float | None = None,
    method_id: str = "step-hypothetical-sensitivity-v1",
) -> WeatherSeries:
    """Generate explicitly labelled hypothetical sensitivity weather (never REAL or quarterly-derived)."""
    if hours <= 0 or len(air_temps_c) != hours:
        raise ValueError("air_temps_c length must match hours > 0")
    if start_utc.tzinfo != timezone.utc:
        raise ValueError("start_utc must use timezone.utc")
    lim = (
        f"{HYPOTHETICAL_SENSITIVITY_TAG}: Controlled synthetic weather trajectory for scenario sensitivity "
        "testing only; not historical NOAA/NWS weather and not derived from quarterly landfill data."
    )
    obs = []
    for i, t_c in enumerate(air_temps_c):
        dt = start_utc + timedelta(hours=i)
        bp = (
            TrackedQuantity(value=float(barometric_pa), unit="Pa", data_class=DataClass.GENERATED)
            if barometric_pa is not None
            else not_available("Pa", data_class=DataClass.GENERATED)
        )
        obs.append(
            WeatherObservation(
                station_id="HYPOTHETICAL-SENSITIVITY",
                source="simulation.engine.generate_hypothetical_weather_series",
                utc=dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                observed_at=dt,
                data_class=DataClass.GENERATED,
                air_temp_c=TrackedQuantity(value=float(t_c), unit="degC", data_class=DataClass.GENERATED),
                barometric_pa=bp,
                wind_m_s=TrackedQuantity(value=float(wind_m_s), unit="m/s", data_class=DataClass.GENERATED),
                rh_fraction=not_available("1", data_class=DataClass.GENERATED),
                snow_depth_m=TrackedQuantity(value=0.0, unit="m", data_class=DataClass.GENERATED),
                method_id=method_id,
                limitations=lim,
            )
        )
    return WeatherSeries(
        station_id="HYPOTHETICAL-SENSITIVITY",
        source="simulation.engine.generate_hypothetical_weather_series",
        data_class=DataClass.GENERATED,
        observations=tuple(obs),
        limitations=lim,
    )


def run_hansville_scenario(
    scenario_id: ScenarioId,
    partial: PartialFacility | None = None,
    matrix: CapabilityMatrix | None = None,
    *,
    quarter_anchor: str = "Q4_2024",
    hypothetical_params: dict | None = None,
    hypothetical_dry_fractions: dict | None = None,
) -> HansvilleScenarioResult:
    """Execute Scenarios 0-5 anchored on Hansville REAL data with component sensitivity only."""
    fac = build_hansville_partial_facility() if partial is None else partial
    mat = assess_capabilities(fac) if matrix is None else matrix
    params = dict(hypothetical_params or {})

    inlet = next(b for b in fac.dataset.blowers if b.quarter == quarter_anchor and b.port == "Blower Inlet")
    outlet = next(b for b in fac.dataset.blowers if b.quarter == quarter_anchor and b.port == "Blower Outlet")
    tank_q4 = next(
        c for c in fac.dataset.condensate
        if c.asset_id == "COND-TANK-1" and c.quarter == "Q4_2024" and c.observation_date == "2024-12-26"
    )
    r9_anchor = next(w for w in fac.dataset.wells if w.quarter == quarter_anchor and w.asset_id == "R-9")

    real_anchors: dict[str, object] = {
        "blower_inlet": {
            "quarter": inlet.quarter,
            "measurement_datetime": inlet.measurement_datetime,
            "active_blowers_count": inlet.active_blowers_count,
            "gas_temp_c": inlet.gas_temp_c,
            "analyzer_percentages": raw_percentages(inlet),
            "system_pressure_pa": inlet.system_pressure_pa,
            "flow_rate_scfm": inlet.flow_rate_scfm,
            "citation": inlet.citation,
        },
        "blower_outlet": {
            "measurement_datetime": outlet.measurement_datetime,
            "gas_temp_c": outlet.gas_temp_c,
            "observed_temp_rise_k": outlet.observed_temp_rise_k,
            "citation": outlet.citation,
        },
        "condensate_tank": {
            "observation_date": tank_q4.observation_date,
            "capacity_m3": tank_q4.capacity_m3,
            "observed_volume_m3": tank_q4.observed_volume_m3,
            "observed_fill_fraction": tank_q4.observed_fill_fraction,
            "citation": tank_q4.citation,
        },
        "r9_wellhead_anchor": {
            "measurement_datetime": r9_anchor.measurement_datetime,
            "wellhead_temp_c": r9_anchor.wellhead_temp_c,
            "quality_flags": r9_anchor.quality_flags,
        },
    }

    pressure_diags, _ = compute_wellhead_pressure_diagnostics(fac, mat)
    temp_rises = extract_blower_temp_rises(fac)
    screening = screen_hansville_thermal_records(fac)
    sat_limits = hansville_single_point_saturation_limits(fac)
    cond_summary = hansville_condensate_inventory_summary(fac, mat)
    freeze_margins, ice_unavail = hansville_freeze_margin_diagnostics(fac, mat)

    unavail_list: list[UnavailableResult] = [
        mat.require("spatial_pipe_network_hydraulics"),
        mat.require("spatial_pipe_wall_and_soil_thermal_profile"),
        cond_summary.actual_condensation_rate_result,
        cond_summary.sump_s2_volume_result,
        ice_unavail,
        mat.require("network_wide_winter_scenario_prediction"),
    ]

    derived_diagnostics: dict[str, object] = {
        "wellhead_pressure_diagnostics_available": sum(1 for d in pressure_diags if not isinstance(d, UnavailableResult)),
        "blower_observed_temp_rises_count": len(temp_rises),
        "thermal_records_screened": len(screening),
        "single_point_saturation_limits_count": len(sat_limits),
        "freeze_margin_records_count": len(freeze_margins),
        "q4_inlet_freeze_margin_k": inlet.gas_temp_k.value - ICE_FREEZE_TEMP_K,
        "q4_inlet_psat_pa": saturation_vapour_pressure_pa(inlet.gas_temp_c.value),
    }

    generated_inputs: list[object] = []
    simulated_sensitivity: dict[str, object] = {}
    gp_hyp = None
    mixture_context = None
    if scenario_id in (ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION, ScenarioId.SCENARIO_3_ICE_RESTRICTION):
        identified = identified_dry_mix(fac, mat, inlet)
        mix = (identified if hypothetical_dry_fractions is None else independent_test_mix(hypothetical_dry_fractions))
        mixture_context = dict(site_composition=identified, inlet_record_time=inlet.measurement_datetime,
                               nitrogen_measured=False, component_mixture=mix,
                               assumed_pressure_pa=100000., pressure_basis='SIMULATED component boundary',
                               temperature=inlet.gas_temp_k,
                               evidence=tuple(mat.evidence_by_claim.values()),
                               basis=('source-documented speciation and moisture basis required' if hypothetical_dry_fractions is None
                                      else 'Independent SIMULATED dry test recipe; every species, including N2, is an assumption, not site evidence'))
        if isinstance(mix, UnavailableResult):
            unavail_list.append(mix)
        else:
            gp_hyp = compute_gas_properties(mix, inlet.gas_temp_k.value, 100000., data_class=DataClass.SIMULATED)

    if scenario_id == ScenarioId.SCENARIO_0_NORMAL_WINTER_BASELINE:
        simulated_sensitivity = {
            "mode": "BASELINE_DIAGNOSTIC_SUMMARY",
            "data_class": DataClass.DERIVED,
            "note": "Baseline uses REAL Hansville anchors and DERIVED diagnostics; network predictions remain UNAVAILABLE.",
        }
    elif scenario_id == ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION:
        hyp_rate_gal_day = float(params.get("hypothetical_tank_rate_gal_day", 15.0))
        # D11: capacity and observed volume come from the REAL tank record, not constants.
        gal_m3 = 0.003785411784
        cap_q, vol_q = tank_q4.capacity_m3, tank_q4.observed_volume_m3
        if cap_q.status == MeasurementStatus.AVAILABLE and vol_q.status == MeasurementStatus.AVAILABLE:
            capacity_gal = cap_q.value / gal_m3
            remaining_gal = (cap_q.value - vol_q.value) / gal_m3
            days_to_full = remaining_gal / hyp_rate_gal_day if hyp_rate_gal_day > 0.0 else None
        else:
            capacity_gal = remaining_gal = days_to_full = None
            unavail_list.append(UnavailableResult(
                subject="COND-TANK-1:days_to_capacity",
                reason="Tank capacity or observed volume unavailable in the reference record.",
                missing_fields=("capacity_m3", "observed_volume_m3"),
            ))
        if gp_hyp is not None:
            seg_full = simulate_component_hydraulic_sensitivity(
                diameter_m=0.1016, length_m=50.0, mass_flow_kg_s=0.05, gas_props=gp_hyp
            )
            seg_pooled = simulate_component_hydraulic_sensitivity(
                diameter_m=0.1016, length_m=50.0, mass_flow_kg_s=0.05, gas_props=gp_hyp,
                effective_area_m2=0.5 * (3.141592653589793 * 0.1016 ** 2 / 4.0),
                hydraulic_diameter_m=0.0718,
            )
        simulated_sensitivity = {
            "scope": "COMPONENT_SENSITIVITY_ONLY",
            "data_class": DataClass.SIMULATED,
            "hypothetical_tank_rate_gal_day": hyp_rate_gal_day,
            "tank_capacity_gal_from_record": capacity_gal,
            "tank_remaining_gal_from_record": remaining_gal,
            "simulated_days_to_tank_capacity": days_to_full,
            "segment_4in_dp_clean_pa": seg_full.pressure_drop_pa if gp_hyp is not None else mix,
            "segment_4in_dp_50pct_area_pa": seg_pooled.pressure_drop_pa if gp_hyp is not None else mix,
            "limitations": "Hypothetical tank fill-rate & single-segment hydraulic sensitivity; Sump S-2 and pipe invert depths are UNAVAILABLE.",
        }
    elif scenario_id == ScenarioId.SCENARIO_2_EXTREME_COLD:
        cold_c = float(params.get("hypothetical_ambient_c", -12.0))
        w_gen = generate_hypothetical_weather_series(
            start_utc=datetime(2024, 12, 26, 15, 0, tzinfo=timezone.utc),
            hours=3,
            air_temps_c=(cold_c, cold_c - 2.0, cold_c - 1.0),
        )
        generated_inputs.append(w_gen)
        simulated_sensitivity = {
            "scope": "COMPONENT_SENSITIVITY_ONLY",
            "data_class": DataClass.SIMULATED,
            "hypothetical_ambient_c": cold_c,
            "inlet_gas_to_hypothetical_ambient_delta_k": inlet.gas_temp_c.value - cold_c,
            "psat_at_hypothetical_ambient_pa": saturation_vapour_pressure_pa(cold_c),
            "limitations": "Ambient sensitivity only; spatial pipe-wall cooling and actual condensation rates remain UNAVAILABLE.",
        }
    elif scenario_id == ScenarioId.SCENARIO_3_ICE_RESTRICTION:
        k_hyp = float(params.get("hypothetical_k_restriction", 12.0))
        if gp_hyp is not None:
            seg_base = simulate_component_hydraulic_sensitivity(
                diameter_m=0.1016, length_m=50.0, mass_flow_kg_s=0.05, gas_props=gp_hyp, k_minor=0.0
            )
            seg_rest = simulate_component_hydraulic_sensitivity(
                diameter_m=0.1016, length_m=50.0, mass_flow_kg_s=0.05, gas_props=gp_hyp, k_minor=k_hyp,
                effective_area_m2=0.4 * (3.141592653589793 * 0.1016 ** 2 / 4.0),
                hydraulic_diameter_m=0.064,
            )
        simulated_sensitivity = {
            "scope": "COMPONENT_SENSITIVITY_ONLY",
            "scenario_basis": "IMPOSED_HYPOTHETICAL_HYDRAULIC_RESTRICTION",
            "not_an_ice_simulation": True,
            "data_class": DataClass.SIMULATED,
            "hypothetical_k_restriction": k_hyp,
            "dp_unrestricted_pa": seg_base.pressure_drop_pa if gp_hyp is not None else mix,
            "dp_restricted_pa": seg_rest.pressure_drop_pa if gp_hyp is not None else mix,
            "limitations": "Controlled hypothetical single-segment restriction sensitivity only; site ice blockage prediction is UNAVAILABLE.",
        }
    elif scenario_id == ScenarioId.SCENARIO_4_BLOWER_FAILURE:
        remaining_fraction = float(params.get("hypothetical_suction_fraction", 0.0))
        inlet_vac_inh2o = float(inlet.system_pressure_pa.raw_value)
        sim_vac_inh2o = inlet_vac_inh2o * remaining_fraction
        simulated_sensitivity = {
            "scope": "COMPONENT_SENSITIVITY_ONLY",
            "data_class": DataClass.SIMULATED,
            "active_blowers_real": inlet.active_blowers_count,
            "hypothetical_suction_fraction": remaining_fraction,
            "observed_blower_inlet_inh2o": inlet_vac_inh2o,
            "simulated_blower_inlet_inh2o": sim_vac_inh2o,
            "simulated_blower_inlet_gauge_pa": sim_vac_inh2o * INH2O_4C_TO_PA,
            "limitations": "Component-level blower outage sensitivity only; spatial network vacuum decay cannot be predicted without OEM curves and pipe topology.",
        }
    elif scenario_id == ScenarioId.SCENARIO_5_TEMP_SENSOR_FAILURE:
        masked = str(params.get("masked_sensor", "BLOWER-COMP:Blower Inlet"))
        # Masking temperature sensor forces temperature-dependent outputs to UnavailableResult!
        derived_diagnostics["q4_inlet_freeze_margin_k"] = UnavailableResult(
            subject=f"{masked}:freeze_margin",
            reason="Temperature sensor reading masked/missing; cannot evaluate freeze margin or authorize thermal action.",
            missing_fields=("gas_temp_F",),
        )
        derived_diagnostics["q4_inlet_psat_pa"] = UnavailableResult(
            subject=f"{masked}:saturation_pressure",
            reason="Temperature sensor reading masked/missing; saturation vapour limit is unavailable.",
            missing_fields=("gas_temp_F",),
        )
        unavail_list.append(derived_diagnostics["q4_inlet_freeze_margin_k"])
        simulated_sensitivity = {
            "scope": "COMPONENT_SENSOR_LOSS_ANALYSIS",
            "data_class": DataClass.SIMULATED,
            "masked_sensor": masked,
            "thermal_advice_withheld": True,
            "limitations": "Missing temperature sensor reading leaves thermal state uncertain and withholds heating/clearance advice.",
        }

    if mixture_context is not None:
        simulated_sensitivity['mixture_context'] = mixture_context
    return HansvilleScenarioResult(
        scenario_id=scenario_id,
        facility_id=fac.facility_id,
        quarter_anchor=quarter_anchor,
        scope="HANSVILLE_COMPONENT_SENSITIVITY_AND_DIAGNOSTICS",
        real_anchors=real_anchors,
        derived_diagnostics=derived_diagnostics,
        generated_inputs=tuple(generated_inputs),
        simulated_sensitivity=simulated_sensitivity,
        unavailable_calculations=tuple(unavail_list),
        limitations=(
            "Grounded in REAL Hansville records; spatial pipe-network predictions remain UNAVAILABLE "
            "and sensitivity scenarios are explicitly hypothetical."
        ),
    )


HYPOTHETICAL_ATMOSPHERE_PA = 101325.0  # standard atmosphere; site barometric data unavailable
SYNTHETIC_SENSOR_FIELDS = ("wall_c", "pool_depth_m", "mass_flow_kg_s", "pressure_abs_pa")


def observe_coupled_state(state: CoupledState, masked: frozenset = frozenset(), *, atmosphere=None) -> dict[str, dict]:
    """Simulated observable snapshot: what synthetic sensors report, never hidden model state.

    Pipes report wall_c, pool_depth_m and mass_flow_kg_s; nodes report pressure_abs_pa.
    A masked (asset, field) is reported as None and listed under "missing"; no value is
    substituted. Decision and risk logic must use this snapshot, not the CoupledState.
    """
    snapshot: dict[str, dict] = {}
    for pid, t_wall in state.thermal.pipe_wall_temp_k.items():
        snapshot[pid] = {
            "wall_c": t_wall - 273.15,
            "pool_depth_m": state.condensate.pipe_pool_depth_m.get(pid, 0.0),
            "mass_flow_kg_s": state.gas.edge_mass_flows_kg_s.get(pid, 0.0),
        }
    for nid, p_abs in state.gas.node_pressures_pa.items():
        local = (atmosphere or {}).get(nid)
        available = isinstance(local, (float, int))
        snapshot[nid] = {"pressure_abs_pa": p_abs, "atmospheric_pa": local if available else None,
                         "pressure_gauge_pa": p_abs - local if available else None}
    for asset, values in snapshot.items():
        missing = sorted(f for f in values if (asset, f) in masked)
        for f in missing:
            values[f] = None
        values["missing"] = missing
    return snapshot


def run_synthetic_coupled_scenario(
    scenario_id: ScenarioId | LabExperiment,
    synthetic: SyntheticRegressionFacility | None = None,
    *,
    steps: int = 3,
    dt_s: float = 60.0,
    station_pressures_pa: dict | None = None,
) -> CoupledScenarioComparison:
    """Use the same coupled stepper for both sequences, varying declared boundaries only."""
    if type(steps) is not int or steps < 1:
        raise ValueError("steps must be a positive integer")
    fac = build_synthetic_regression_facility() if synthetic is None else synthetic
    comp = GasComposition({"CH4": 0.45, "CO2": 0.35, "N2": 0.20}, basis_label="dry", data_class=DataClass.SIMULATED)
    base_kwargs = dict(
        fixed_pressures_pa={"blower": 99000.0},
        nodal_mass_sources_kg_s={"well-a": 0.02, "well-b": 0.03},
        source_gas_temp_k={"well-a": 292.0, "well-b": 292.0},
        ambient_temp_k=268.0,
        soil_temp_k=278.0,
        wind_m_s=4.0,
        inlet_rh_fraction=0.95,
        dt_s=dt_s,
        gravity_drain_kg_s_by_pipe={"branch-a": 1.0},
        pump_out_kg_s_by_drain={"trap-a": 0.0},
        pump_reported_on_by_drain={"trap-a": False},
    )

    disrupted_kwargs = dict(base_kwargs)
    masked: frozenset = frozenset()
    unavail_outputs: list[UnavailableResult] = []
    hypothetical: dict[str, object] = {"data_class": DataClass.SIMULATED}
    label = "normal winter baseline (no disruption)"
    if scenario_id == ScenarioId.SCENARIO_1_CONDENSATE_ACCUMULATION:
        disrupted_kwargs["gravity_drain_kg_s_by_pipe"] = {"branch-a": 0.0}
        disrupted_kwargs["inlet_rh_fraction"] = 1.0
        label = "condensate accumulation: trap drainage stopped, saturated inlet gas"
    elif scenario_id == ScenarioId.SCENARIO_2_EXTREME_COLD:
        disrupted_kwargs["ambient_temp_k"] = 250.0
        disrupted_kwargs["wind_m_s"] = 12.0
        label = "extreme cold and wind"
    elif scenario_id == ScenarioId.SCENARIO_3_ICE_RESTRICTION:
        # Physically derived restriction: hypothetical retained water in the branch-a sag
        # freezes under a cold snap; liquid+ice occupy the profile sag and reduce flow area.
        disrupted_kwargs["initial_pipe_liquid_kg"] = {"branch-a": 15.0}
        disrupted_kwargs["initial_pool_temp_k"] = {"branch-a": 273.15}
        disrupted_kwargs["gravity_drain_kg_s_by_pipe"] = {"branch-a": 0.0}
        disrupted_kwargs["ambient_temp_k"] = 253.15
        hypothetical.update(initial_retained_liquid_kg={"branch-a": 15.0}, initial_pool_temp_k=273.15,
                            restriction_basis="RETAINED_LIQUID_AND_ICE_IN_PROFILE_SAG")
        label = "retained water freezing in the branch-a sag (hypothetical initial inventory)"
    elif scenario_id == ScenarioId.SCENARIO_4_BLOWER_FAILURE:
        # Production continues; extraction stops. The stopped blower inlet is represented as a
        # passive vent to a hypothetical standard atmosphere (closed-outlet storage not modelled).
        disrupted_kwargs["fixed_pressures_pa"] = {"blower": HYPOTHETICAL_ATMOSPHERE_PA}
        hypothetical.update(extraction_mode="PASSIVE_VENT_TO_HYPOTHETICAL_ATMOSPHERE",
                            atmosphere_pa=HYPOTHETICAL_ATMOSPHERE_PA,
                            production_kg_s=dict(base_kwargs["nodal_mass_sources_kg_s"]))
        label = "blower stopped: production unchanged, extraction suction lost"
    elif scenario_id == ScenarioId.SCENARIO_5_TEMP_SENSOR_FAILURE:
        masked = frozenset({("branch-a", "wall_c")})
        unavail_outputs.append(
            UnavailableResult(
                subject="branch-a:wall_c",
                reason="Simulated temperature sensor loss on branch-a; no replacement value is fabricated.",
                missing_fields=("wall_c",),
            )
        )
        label = "branch-a wall temperature sensor failed (observational only)"
    hypothetical["atmosphere_pa_reference"] = HYPOTHETICAL_ATMOSPHERE_PA

    # Hypothetical boundaries, not weather or material measurements.
    film_boundary = SYNTHETIC_FILM
    synthetic_films = {p['id']: film_boundary for p in fac.raw_facility['pipes']
                       if not fac.validation_report['geometry'][p['id']]['low_stations_m']}
    for forcing in (base_kwargs, disrupted_kwargs):
        air = forcing['ambient_temp_k']
        forcing['radiation'] = RadiationBoundary(0.9, air - 8., air, 0.5)
        forcing['film_boundaries'] = synthetic_films
    hypothetical['film_boundary'] = dict(vars(film_boundary), basis='synthetic laminar strip')
    hypothetical['radiation_boundary'] = dict(emissivity=.9, sky_depression_k=8., sky_view=.5,
                                               ground='at air temperature', insulation_m=0., basis='synthetic sky')

    def atmosphere_for(kwargs):
        return node_atmospheres(fac, kwargs['ambient_temp_k'], HYPOTHETICAL_ATMOSPHERE_PA,
                                station_pressures=station_pressures_pa)

    base_atm = atmosphere_for(base_kwargs)
    dis_atm = atmosphere_for(disrupted_kwargs)
    shutdown = scenario_id == LabExperiment.SHUTDOWN
    if shutdown:
        if steps < 2:
            raise ValueError('shutdown needs both a powered and a passive interval')
        label = 'LAB blower suction removed after first interval; passive vent, production continues'
        hypothetical.update(
            transition_at_s=dt_s, initial_blower_pa=base_kwargs['fixed_pressures_pa']['blower'],
            production_kg_s=dict(base_kwargs['nodal_mass_sources_kg_s']),
            boundary_scope='ASSUMED passive outlet, no line pack, no other equipment trip or restart',
            gravity_drain_kg_s_by_pipe=base_kwargs['gravity_drain_kg_s_by_pipe'],
            pump_out_kg_s_by_drain=base_kwargs['pump_out_kg_s_by_drain'])
    if shutdown or scenario_id == ScenarioId.SCENARIO_4_BLOWER_FAILURE:
        disrupted_kwargs['fixed_pressures_pa'] = {'blower': dis_atm['blower']}
        hypothetical['atmosphere_pa'] = dis_atm['blower']
    hypothetical['atmosphere_method'] = 'station pressure where supplied; otherwise local isothermal column from blower datum'
    hypothetical['supplied_node_station_pressures_pa'] = dict(station_pressures_pa or {})

    def _run_seq(kwargs: dict, *, transition=False) -> tuple[CoupledStepResult, ...]:
        results = []
        state: CoupledState | None = None
        for index in range(steps):
            # The passive interval inherits the accepted powered state, not a reset.
            call = dict(base_kwargs if transition and index == 0 else kwargs)
            if index > 0:
                call.pop("initial_pipe_liquid_kg", None)
                call.pop("initial_pool_temp_k", None)
            res = step_coupled(fac, comp, state, **call)
            results.append(res)
            if not res.converged:
                break
            state = res.state
        return tuple(results)

    base_seq = _run_seq(base_kwargs)
    dis_seq = _run_seq(disrupted_kwargs, transition=shutdown)
    p_deltas, m_deltas = {}, {}
    unaffected_ok = False
    base_obs = dis_obs = {}
    if base_seq[-1].converged:
        base_obs = observe_coupled_state(base_seq[-1].state, atmosphere=base_atm)
    if dis_seq[-1].converged:
        dis_obs = observe_coupled_state(dis_seq[-1].state, masked, atmosphere=dis_atm)
    else:
        unavail_outputs.append(dis_seq[-1].unavailable_reason)
    if base_seq[-1].converged and dis_seq[-1].converged:
        b_gas = base_seq[-1].state.gas
        d_gas = dis_seq[-1].state.gas
        for n in b_gas.node_pressures_pa:
            p_deltas[n] = d_gas.node_pressures_pa[n] - b_gas.node_pressures_pa[n]
        for e in b_gas.edge_mass_flows_kg_s:
            m_deltas[e] = d_gas.edge_mass_flows_kg_s[e] - b_gas.edge_mass_flows_kg_s[e]
        unaffected_ok = "branch-b" in d_gas.edge_mass_flows_kg_s

    return CoupledScenarioComparison(
        scenario_id=scenario_id,
        facility_id=fac.facility_id,
        baseline_steps=base_seq,
        disrupted_steps=dis_seq,
        pressure_deltas_pa=p_deltas,
        flow_deltas_kg_s=m_deltas,
        unaffected_branch_preserved=unaffected_ok,
        missing_sensor_masked=bool(masked),
        unavailable_outputs=tuple(u for u in unavail_outputs if u is not None),
        data_class=DataClass.SIMULATED,
        baseline_observations=base_obs,
        disrupted_observations=dis_obs,
        masked_measurements=tuple(sorted(masked)),
        hypothetical_inputs=hypothetical,
        scenario_label=label,
    )
