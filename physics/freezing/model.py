"""Freeze-margin diagnostics (Hansville) and enthalpy phase-change restriction (surveyed)."""
from dataclasses import dataclass, field

from physics.condensate.model import (
    WATER_DENSITY_KG_M3,
    SurveyedCondensateState,
    retention_pool_geometry,
)
from physics.data import (
    DataClass,
    MeasurementStatus,
    SourceCitation,
    TrackedQuantity,
    UnavailableResult,
)
from physics.network.geometry import number
from physics.network.partial import (
    CapabilityMatrix,
    PartialFacility,
    SyntheticRegressionFacility,
)
from physics.thermal.model import (
    KELVIN_OFFSET,
    SurveyedThermalState,
    solve_pool_enthalpy_implicit,
)

ICE_FREEZE_TEMP_K = KELVIN_OFFSET  # 273.15 K
WATER_LATENT_FUSION_J_KG = 334000.0
ICE_DENSITY_KG_M3 = 917.0
WATER_CP_J_KG_K = 4184.0
ICE_CP_J_KG_K = 2090.0


@dataclass(frozen=True)
class FreezeMarginRecord:
    """Numeric margin above 0 C at one REAL Hansville point (not a blockage assertion)."""

    asset_id: str
    quarter: str
    measurement_datetime: str | None
    margin_above_freezing_k: TrackedQuantity
    citation: SourceCitation
    limitations: str


@dataclass(frozen=True)
class SurveyedFreezingState:
    """Enthalpy-conserving ice state and justified hydraulic restriction on surveyed nets."""

    time_s: float
    pool_temp_k: dict[str, float]
    ice_mass_kg: dict[str, float]
    liquid_mass_kg: dict[str, float]
    ice_fraction: dict[str, float]
    phase_latent_heat_w: dict[str, float]
    effective_flow_area_m2: dict[str, float]
    hydraulic_diameter_m: dict[str, float]
    max_energy_residual_j: float
    blockage_prediction_available: bool
    data_class: DataClass
    pool_enthalpy_j: dict[str, float] = field(default_factory=dict)
    pre_phase_enthalpy_j: dict[str, float] = field(default_factory=dict)
    initial_pool_enthalpy_j: dict[str, float] = field(default_factory=dict)
    pool_advected_in_j: dict[str, float] = field(default_factory=dict)
    pool_advected_out_j: dict[str, float] = field(default_factory=dict)
    wall_to_pool_heat_w: dict[str, float] = field(default_factory=dict)
    water_mass_residual_kg: float = 0.0
    pool_wetted_length_m: dict[str, float] = field(default_factory=dict)
    pool_min_effective_area_m2: dict[str, float] = field(default_factory=dict)


def hansville_freeze_margin_diagnostics(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
) -> tuple[tuple[FreezeMarginRecord, ...], UnavailableResult]:
    """Compute numeric margin above 273.15 K while keeping ice/blockage UNAVAILABLE."""
    if not isinstance(partial, PartialFacility):
        raise ValueError("PartialFacility required")
    records = []
    for w in partial.dataset.wells:
        if w.wellhead_temp_k.status != MeasurementStatus.AVAILABLE:
            continue
        if "ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE" in w.quality_flags:
            continue
        records.append(
            FreezeMarginRecord(
                asset_id=w.asset_id,
                quarter=w.quarter,
                measurement_datetime=w.measurement_datetime,
                margin_above_freezing_k=TrackedQuantity(
                    value=w.wellhead_temp_k.value - ICE_FREEZE_TEMP_K,
                    unit="K",
                    status=MeasurementStatus.AVAILABLE,
                    data_class=DataClass.DERIVED,
                    formula_id="wellhead_temp_K - 273.15",
                    conversion_basis="Numeric temperature margin only; never infers ice formation or blockage.",
                    quality_flags=w.quality_flags,
                    citation=w.citation,
                ),
                citation=w.citation,
                limitations="Temperature margin only; Hansville pipe ice formation and blockage remain UNAVAILABLE.",
            )
        )
    for b in partial.dataset.blowers:
        if b.gas_temp_k.status != MeasurementStatus.AVAILABLE:
            continue
        records.append(
            FreezeMarginRecord(
                asset_id=f"BLOWER-COMP:{b.port}",
                quarter=b.quarter,
                measurement_datetime=b.measurement_datetime,
                margin_above_freezing_k=TrackedQuantity(
                    value=b.gas_temp_k.value - ICE_FREEZE_TEMP_K,
                    unit="K",
                    status=MeasurementStatus.AVAILABLE,
                    data_class=DataClass.DERIVED,
                    formula_id="gas_temp_K - 273.15",
                    conversion_basis="Numeric temperature margin only; never infers ice formation or blockage.",
                    quality_flags=b.quality_flags,
                    citation=b.citation,
                ),
                citation=b.citation,
                limitations="Temperature margin only; Hansville pipe ice formation and blockage remain UNAVAILABLE.",
            )
        )
    ice_gate = matrix.require("ice_formation_and_blockage_forecast")
    return tuple(records), ice_gate


def _pool_enthalpy_j(m_liq: float, m_ice: float, temp_k: float) -> float:
    """Enthalpy relative to solid ice at 273.15 K (0 J = all solid ice at 273.15 K)."""
    dt = temp_k - ICE_FREEZE_TEMP_K
    if dt > 0.0:
        return (m_liq + m_ice) * WATER_LATENT_FUSION_J_KG + (m_liq + m_ice) * WATER_CP_J_KG_K * dt
    if dt < 0.0:
        return (m_liq + m_ice) * ICE_CP_J_KG_K * dt
    return m_liq * WATER_LATENT_FUSION_J_KG


def compute_pre_phase_pool_state(
    pipes: dict[str, dict],
    condensate_state: SurveyedCondensateState,
    prev_state: SurveyedFreezingState | None,
    wall_temp_by_pipe: dict[str, float],
    *,
    initial_pool_temp_k: dict[str, float] | None = None,
    initial_wall_temp_k: dict[str, float] | None = None,
) -> dict[str, dict[str, float]]:
    """Reconcile pre-freeze liquid and existing ice into authoritative pool energy/mass inputs.

    Initialization policy at cold start (prev_state is None):
    - If initial_pool_temp_k[pid] is given, use it and validate phase consistency.
    - Otherwise, derive initial pool temperature strictly from an initial-time state:
      initial_wall_temp_k[pid] clamped to the initial phase regime (or 273.15 K
      when no initial wall temperature is available), never from solved end-of-step
      wall_temp_by_pipe[pid].
    """
    init_t_map = dict(initial_pool_temp_k or {})
    unknown_init_t = set(init_t_map) - set(pipes)
    if unknown_init_t:
        raise ValueError(f"unknown pipes in initial_pool_temp_k: {sorted(unknown_init_t)}")
    init_w_map = dict(initial_wall_temp_k or {})
    unknown_init_w = set(init_w_map) - set(pipes)
    if unknown_init_w:
        raise ValueError(f"unknown pipes in initial_wall_temp_k: {sorted(unknown_init_w)}")

    out: dict[str, dict[str, float]] = {}
    for pid in pipes:
        t_wall = float(wall_temp_by_pipe.get(pid, ICE_FREEZE_TEMP_K))
        m_liq_pre = float(number(condensate_state.pipe_liquid_mass_kg.get(pid, 0.0)))
        if m_liq_pre < 0.0:
            raise ValueError(f"negative liquid mass on {pid}")

        has_ledger = pid in condensate_state.pipe_initial_liquid_kg
        if prev_state is not None and not has_ledger:
            raise ValueError(
                "multi-step freezing requires condensate_state from step_surveyed_condensate "
                "with authoritative initial liquid/ice ledgers"
            )

        if has_ledger:
            m_liq_0 = float(number(condensate_state.pipe_initial_liquid_kg[pid]))
            m_ice_cond_0 = float(number(condensate_state.pipe_initial_ice_kg.get(pid, 0.0)))
            if prev_state is not None:
                m_liq_prev = float(number(prev_state.liquid_mass_kg.get(pid, 0.0)))
                m_ice_0 = float(number(prev_state.ice_mass_kg.get(pid, 0.0)))
                if abs(m_liq_prev - m_liq_0) > max(1e-15, 1e-12 * max(m_liq_prev, m_liq_0)) or abs(
                    m_ice_0 - m_ice_cond_0
                ) > max(1e-15, 1e-12 * max(m_ice_0, m_ice_cond_0)):
                    raise ValueError(
                        f"water inventory mismatch on {pid}: prev_freezing_state must be passed to "
                        "step_surveyed_condensate"
                    )
                t_0 = float(prev_state.pool_temp_k.get(pid, ICE_FREEZE_TEMP_K))
            else:
                m_ice_0 = m_ice_cond_0
                if pid in init_t_map:
                    t_0 = float(number(init_t_map[pid]))
                elif pid in init_w_map:
                    t_w_init = float(number(init_w_map[pid]))
                    if m_liq_0 > 0.0 and m_ice_0 > 0.0:
                        t_0 = ICE_FREEZE_TEMP_K
                    elif m_ice_0 > 0.0:
                        t_0 = min(ICE_FREEZE_TEMP_K, t_w_init)
                    else:
                        t_0 = max(ICE_FREEZE_TEMP_K, t_w_init)
                else:
                    t_0 = ICE_FREEZE_TEMP_K

            if m_liq_0 + m_ice_0 > 0.0:
                if m_liq_0 > 0.0 and m_ice_0 > 0.0 and abs(t_0 - ICE_FREEZE_TEMP_K) > 1e-9:
                    raise ValueError(f"mixed liquid+ice initial temperature on {pid} must be {ICE_FREEZE_TEMP_K} K")
                if m_liq_0 > 0.0 and m_ice_0 <= 0.0 and t_0 < ICE_FREEZE_TEMP_K - 1e-9:
                    raise ValueError(f"liquid-only initial temperature on {pid} cannot be below {ICE_FREEZE_TEMP_K} K")
                if m_ice_0 > 0.0 and m_liq_0 <= 0.0 and t_0 > ICE_FREEZE_TEMP_K + 1e-9:
                    raise ValueError(f"ice-only initial temperature on {pid} cannot exceed {ICE_FREEZE_TEMP_K} K")

            m_cond_kg = float(number(condensate_state.pipe_condensed_kg.get(pid, 0.0)))
            m_out_kg = float(number(condensate_state.pipe_gravity_drained_kg.get(pid, 0.0))) + float(
                number(condensate_state.pipe_other_removed_kg.get(pid, 0.0))
            )
            t_cond = float(condensate_state.pipe_condensate_arrival_temp_k.get(pid, max(ICE_FREEZE_TEMP_K, t_wall)))
            h_0 = _pool_enthalpy_j(m_liq_0, m_ice_0, t_0) if (m_liq_0 + m_ice_0) > 0.0 else 0.0
            h_cond_in = m_cond_kg * (WATER_LATENT_FUSION_J_KG + WATER_CP_J_KG_K * max(0.0, t_cond - ICE_FREEZE_TEMP_K))
            m_liq_avail_for_drain = m_liq_0 + m_cond_kg
            if m_liq_avail_for_drain > 0.0:
                h_liq_avail = (
                    m_liq_0 * (WATER_LATENT_FUSION_J_KG + WATER_CP_J_KG_K * max(0.0, t_0 - ICE_FREEZE_TEMP_K))
                    + h_cond_in
                )
                h_out_spec = h_liq_avail / m_liq_avail_for_drain
            else:
                h_out_spec = WATER_LATENT_FUSION_J_KG
            h_drain_out = m_out_kg * h_out_spec
            h_pre = h_0 + h_cond_in - h_drain_out
        else:
            # Direct single-step test fixture without prior condensation step ledger.
            m_liq_0 = m_liq_pre
            m_ice_0 = 0.0
            m_cond_kg = 0.0
            m_out_kg = 0.0
            if pid in init_t_map:
                t_0 = float(number(init_t_map[pid]))
                if m_liq_0 > 0.0 and t_0 < ICE_FREEZE_TEMP_K - 1e-9:
                    raise ValueError(f"liquid-only initial temperature on {pid} cannot be below {ICE_FREEZE_TEMP_K} K")
            elif pid in init_w_map:
                t_0 = max(ICE_FREEZE_TEMP_K, float(number(init_w_map[pid])))
            else:
                t_0 = ICE_FREEZE_TEMP_K
            h_0 = _pool_enthalpy_j(m_liq_0, 0.0, t_0) if m_liq_0 > 0.0 else 0.0
            h_cond_in = 0.0
            h_drain_out = 0.0
            h_pre = h_0

        m_total = m_liq_pre + m_ice_0
        out[pid] = {
            "m_liq_pre": m_liq_pre,
            "m_liq_0": m_liq_0,
            "m_ice_0": m_ice_0,
            "m_cond_kg": m_cond_kg,
            "m_out_kg": m_out_kg,
            "m_total": m_total,
            "t_0": t_0,
            "h_0": h_0,
            "h_cond_in": h_cond_in,
            "h_drain_out": h_drain_out,
            "h_pre": h_pre,
        }
    return out


def step_surveyed_freezing(
    facility,
    thermal_state: SurveyedThermalState,
    condensate_state: SurveyedCondensateState,
    prev_state: SurveyedFreezingState | None,
    *,
    dt_s: float,
    pool_wall_ua_w_k: float = 25.0,
    pool_length_m_by_pipe: dict[str, float] | None = None,
    initial_pool_temp_k: dict[str, float] | None = None,
    initial_wall_temp_k: dict[str, float] | None = None,
) -> SurveyedFreezingState | UnavailableResult:
    """Advance implicit enthalpy-based liquid/ice phase state and circular-segment geometry."""
    if isinstance(facility, PartialFacility):
        return UnavailableResult(
            subject=f"{facility.facility_id}:ice_formation_and_blockage_forecast",
            reason="Hansville pipe wall temperatures, liquid pool geometry, and thermal specs are unavailable.",
            missing_fields=("pipe_wall_temp", "low_point_liquid_mass", "profile_m"),
        )
    if not isinstance(facility, SyntheticRegressionFacility):
        raise ValueError("SyntheticRegressionFacility or PartialFacility required")

    dt = float(number(dt_s))
    ua_pool = float(number(pool_wall_ua_w_k))
    if dt <= 0.0 or ua_pool <= 0.0:
        raise ValueError("dt_s and pool_wall_ua_w_k must be positive")

    raw = facility.raw_facility
    pipes = {p["id"]: p for p in raw["pipes"]}
    geom_report = facility.validation_report["geometry"]
    pool_len_map = dict(pool_length_m_by_pipe or {})
    unknown_pool_len = set(pool_len_map) - set(pipes)
    if unknown_pool_len:
        raise ValueError(f"unknown pipes in pool_length_m_by_pipe: {sorted(unknown_pool_len)}")

    pre_pools = compute_pre_phase_pool_state(
        pipes,
        condensate_state,
        prev_state,
        thermal_state.pipe_wall_temp_k,
        initial_pool_temp_k=initial_pool_temp_k,
        initial_wall_temp_k=initial_wall_temp_k,
    )

    pool_t, ice_mass, liq_mass, ice_frac, lat_w, eff_area, d_hyd = {}, {}, {}, {}, {}, {}, {}
    pool_h, pre_h, init_h, adv_in, adv_out, wall_to_pool = {}, {}, {}, {}, {}, {}
    wetted, min_area = {}, {}
    max_res_j = 0.0
    max_mass_res_kg = 0.0

    for pid, p in pipes.items():
        geom = geom_report[pid]
        d_bore = float(p["id_m"])
        a_bore = float(geom["area_m2"])
        if pid in condensate_state.moving_films:
            film = condensate_state.moving_films[pid]
            init_h[pid], adv_in[pid], adv_out[pid] = film.initial_j, film.incoming_j, film.discharged_j
            pre_h[pid] = film.initial_j + film.incoming_j - film.discharged_j
            pool_h[pid], pool_t[pid] = film.stored_j, film.temperature_k
            liq_mass[pid], ice_mass[pid] = film.mobile_kg, film.attached_ice_kg
            retained = film.mobile_kg + film.attached_ice_kg
            ice_frac[pid] = film.attached_ice_kg/retained if retained else 0.
            lat_w[pid] = (film.attached_ice_kg - condensate_state.pipe_initial_ice_kg[pid])*WATER_LATENT_FUSION_J_KG/dt
            wall_to_pool[pid] = film.wall_heat_w
            eff_area[pid] = min_area[pid] = film.flow_area_m2
            d_hyd[pid], wetted[pid] = film.hydraulic_diameter_m, film.length_m
            max_res_j = max(max_res_j, abs(film.stored_j - pre_h[pid] - film.wall_heat_w*dt))
            max_mass_res_kg = max(max_mass_res_kg, abs(film.undrained_mass_kg - retained - film.drained_kg))
            continue
        info = pre_pools[pid]
        m_total = info["m_total"]
        m_ice_0 = info["m_ice_0"]
        h_pre = info["h_pre"]
        has_thermal_wall = pid in thermal_state.pipe_wall_temp_k
        t_wall = float(thermal_state.pipe_wall_temp_k[pid]) if has_thermal_wall else info["t_0"]

        init_h[pid] = info["h_0"]
        pre_h[pid] = h_pre
        adv_in[pid] = info["h_cond_in"]
        adv_out[pid] = info["h_drain_out"]

        if m_total <= 0.0:
            # Exact zero water inventory: zero ice, zero restriction, zero pool energy.
            pool_t[pid] = t_wall
            ice_mass[pid] = 0.0
            liq_mass[pid] = 0.0
            ice_frac[pid] = 0.0
            lat_w[pid] = 0.0
            pool_h[pid] = 0.0
            wall_to_pool[pid] = 0.0
            eff_area[pid] = a_bore
            d_hyd[pid] = d_bore
            wetted[pid] = 0.0
            min_area[pid] = a_bore
            m_res_zero = abs(info["m_liq_0"] + info["m_ice_0"] + info["m_cond_kg"] - info["m_out_kg"])
            max_mass_res_kg = max(max_mass_res_kg, m_res_zero)
            continue

        # Closed/inactive pipe without an active thermal wall: adiabatic isolated pool (q_wall_to_pool = 0).
        if not has_thermal_wall:
            t_new, h_new, m_liq_new, m_ice_new, q_wall_pool = solve_pool_enthalpy_implicit(
                m_total, h_pre, info["t_0"], 0.0, dt
            )
            h_check = _pool_enthalpy_j(m_liq_new, m_ice_new, t_new)
            max_res_j = max(max_res_j, abs(h_check - h_new), abs(h_new - h_pre))
        else:
            t_new, h_new, m_liq_new, m_ice_new, q_wall_pool = solve_pool_enthalpy_implicit(
                m_total, h_pre, t_wall, ua_pool, dt
            )
            h_check = _pool_enthalpy_j(m_liq_new, m_ice_new, t_new)
            max_res_j = max(max_res_j, abs(h_check - h_new), abs((h_new - h_pre) - q_wall_pool * dt))

        m_res = abs(
            (m_liq_new + m_ice_new)
            - (info["m_liq_0"] + info["m_ice_0"] + info["m_cond_kg"] - info["m_out_kg"])
        )
        max_mass_res_kg = max(max_mass_res_kg, m_res)

        vol_liq = m_liq_new / WATER_DENSITY_KG_M3
        vol_ice = m_ice_new / ICE_DENSITY_KG_M3
        # Ice expands on freezing; retained liquid+ice must still fit the profile sag.
        pool = retention_pool_geometry(p, vol_liq + vol_ice, override_length_m=pool_len_map.get(pid))
        a_eff, d_h_eff = pool["effective_area_m2"], pool["hydraulic_diameter_m"]
        wetted[pid] = pool["wetted_length_m"]
        min_area[pid] = pool["min_effective_area_m2"]

        pool_t[pid] = t_new
        ice_mass[pid] = m_ice_new
        liq_mass[pid] = m_liq_new
        ice_frac[pid] = m_ice_new / m_total
        lat_w[pid] = ((m_ice_new - m_ice_0) * WATER_LATENT_FUSION_J_KG) / dt
        pool_h[pid] = h_new
        wall_to_pool[pid] = q_wall_pool
        eff_area[pid] = a_eff
        d_hyd[pid] = d_h_eff

    return SurveyedFreezingState(
        time_s=condensate_state.time_s,
        pool_temp_k=pool_t,
        ice_mass_kg=ice_mass,
        liquid_mass_kg=liq_mass,
        ice_fraction=ice_frac,
        phase_latent_heat_w=lat_w,
        effective_flow_area_m2=eff_area,
        hydraulic_diameter_m=d_hyd,
        max_energy_residual_j=max_res_j,
        blockage_prediction_available=True,
        data_class=DataClass.SIMULATED,
        pool_enthalpy_j=pool_h,
        pre_phase_enthalpy_j=pre_h,
        initial_pool_enthalpy_j=init_h,
        pool_advected_in_j=adv_in,
        pool_advected_out_j=adv_out,
        wall_to_pool_heat_w=wall_to_pool,
        water_mass_residual_kg=max_mass_res_kg,
        pool_wetted_length_m=wetted,
        pool_min_effective_area_m2=min_area,
    )
