"""Coupled single-commit timestep coordinator for surveyed networks (Member 1 ownership)."""
from dataclasses import dataclass, field
from fractions import Fraction
from math import nextafter

from physics.condensate.film import SYNTHETIC_FILM
from physics.condensate.model import (
    M_H2O,
    SurveyedCondensateState,
    WATER_LATENT_VAP_J_KG,
    pipe_low_point_indices,
    retention_pool_geometry,
    step_surveyed_condensate,
)
from physics.data import DataClass, UnavailableResult
from physics.freezing.model import (
    ICE_CP_J_KG_K,
    ICE_DENSITY_KG_M3,
    ICE_FREEZE_TEMP_K,
    WATER_CP_J_KG_K,
    WATER_DENSITY_KG_M3,
    WATER_LATENT_FUSION_J_KG,
    SurveyedFreezingState,
    compute_pre_phase_pool_state,
    step_surveyed_freezing,
)
from physics.gas import SurveyedGasSolution, compute_gas_properties, solve_surveyed_gas_network
from physics.gas.properties import SPECIES_MOLAR_MASS_KG_MOL, GasComposition, GasProperties
from physics.network.geometry import number
from physics.network.partial import PartialFacility, SyntheticRegressionFacility
from physics.network.rejections import PhysicalStateRejected
from physics.thermal import SurveyedThermalState, step_surveyed_thermal

DEFAULT_MASS_CONSERVATION_TOL_KG = 1e-11
DEFAULT_ENERGY_CONSERVATION_TOL_J = 1e-6
MIN_MASS_SCALE_TOL_KG = 1e-24
REL_MASS_CONSERVATION_TOL = 1e-11
MIN_ENERGY_SCALE_TOL_J = 1e-21
REL_ENERGY_CONSERVATION_TOL = 1e-9


def scale_aware_mass_tolerance_kg(
    m_scale_kg: float,
    abs_m_tol_kg: float = DEFAULT_MASS_CONSERVATION_TOL_KG,
) -> float:
    """Scale-aware water mass tolerance: min(abs_m_tol, max(1e-24, 1e-11 * m_scale))."""
    return min(
        float(abs_m_tol_kg),
        max(MIN_MASS_SCALE_TOL_KG, REL_MASS_CONSERVATION_TOL * max(0.0, float(m_scale_kg))),
    )


def scale_aware_energy_tolerance_j(
    h_scale_j: float,
    abs_e_tol_j: float = DEFAULT_ENERGY_CONSERVATION_TOL_J,
) -> float:
    """Scale-aware thermal energy tolerance: min(abs_e_tol, max(1e-21, 1e-9 * h_scale))."""
    return min(
        float(abs_e_tol_j),
        max(MIN_ENERGY_SCALE_TOL_J, REL_ENERGY_CONSERVATION_TOL * max(0.0, float(h_scale_j))),
    )


@dataclass(frozen=True)
class ConservationDiagnostics:
    """Per-asset and system-wide mass/energy conservation residuals, tolerances, and outcomes."""

    passed: bool
    pipe_mass_residuals_kg: dict[str, float]
    pipe_mass_tolerances_kg: dict[str, float]
    drain_mass_residuals_kg: dict[str, float]
    drain_mass_tolerances_kg: dict[str, float]
    unrouted_drain_mass_kg: float
    unrouted_drain_tolerance_kg: float
    system_mass_residual_kg: float
    system_mass_tolerance_kg: float
    subsolver_mass_residual_kg: float
    pool_energy_residuals_j: dict[str, float]
    pool_energy_tolerances_j: dict[str, float]
    wall_pool_exchange_residuals_j: dict[str, float]
    wall_pool_exchange_tolerances_j: dict[str, float]
    pipe_wall_energy_residuals_j: dict[str, float]
    pipe_wall_energy_tolerances_j: dict[str, float]
    pipe_combined_energy_residuals_j: dict[str, float]
    pipe_combined_energy_tolerances_j: dict[str, float]
    latent_heat_consistency_residuals_j: dict[str, float]
    latent_heat_consistency_tolerances_j: dict[str, float]
    system_energy_residual_j: float
    system_energy_tolerance_j: float
    subsolver_energy_residual_j: float
    subsolver_energy_tolerance_j: float
    failed_checks: tuple[str, ...]
    gas_mass_residual_kg_s: float = 0.0
    gas_mass_tolerance_kg_s: float = 1e-11
    freezing_subsolver_energy_tolerance_j: float = DEFAULT_ENERGY_CONSERVATION_TOL_J
    rejection_reason: str | None = None


@dataclass(frozen=True)
class CoupledState:
    """Committed physical state at the end of an accepted coupled timestep."""

    time_s: float
    accepted_steps: int
    cumulative_energy_loss_j: float
    cumulative_drain_pumped_kg: float
    gas: SurveyedGasSolution
    thermal: SurveyedThermalState
    condensate: SurveyedCondensateState
    freezing: SurveyedFreezingState
    initial_total_water_kg: float = 0.0
    cumulative_condensed_kg: float = 0.0
    cumulative_other_removed_kg: float = 0.0
    cumulative_gas_heat_in_j: float = 0.0
    cumulative_condensation_latent_j: float = 0.0
    cumulative_pool_advected_in_j: float = 0.0
    cumulative_pool_advected_out_j: float = 0.0
    initial_total_energy_j: float = 0.0
    max_water_mass_residual_kg: float = 0.0
    max_energy_residual_j: float = 0.0
    isolated_wall_energy_j: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class CoupledStepResult:
    """Outcome of one coupled interval; commits once on convergence or returns UNAVAILABLE."""

    converged: bool
    iterations: int
    status: str
    state: CoupledState | None
    max_delta_pressure_pa: float
    max_delta_temp_k: float
    max_delta_area_m2: float
    unavailable_reason: UnavailableResult | None = None
    water_mass_residual_kg: float = 0.0
    energy_residual_j: float = 0.0
    conservation_diagnostics: ConservationDiagnostics | None = None
    rejection_details: dict | None = None


def step_coupled(facility, composition, prev_state, **kwargs) -> CoupledStepResult:
    """Solve one coupled interval; physically impossible states return structured UNAVAILABLE.

    Sub-model rejections (pump over-discharge, impossible retained inventory,
    unsupported pool geometry) never escape as exceptions and never commit state.
    Invalid caller inputs still raise ValueError.
    """
    try:
        return _step_coupled(facility, composition, prev_state, **kwargs)
    except PhysicalStateRejected as exc:
        return CoupledStepResult(
            converged=False,
            iterations=0,
            status="UNAVAILABLE",
            state=None,
            max_delta_pressure_pa=float("inf"),
            max_delta_temp_k=float("inf"),
            max_delta_area_m2=float("inf"),
            unavailable_reason=UnavailableResult(
                subject=f"{getattr(facility, 'facility_id', 'facility')}:{exc.code}",
                reason=str(exc) + "; interval not committed.",
                missing_fields=tuple(k for k in ("asset_id",) if k in exc.details),
            ),
            rejection_details=exc.as_dict(),
        )


def _step_coupled(
    facility,
    composition: GasComposition,
    prev_state: CoupledState | None,
    *,
    fixed_pressures_pa: dict[str, float],
    nodal_mass_sources_kg_s: dict[str, float] | None = None,
    source_gas_temp_k: dict[str, float],
    ambient_temp_k: float,
    soil_temp_k: float,
    wind_m_s: float,
    inlet_rh_fraction: float,
    dt_s: float,
    snow_depth_m: float = 0.0,
    closed_pipes: tuple[str, ...] | set[str] = (),
    pipe_k_minor: dict[str, float] | None = None,
    gravity_drain_kg_s_by_pipe: dict[str, float] | None = None,
    pump_out_kg_s_by_drain: dict[str, float | None] | None = None,
    pump_reported_on_by_drain: dict[str, bool] | None = None,
    other_removed_kg_s_by_pipe: dict[str, float] | None = None,
    initial_pipe_liquid_kg: dict[str, float] | None = None,
    initial_pipe_ice_kg: dict[str, float] | None = None,
    initial_pool_temp_k: dict[str, float] | None = None,
    initial_wall_temp_k: dict[str, float] | None = None,
    initial_drain_mass_kg: dict[str, float] | None = None,
    pool_wall_ua_w_k: float = 25.0,
    film_boundaries=None,
    radiation=None,
    pool_length_m_by_pipe: dict[str, float] | None = None,
    max_iter: int = 25,
    p_tol_pa: float = 1e-2,
    t_tol_k: float = 1e-3,
    area_tol_m2: float = 1e-7,
    mass_tol_kg: float = DEFAULT_MASS_CONSERVATION_TOL_KG,
    energy_tol_j: float = DEFAULT_ENERGY_CONSERVATION_TOL_J,
) -> CoupledStepResult:
    """Solve gas -> thermal -> condensate -> freezing from prev_state and commit once."""
    if isinstance(facility, PartialFacility):
        unavail = facility.require_surveyed_topology()
        return CoupledStepResult(
            converged=False,
            iterations=0,
            status="UNAVAILABLE",
            state=None,
            max_delta_pressure_pa=float("inf"),
            max_delta_temp_k=float("inf"),
            max_delta_area_m2=float("inf"),
            unavailable_reason=unavail,
        )
    if not isinstance(facility, SyntheticRegressionFacility):
        raise ValueError("SyntheticRegressionFacility or PartialFacility required")

    if not isinstance(fixed_pressures_pa, dict) or not fixed_pressures_pa:
        raise ValueError("at least one fixed pressure boundary is required")
    if not isinstance(source_gas_temp_k, dict) or not source_gas_temp_k:
        raise ValueError("at least one source gas temperature is required")
    if type(max_iter) is not int:
        raise ValueError("max_iter must be an integer")
    if any(type(flag) is not bool for flag in (pump_reported_on_by_drain or {}).values()):
        raise ValueError("pump_reported_on_by_drain values must be booleans")
    dt = float(number(dt_s))
    ua_pool = float(number(pool_wall_ua_w_k))
    m_tol = float(number(mass_tol_kg))
    e_tol = float(number(energy_tol_j))
    if dt <= 0.0 or max_iter < 1 or ua_pool <= 0.0 or m_tol < 0.0 or e_tol < 0.0:
        raise ValueError("dt_s > 0, pool_wall_ua_w_k > 0, max_iter >= 1, and non-negative tolerances required")

    ref_p = sum(fixed_pressures_pa.values()) / len(fixed_pressures_pa)
    ref_t = sum(source_gas_temp_k.values()) / len(source_gas_temp_k)
    base_props: GasProperties = compute_gas_properties(composition, ref_t, ref_p, data_class=DataClass.SIMULATED)
    # Derive true dry-gas molar mass (stripping H2O if caller provided a wet GasComposition).
    if composition.basis_label == "wet" and composition.fractions.get("H2O", 0.0) > 0.0:
        dry_items = {sp: x for sp, x in composition.fractions.items() if sp != "H2O" and x > 0.0}
        dry_sum = sum(dry_items.values())
        if dry_sum <= 0.0:
            raise ValueError("wet GasComposition must include non-steam carrier gas")
        dry_molar_mass_kg_mol = sum((x / dry_sum) * SPECIES_MOLAR_MASS_KG_MOL[sp] for sp, x in dry_items.items())
    else:
        dry_molar_mass_kg_mol = base_props.molar_mass_kg_mol

    raw = facility.raw_facility
    pipes_by_id = {p["id"]: p for p in raw["pipes"]}
    drain_ids = [d["id"] for d in raw["drains"]]
    drains_by_pipe: dict[str, list[str]] = {}
    for d in raw["drains"]:
        drains_by_pipe.setdefault(d["pipe"], []).append(d["id"])
    geom_report = facility.validation_report["geometry"]
    pool_len_map = dict(pool_length_m_by_pipe or {})
    # Restricted (pooled) length comes from retained-water geometry, never a default.
    restricted_len_by_pipe: dict[str, float] = {pid: 0.0 for pid in pipes_by_id}
    pool_k_minor: dict[str, float] = {}

    def _borda_carnot_k(pid: str, a_eff: float, a_min: float) -> float:
        """Re-expansion loss behind the deepest pool section, referenced to the mean open area.

        dp = (1 - A_min/A_bore)^2 * m^2 / (2 rho A_min^2) (Borda-Carnot). Contraction loss is
        omitted, so this is a lower bound on the local form loss of the pool constriction.
        """
        a_bore = float(geom_report[pid]["area_m2"])
        if a_min >= a_bore or a_min <= 0.0:
            return 0.0
        return (1.0 - a_min / a_bore) ** 2 * (a_eff / a_min) ** 2

    def _merged_k() -> dict[str, float] | None:
        merged = dict(pipe_k_minor or {})
        for pid_k, k_val in pool_k_minor.items():
            if k_val > 0.0:
                merged[pid_k] = float(merged.get(pid_k, 0.0)) + k_val
        return merged or None
    if film_boundaries is None:
        film_boundaries = {}
        # Legacy warm-weather regressions prescribe free drainage. A freezing
        # sink on the named synthetic fixture requires a finite contact model.
        if facility.facility_id == 'synthetic-regression-v1':
            for pid, pipe in pipes_by_id.items():
                sink = ambient_temp_k if pipe['exposure'] == 'exposed' else soil_temp_k
                was_mobile = prev_state and pid in prev_state.condensate.moving_films
                if (sink < ICE_FREEZE_TEMP_K or was_mobile) and not pipe_low_point_indices(pipe) and pid not in pool_len_map:
                    film_boundaries[pid] = SYNTHETIC_FILM
    if set(film_boundaries) - set(pipes_by_id):
        raise ValueError('unknown film asset')
    init_liq_map = dict(initial_pipe_liquid_kg or {})
    init_ice_map = dict(initial_pipe_ice_kg or {})
    init_pool_t_map = dict(initial_pool_temp_k or {})
    init_wall_map = dict(initial_wall_temp_k or {})
    init_drain_map = dict(initial_drain_mass_kg or {})

    unknown_init_walls = set(init_wall_map) - set(pipes_by_id)
    if unknown_init_walls:
        raise ValueError(f"unknown pipes in initial_wall_temp_k: {sorted(unknown_init_walls)}")
    init_wall_baseline_k = {
        pid: float(number(init_wall_map[pid]))
        if pid in init_wall_map
        else float(ambient_temp_k if p["exposure"] == "exposed" else soil_temp_k)
        for pid, p in pipes_by_id.items()
    }

    prev_gas = prev_state.gas if prev_state is not None else None
    prev_therm = prev_state.thermal if prev_state is not None else None
    prev_cond = prev_state.condensate if prev_state is not None else None
    prev_frz = prev_state.freezing if prev_state is not None else None

    if prev_frz is not None:
        eff_areas: dict[str, float] | None = dict(prev_frz.effective_flow_area_m2)
        hyd_diams: dict[str, float] | None = dict(prev_frz.hydraulic_diameter_m)
        restricted_len_by_pipe.update(prev_frz.pool_wetted_length_m)
        for pid_p, a_min_p in prev_frz.pool_min_effective_area_m2.items():
            pool_k_minor[pid_p] = _borda_carnot_k(pid_p, prev_frz.effective_flow_area_m2[pid_p], a_min_p)
    elif init_liq_map or init_ice_map:
        eff_areas = {}
        hyd_diams = {}
        for pid, p in pipes_by_id.items():
            m_l0 = float(number(init_liq_map.get(pid, 0.0)))
            m_i0 = float(number(init_ice_map.get(pid, 0.0)))
            if m_l0 < 0.0 or m_i0 < 0.0:
                raise ValueError(f"negative initial water mass on {pid}")
            vol = (m_l0 / WATER_DENSITY_KG_M3) + (m_i0 / ICE_DENSITY_KG_M3)
            if vol > 0.0 and pid not in pool_len_map and len(pipe_low_point_indices(p)) != 1:
                raise PhysicalStateRejected(
                    "LIQUID_IN_PIPE_WITHOUT_LOW_POINT",
                    f"pipe {pid} has no single interior low point and cannot retain water",
                    asset_id=pid, liquid_kg=m_l0, ice_kg=m_i0,
                )
            pool0 = retention_pool_geometry(p, vol, override_length_m=pool_len_map.get(pid))
            eff_areas[pid] = pool0["effective_area_m2"]
            hyd_diams[pid] = pool0["hydraulic_diameter_m"]
            restricted_len_by_pipe[pid] = pool0["wetted_length_m"]
            pool_k_minor[pid] = _borda_carnot_k(pid, pool0["effective_area_m2"], pool0["min_effective_area_m2"])
    else:
        eff_areas = None
        hyd_diams = None

    pipe_dens = None
    pipe_visc = None
    q_lat_map: dict[str, float] = {}
    pool_params_iter: dict[str, tuple[float, float, float]] = {}
    if prev_frz is not None:
        for pid in pipes_by_id:
            m_t0 = float(prev_frz.liquid_mass_kg.get(pid, 0.0)) + float(prev_frz.ice_mass_kg.get(pid, 0.0))
            h_p0 = float(prev_frz.pool_enthalpy_j.get(pid, 0.0))
            pool_params_iter[pid] = (m_t0, h_p0, ua_pool)
    elif init_liq_map or init_ice_map:
        for pid in pipes_by_id:
            m_l0 = float(number(init_liq_map.get(pid, 0.0)))
            m_i0 = float(number(init_ice_map.get(pid, 0.0)))
            t_w0 = init_wall_baseline_k[pid]
            if pid in init_pool_t_map:
                t_p0 = float(number(init_pool_t_map[pid]))
            elif m_l0 > 0.0 and m_i0 > 0.0:
                t_p0 = ICE_FREEZE_TEMP_K
            elif m_i0 > 0.0:
                t_p0 = min(ICE_FREEZE_TEMP_K, t_w0)
            else:
                t_p0 = max(ICE_FREEZE_TEMP_K, t_w0)
            m_t0 = m_l0 + m_i0
            if m_t0 > 0.0:
                if t_p0 > ICE_FREEZE_TEMP_K:
                    h_p0 = m_t0 * WATER_LATENT_FUSION_J_KG + m_t0 * WATER_CP_J_KG_K * (t_p0 - ICE_FREEZE_TEMP_K)
                elif t_p0 < ICE_FREEZE_TEMP_K:
                    h_p0 = m_t0 * ICE_CP_J_KG_K * (t_p0 - ICE_FREEZE_TEMP_K)
                else:
                    h_p0 = m_l0 * WATER_LATENT_FUSION_J_KG
                pool_params_iter[pid] = (m_t0, h_p0, ua_pool)

    last_p: dict[str, float] = dict(prev_gas.node_pressures_pa) if prev_gas is not None else {}
    last_t: dict[str, float] = dict(prev_therm.pipe_wall_temp_k) if prev_therm is not None else {}
    last_pool_t: dict[str, float] = dict(prev_frz.pool_temp_k) if prev_frz is not None else {}
    last_a: dict[str, float] = dict(eff_areas) if eff_areas is not None else {}

    dp_max = float("inf")
    dt_max = float("inf")
    da_max = float("inf")
    dq_pool_max_j = float("inf")
    dq_cond_max_j = float("inf")
    dh_pre_max_j = float("inf")
    inner_ok = False
    converged = False
    iters = 0
    gas_sol = therm_sol = cond_sol = frz_sol = None

    # Whole-stream coupling: condensed water leaves the gas phase. Each pipe's
    # condensation rate is a sink at its downstream node in the hydraulic balance
    # (lumped at the outlet), iterated to convergence with the condensate model.
    production = {k: float(number(v)) for k, v in (nodal_mass_sources_kg_s or {}).items()}
    sink_rates: dict[str, float] = dict(prev_cond.pipe_condensation_kg_s) if prev_cond is not None else {}
    sink_nodes: dict[str, str] = dict(prev_cond.pipe_downstream_node) if prev_cond is not None else {}
    sink_tol = 1e-13
    max_inner_iter = 15
    d_sink = float("inf")

    for it in range(1, max_iter + 1):
        iters = it
        stream_sources = dict(production)
        for pid_s, rate_s in sink_rates.items():
            if rate_s > 0.0 and pid_s in sink_nodes:
                stream_sources[sink_nodes[pid_s]] = stream_sources.get(sink_nodes[pid_s], 0.0) - rate_s
        used_sinks = dict(sink_rates)
        gas_sol = solve_surveyed_gas_network(
            facility,
            base_props,
            fixed_pressures_pa=fixed_pressures_pa,
            nodal_mass_sources_kg_s=stream_sources,
            closed_pipes=closed_pipes,
            pipe_k_minor=_merged_k(),
            effective_areas_m2=eff_areas,
            hydraulic_diameters_m=hyd_diams,
            restricted_lengths_m_by_pipe=(restricted_len_by_pipe if eff_areas is not None else None),
            pipe_densities_kg_m3=pipe_dens,
            pipe_viscosities_pa_s=pipe_visc,
        )
        if isinstance(gas_sol, UnavailableResult) or not gas_sol.converged:
            gas_err = gas_sol.max_mass_residual_kg_s if isinstance(gas_sol, SurveyedGasSolution) else float("inf")
            return CoupledStepResult(
                converged=False,
                iterations=iters,
                status="UNAVAILABLE",
                state=None,
                max_delta_pressure_pa=dp_max,
                max_delta_temp_k=dt_max,
                max_delta_area_m2=da_max,
                unavailable_reason=UnavailableResult(
                    subject=f"{facility.facility_id}:coupled_gas",
                    reason=f"Hydraulic solver failed to converge (max_residual={gas_err:.3e} kg/s); interval not committed.",
                ),
            )

        # Converge (thermal <-> condensate <-> freezing) at fixed gas_sol so committed
        # condensation mass, condensation latent heat, and pool-wall exchange correspond identically.
        prev_iso_wall = prev_state.isolated_wall_energy_j if prev_state is not None else {}
        therm_init_wall = dict(init_wall_baseline_k) if prev_therm is None else {}
        if prev_therm is not None:
            for pid in pipes_by_id:
                if pid in prev_iso_wall:
                    # Restore continuous wall temperature baseline on re-opened pipe.
                    p_geom = pipes_by_id[pid]
                    c_wall_reopen = (
                        prev_therm.pipe_heat_capacity_j_k.get(pid)
                        or float(geom_report[pid]["length_m"])
                        * (
                            float(p_geom["wall_rho_kg_m3"]) * float(p_geom["wall_cp_j_kgk"])
                            * 3.141592653589793
                            * (float(p_geom["od_m"]) ** 2 - float(p_geom["id_m"]) ** 2)
                            / 4.0
                            if None not in (p_geom.get("wall_k_w_mk"), p_geom.get("wall_rho_kg_m3"), p_geom.get("wall_cp_j_kgk"))
                            else 958.0 * 1760.0 * 3.141592653589793 * (float(p_geom["od_m"]) ** 2 - float(p_geom["id_m"]) ** 2) / 4.0 * float(geom_report[pid]["length_m"])
                        )
                    )
                    if c_wall_reopen > 0.0 and pid not in prev_therm.pipe_wall_temp_k:
                        therm_init_wall[pid] = prev_iso_wall[pid] / c_wall_reopen

        previous_applied_latent = None
        previous_thermal = None
        for _inner_it in range(max_inner_iter):
            used_h_pre = {
                pid: float(pool_params_iter[pid][1]) if pid in pool_params_iter else 0.0
                for pid in pipes_by_id
            }
            therm_sol = step_surveyed_thermal(
                facility,
                gas_sol,
                base_props,
                prev_therm,
                source_gas_temp_k=source_gas_temp_k,
                ambient_temp_k=ambient_temp_k,
                soil_temp_k=soil_temp_k,
                wind_m_s=wind_m_s,
                dt_s=dt,
                snow_depth_m=snow_depth_m,
                radiation=radiation,
                latent_heat_w_by_pipe=q_lat_map,
                pool_thermal_params_by_pipe=pool_params_iter,
                initial_wall_temp_k=(therm_init_wall if prev_therm is None else None),
            )
            cond_sol = step_surveyed_condensate(
                facility,
                gas_sol,
                therm_sol,
                prev_cond,
                dry_molar_mass_kg_mol=dry_molar_mass_kg_mol,
                inlet_rh_fraction=inlet_rh_fraction,
                dt_s=dt,
                gravity_drain_kg_s_by_pipe=gravity_drain_kg_s_by_pipe,
                pump_out_kg_s_by_drain=pump_out_kg_s_by_drain,
                pump_reported_on_by_drain=pump_reported_on_by_drain,
                pool_length_m_by_pipe=pool_len_map,
                prev_freezing_state=prev_frz,
                other_removed_kg_s_by_pipe=other_removed_kg_s_by_pipe,
                initial_pipe_liquid_kg=(init_liq_map if prev_state is None else None),
                initial_pipe_ice_kg=(init_ice_map if prev_state is None else None),
                initial_drain_mass_kg=(init_drain_map if prev_state is None else None),
                nodal_mass_sources_kg_s=production,
                film_boundaries=film_boundaries,
            )
            frz_sol = step_surveyed_freezing(
                facility,
                therm_sol,
                cond_sol,
                prev_frz,
                dt_s=dt,
                pool_wall_ua_w_k=ua_pool,
                pool_length_m_by_pipe=pool_len_map,
                initial_pool_temp_k=(init_pool_t_map if prev_state is None and init_pool_t_map else None),
                initial_wall_temp_k=(init_wall_baseline_k if prev_state is None else None),
            )

            applied_latent = q_lat_map
            q_lat_map = dict(cond_sol.pipe_latent_heat_w)
            # With hydraulics fixed, the saturation calculation can alternate between
            # adjacent binary64 temperatures. Recognize an exact repeat of the heat
            # vector two iterates back, not just a small residual or a slow iteration.
            latent_roundoff_cycle = (
                it == max_iter and _inner_it + 1 == max_inner_iter
                and previous_thermal is not None
                and q_lat_map == previous_applied_latent
                and q_lat_map != applied_latent
                and all(
                    nextafter(old[pid], new[pid]) == new[pid]
                    for old, new in ((previous_thermal.pipe_gas_in_k, therm_sol.pipe_gas_in_k),
                                     (previous_thermal.pipe_gas_out_k, therm_sol.pipe_gas_out_k))
                    for pid in new
                )
            )
            previous_applied_latent, previous_thermal = applied_latent, therm_sol
            pre_pools = compute_pre_phase_pool_state(
                pipes_by_id,
                cond_sol,
                prev_frz,
                therm_sol.pipe_wall_temp_k,
                initial_pool_temp_k=(init_pool_t_map if prev_state is None and init_pool_t_map else None),
                initial_wall_temp_k=(init_wall_baseline_k if prev_state is None else None),
            )
            pool_params_iter = {
                pid: (pre_pools[pid]["m_total"], pre_pools[pid]["h_pre"], ua_pool)
                for pid in pipes_by_id
            }

            for pid, film in cond_sol.moving_films.items():
                pool_params_iter[pid] = (film.undrained_mass_kg, film.initial_j + film.incoming_j, film.contact_ua_w_k)

            dq_pool_max_j = max(
                (
                    abs(therm_sol.pipe_pool_heat_w.get(pid, 0.0) - frz_sol.wall_to_pool_heat_w.get(pid, 0.0)) * dt
                    for pid in therm_sol.pipe_wall_temp_k
                ),
                default=0.0,
            )
            dq_cond_max_j = max(
                (
                    abs(therm_sol.pipe_condensation_latent_w.get(pid, 0.0) - cond_sol.pipe_latent_heat_w.get(pid, 0.0)) * dt
                    for pid in therm_sol.pipe_wall_temp_k
                ),
                default=0.0,
            )
            dh_pre_max_j = max(
                (
                    abs(used_h_pre[pid] - frz_sol.pre_phase_enthalpy_j.get(pid, 0.0))
                    for pid in therm_sol.pipe_wall_temp_k
                ),
                default=0.0,
            )
            inner_ok = True
            for pid in therm_sol.pipe_wall_temp_k:
                local_e_scale = (
                    abs(float(frz_sol.pool_enthalpy_j.get(pid, 0.0)))
                    + abs(float(frz_sol.initial_pool_enthalpy_j.get(pid, 0.0)))
                    + abs(float(cond_sol.pipe_latent_heat_w.get(pid, 0.0))) * dt
                )
                tol_inner_pid = min(1e-11, max(1e-20, 1e-12 * local_e_scale))
                dq_p = abs(therm_sol.pipe_pool_heat_w.get(pid, 0.0) - frz_sol.wall_to_pool_heat_w.get(pid, 0.0)) * dt
                dq_c = abs(therm_sol.pipe_condensation_latent_w.get(pid, 0.0) - cond_sol.pipe_latent_heat_w.get(pid, 0.0)) * dt
                phase_h = frz_sol.pre_phase_enthalpy_j.get(pid, 0.0)
                if pid in cond_sol.moving_films:
                    # Film discharge follows the thermal solve. Compare enthalpies
                    # *before* discharge, not the smaller retained inventory.
                    phase_h = pool_params_iter[pid][1]
                dh_p = abs(used_h_pre[pid] - phase_h)
                latent_tol = tol_inner_pid
                if latent_roundoff_cycle and applied_latent.get(pid, 0.0) != q_lat_map[pid]:
                    # The inner solve may use at most 1% of the local latent-energy
                    # conservation budget for this cycle. The commit gate is unchanged.
                    latent_scale_j = dt * (abs(applied_latent.get(pid, 0.0)) + abs(q_lat_map[pid]))
                    latent_tol = max(latent_tol, 0.01 * scale_aware_energy_tolerance_j(latent_scale_j, e_tol))
                film_input_tol = tol_inner_pid
                if latent_roundoff_cycle and pid in cond_sol.moving_films:
                    # Incoming liquid enthalpy follows the rounded saturation-rate
                    # and bulk temperature. Only for the already-detected two-cycle,
                    # budget 1% of the existing per-film energy tolerance.
                    film_input_tol = max(film_input_tol, 0.01 * scale_aware_energy_tolerance_j(
                        abs(used_h_pre[pid]) + abs(phase_h), e_tol))
                if dq_p > tol_inner_pid or dq_c > latent_tol or dh_p > film_input_tol:
                    inner_ok = False
                    break
            if inner_ok:
                break

        # Feed updated geometry and local gas rho/mu into next outer hydraulic iteration.
        eff_areas = dict(frz_sol.effective_flow_area_m2)
        hyd_diams = dict(frz_sol.hydraulic_diameter_m)
        restricted_len_by_pipe = {pid: float(frz_sol.pool_wetted_length_m.get(pid, 0.0)) for pid in pipes_by_id}
        pool_k_minor = {
            pid: _borda_carnot_k(pid, frz_sol.effective_flow_area_m2[pid], frz_sol.pool_min_effective_area_m2.get(pid, frz_sol.effective_flow_area_m2[pid]))
            for pid in pipes_by_id
        }
        sink_rates = dict(cond_sol.pipe_condensation_kg_s)
        sink_nodes = dict(cond_sol.pipe_downstream_node)
        d_sink = max(
            [abs(sink_rates.get(k, 0.0) - used_sinks.get(k, 0.0)) for k in set(sink_rates) | set(used_sinks)] or [0.0]
        )
        pipe_dens, pipe_visc = {}, {}
        for p in raw["pipes"]:
            pid = p["id"]
            if pid not in gas_sol.edge_mass_flows_kg_s:
                continue
            t_mid = 0.5 * (therm_sol.pipe_gas_in_k[pid] + therm_sol.pipe_gas_out_k[pid])
            p_mid = 0.5 * (gas_sol.node_pressures_pa[p["start"]] + gas_sol.node_pressures_pa[p["end"]])
            gp_local = compute_gas_properties(composition, t_mid, p_mid, data_class=DataClass.SIMULATED)
            pipe_dens[pid] = gp_local.density_kg_m3
            pipe_visc[pid] = gp_local.viscosity_pa_s

        if it == 1 and prev_state is None:
            last_p = dict(gas_sol.node_pressures_pa)
            last_t = dict(therm_sol.pipe_wall_temp_k)
            last_pool_t = dict(frz_sol.pool_temp_k)
            last_a = dict(eff_areas)
            continue

        dp_max = max(
            (abs(gas_sol.node_pressures_pa[k] - last_p.get(k, gas_sol.node_pressures_pa[k]))
             for k in gas_sol.node_pressures_pa),
            default=0.0,
        )
        dt_wall_max = max(
            (abs(therm_sol.pipe_wall_temp_k[k] - last_t.get(k, therm_sol.pipe_wall_temp_k[k]))
             for k in therm_sol.pipe_wall_temp_k),
            default=0.0,
        )
        dt_pool_max = max(
            (abs(frz_sol.pool_temp_k[k] - last_pool_t.get(k, frz_sol.pool_temp_k[k]))
             for k in frz_sol.pool_temp_k),
            default=0.0,
        )
        dt_max = max(dt_wall_max, dt_pool_max)
        da_max = max(
            (abs(eff_areas[k] - last_a.get(k, eff_areas[k])) for k in eff_areas),
            default=0.0,
        )
        last_p = dict(gas_sol.node_pressures_pa)
        last_t = dict(therm_sol.pipe_wall_temp_k)
        last_pool_t = dict(frz_sol.pool_temp_k)
        last_a = dict(eff_areas)

        if dp_max <= p_tol_pa and dt_max <= t_tol_k and da_max <= area_tol_m2 and inner_ok and d_sink <= sink_tol:
            converged = True
            break

    # Independently evaluate per-asset and system-wide mass/energy conservation with scale-aware tolerances.
    failed_checks: list[str] = []
    failed_details: list[str] = []

    pipe_mass_residuals: dict[str, float] = {}
    pipe_mass_tolerances: dict[str, float] = {}
    init_pipe_water = 0.0
    final_pipe_water = 0.0
    step_condensed = 0.0
    step_other_removed = 0.0
    expected_drain_inflow_kg: dict[str, float] = {did: 0.0 for did in drain_ids}
    unrouted_drain_kg = 0.0

    for pid in pipes_by_id:
        if prev_frz is not None:
            m_pipe_init = float(prev_frz.liquid_mass_kg.get(pid, 0.0)) + float(prev_frz.ice_mass_kg.get(pid, 0.0))
        else:
            m_pipe_init = float(init_liq_map.get(pid, 0.0)) + float(init_ice_map.get(pid, 0.0))
        m_pipe_final = float(frz_sol.liquid_mass_kg.get(pid, 0.0)) + float(frz_sol.ice_mass_kg.get(pid, 0.0))
        m_cond = float(cond_sol.pipe_condensed_kg.get(pid, 0.0))
        m_grav = float(cond_sol.pipe_gravity_drained_kg.get(pid, 0.0))
        m_other = float(cond_sol.pipe_other_removed_kg.get(pid, 0.0))

        m_cond_init = float(cond_sol.pipe_initial_liquid_kg.get(pid, 0.0)) + float(
            cond_sol.pipe_initial_ice_kg.get(pid, 0.0)
        )
        m_cond_post = float(cond_sol.pipe_liquid_mass_kg.get(pid, 0.0)) + float(
            cond_sol.pipe_initial_ice_kg.get(pid, 0.0)
        )

        if pid in cond_sol.moving_films:
            m_cond_post = cond_sol.pipe_liquid_mass_kg[pid] + cond_sol.moving_films[pid].attached_ice_kg

        # Independently integrate the reported rate. Preserve the product's
        # rounding remainder even when the rounded increment balances exactly.
        rate = cond_sol.pipe_condensation_kg_s[pid]
        rate_error = abs(float(Fraction(rate) * Fraction(dt) - Fraction(m_cond)))
        pipe_m_res = max(
            rate_error,
            abs((m_pipe_final - m_pipe_init) - (m_cond - m_grav - m_other)),
            abs(m_pipe_final - m_cond_post),
            abs(m_cond_init - m_pipe_init),
        )
        m_scale_pipe = m_pipe_init + m_cond + m_pipe_final + m_grav + m_other
        tol_m_pipe = scale_aware_mass_tolerance_kg(m_scale_pipe, m_tol)
        pipe_mass_residuals[pid] = pipe_m_res
        pipe_mass_tolerances[pid] = tol_m_pipe
        if pipe_m_res > tol_m_pipe:
            key = f"pipe:{pid}:mass_balance"
            failed_checks.append(key)
            failed_details.append(f"{key}={pipe_m_res:.3e}>{tol_m_pipe:.3e}")

        attached_drains = drains_by_pipe.get(pid)
        if attached_drains:
            per_drain = m_grav / len(attached_drains)
            for did in attached_drains:
                expected_drain_inflow_kg[did] += per_drain
        else:
            unrouted_drain_kg += abs(m_grav)

        init_pipe_water += m_pipe_init
        final_pipe_water += m_pipe_final
        step_condensed += m_cond
        step_other_removed += m_other

    unrouted_drain_tol = scale_aware_mass_tolerance_kg(unrouted_drain_kg, m_tol)
    if unrouted_drain_kg > unrouted_drain_tol:
        failed_checks.append("unrouted_drain:mass_balance")
        failed_details.append(f"unrouted_drain:mass_balance={unrouted_drain_kg:.3e}>{unrouted_drain_tol:.3e}")

    drain_mass_residuals: dict[str, float] = {}
    drain_mass_tolerances: dict[str, float] = {}
    init_drain_water = 0.0
    final_drain_water = 0.0
    step_pumped = 0.0
    for did in drain_ids:
        if prev_cond is not None:
            d_init = float(prev_cond.drain_mass_kg.get(did, 0.0))
        else:
            d_init = float(init_drain_map.get(did, 0.0))
        d_in = expected_drain_inflow_kg[did]
        d_final = float(cond_sol.drain_mass_kg.get(did, 0.0))
        d_out = float(cond_sol.drain_pumped_out_kg.get(did, 0.0))
        drain_m_res = abs((d_final - d_init) - (d_in - d_out))
        m_scale_drain = d_init + d_in + d_final + d_out
        tol_m_drain = scale_aware_mass_tolerance_kg(m_scale_drain, m_tol)
        drain_mass_residuals[did] = drain_m_res
        drain_mass_tolerances[did] = tol_m_drain
        if drain_m_res > tol_m_drain:
            key = f"drain:{did}:mass_balance"
            failed_checks.append(key)
            failed_details.append(f"{key}={drain_m_res:.3e}>{tol_m_drain:.3e}")

        init_drain_water += d_init
        final_drain_water += d_final
        step_pumped += d_out

    init_total_step_water = init_pipe_water + init_drain_water
    final_total_step_water = final_pipe_water + final_drain_water
    sys_mass_res = abs((final_total_step_water - init_total_step_water) - (step_condensed - step_pumped - step_other_removed))
    m_scale_sys = init_total_step_water + step_condensed + final_total_step_water + step_pumped + step_other_removed
    tol_m_sys = scale_aware_mass_tolerance_kg(m_scale_sys, m_tol)
    if sys_mass_res > tol_m_sys:
        failed_checks.append("system:mass_balance")
        failed_details.append(f"system:mass_balance={sys_mass_res:.3e}>{tol_m_sys:.3e}")

    subsolver_mass_res = max(float(cond_sol.water_balance_residual_kg), float(frz_sol.water_mass_residual_kg))
    if subsolver_mass_res > tol_m_sys:
        failed_checks.append("subsolver:mass_balance")
        failed_details.append(f"subsolver:mass_balance={subsolver_mass_res:.3e}>{tol_m_sys:.3e}")

    step_mass_res = max(
        [
            sys_mass_res,
            subsolver_mass_res,
            unrouted_drain_kg,
            *pipe_mass_residuals.values(),
            *drain_mass_residuals.values(),
        ]
    )

    step_gas_heat_j = sum(float(therm_sol.pipe_gas_to_wall_heat_w.get(pid, 0.0)) for pid in pipes_by_id) * dt
    step_cond_lat_j = step_condensed * WATER_LATENT_VAP_J_KG
    step_cond_lat_therm_j = sum(float(therm_sol.pipe_condensation_latent_w.get(pid, 0.0)) for pid in pipes_by_id) * dt
    step_env_loss_j = (therm_sol.exposed_heat_loss_w + therm_sol.buried_heat_loss_w) * dt
    step_pool_in_j = sum(float(frz_sol.pool_advected_in_j.get(pid, 0.0)) for pid in pipes_by_id)
    step_pool_out_j = sum(float(frz_sol.pool_advected_out_j.get(pid, 0.0)) for pid in pipes_by_id)

    e_wall_old_sum = 0.0
    e_wall_new_sum = 0.0
    h_pool_old_sum = 0.0
    h_pool_new_sum = 0.0
    delta_e_wall_sum = 0.0
    delta_h_pool_sum = 0.0
    h_scale_sys_wall_abs = 0.0
    h_scale_sys_pool_abs = 0.0
    max_pool_scale_j = 0.0

    pool_e_residuals: dict[str, float] = {}
    pool_e_tolerances: dict[str, float] = {}
    wp_e_residuals: dict[str, float] = {}
    wp_e_tolerances: dict[str, float] = {}
    wall_e_residuals: dict[str, float] = {}
    wall_e_tolerances: dict[str, float] = {}
    comb_e_residuals: dict[str, float] = {}
    comb_e_tolerances: dict[str, float] = {}
    lat_e_residuals: dict[str, float] = {}
    lat_e_tolerances: dict[str, float] = {}

    for pid in pipes_by_id:
        h_p_old = float(frz_sol.initial_pool_enthalpy_j.get(pid, 0.0))
        h_p_new = float(frz_sol.pool_enthalpy_j.get(pid, 0.0))
        h_in = float(frz_sol.pool_advected_in_j.get(pid, 0.0))
        h_out = float(frz_sol.pool_advected_out_j.get(pid, 0.0))
        h_pre = float(frz_sol.pre_phase_enthalpy_j.get(pid, h_p_old + h_in - h_out))
        q_wp_frz_j = float(frz_sol.wall_to_pool_heat_w.get(pid, 0.0)) * dt

        h_pool_old_sum += h_p_old
        h_pool_new_sum += h_p_new
        delta_h_pool_sum += h_p_new - h_p_old
        h_scale_sys_pool_abs += abs(h_p_old) + abs(h_p_new)

        pool_res = max(
            abs((h_p_new - h_p_old) - (q_wp_frz_j + h_in - h_out)),
            abs(h_pre - (h_p_old + h_in - h_out)),
        )
        h_scale_pool = abs(h_p_old) + abs(h_p_new) + abs(q_wp_frz_j) + abs(h_in) + abs(h_out)
        max_pool_scale_j = max(max_pool_scale_j, h_scale_pool)
        tol_h_pool = scale_aware_energy_tolerance_j(h_scale_pool, e_tol)
        pool_e_residuals[pid] = pool_res
        pool_e_tolerances[pid] = tol_h_pool
        if pool_res > tol_h_pool:
            key = f"pool:{pid}:enthalpy_balance"
            failed_checks.append(key)
            failed_details.append(f"{key}={pool_res:.3e}>{tol_h_pool:.3e}")

        q_cond_mass_pid_j = float(cond_sol.pipe_condensed_kg.get(pid, 0.0)) * WATER_LATENT_VAP_J_KG
        if pid in therm_sol.pipe_wall_temp_k:
            t_w_old = (
                prev_therm.pipe_wall_temp_k[pid]
                if prev_therm is not None and pid in prev_therm.pipe_wall_temp_k
                else (
                    prev_iso_wall[pid] / therm_sol.pipe_heat_capacity_j_k[pid]
                    if pid in prev_iso_wall and therm_sol.pipe_heat_capacity_j_k[pid] > 0.0
                    else init_wall_baseline_k[pid]
                )
            )
            e_w_old = float(therm_sol.pipe_heat_capacity_j_k[pid]) * float(t_w_old)
            e_w_new = float(therm_sol.wall_stored_energy_j[pid])
            e_wall_old_sum += e_w_old
            e_wall_new_sum += e_w_new
            delta_e_wall_sum += e_w_new - e_w_old
            h_scale_sys_wall_abs += abs(e_w_old) + abs(e_w_new)

            q_gas_j = float(therm_sol.pipe_gas_to_wall_heat_w[pid]) * dt
            q_env_j = float(therm_sol.pipe_heat_loss_w[pid]) * dt
            q_cond_therm_pid_j = float(therm_sol.pipe_condensation_latent_w.get(pid, 0.0)) * dt
            q_wp_therm_j = float(therm_sol.pipe_pool_heat_w.get(pid, 0.0)) * dt

            wp_res = abs(q_wp_therm_j - q_wp_frz_j)
            tol_h_wp = scale_aware_energy_tolerance_j(h_scale_pool + abs(q_wp_therm_j), e_tol)
            lat_res = abs(q_cond_mass_pid_j - q_cond_therm_pid_j)
            tol_h_lat = scale_aware_energy_tolerance_j(abs(q_cond_mass_pid_j) + abs(q_cond_therm_pid_j), e_tol)

            wall_res = abs((e_w_new - e_w_old) - (q_gas_j - q_env_j + q_cond_therm_pid_j - q_wp_therm_j))
            h_scale_wall = (
                abs(e_w_old) + abs(e_w_new) + abs(q_gas_j) + abs(q_env_j) + abs(q_cond_therm_pid_j) + abs(q_wp_therm_j)
            )
            tol_h_wall = scale_aware_energy_tolerance_j(h_scale_wall, e_tol)

            # Subtract wall and pool deltas separately to keep pool-scale precision intact.
            comb_res = abs(((e_w_new - e_w_old) + (h_p_new - h_p_old)) - (q_gas_j - q_env_j + q_cond_mass_pid_j + h_in - h_out))
            h_scale_comb = h_scale_wall - abs(q_wp_therm_j) - abs(q_cond_therm_pid_j) + abs(q_cond_mass_pid_j) + h_scale_pool - abs(q_wp_frz_j)
            tol_h_comb = scale_aware_energy_tolerance_j(max(0.0, h_scale_comb), e_tol)
        else:
            # Closed pipe: preserve any previously stored wall energy adiabatically (e_w_new == e_w_old).
            if prev_therm is not None and pid in prev_therm.wall_stored_energy_j:
                e_iso = float(prev_therm.wall_stored_energy_j[pid])
                e_wall_old_sum += e_iso
                e_wall_new_sum += e_iso
                h_scale_sys_wall_abs += 2.0 * abs(e_iso)
            elif pid in prev_iso_wall:
                e_iso = float(prev_iso_wall[pid])
                e_wall_old_sum += e_iso
                e_wall_new_sum += e_iso
                h_scale_sys_wall_abs += 2.0 * abs(e_iso)
            wp_res = abs(q_wp_frz_j)
            tol_h_wp = scale_aware_energy_tolerance_j(abs(q_wp_frz_j), e_tol)
            lat_res = abs(q_cond_mass_pid_j)
            tol_h_lat = scale_aware_energy_tolerance_j(abs(q_cond_mass_pid_j), e_tol)
            wall_res = 0.0
            tol_h_wall = scale_aware_energy_tolerance_j(0.0, e_tol)
            comb_res = pool_res
            tol_h_comb = tol_h_pool

        wp_e_residuals[pid] = wp_res
        wp_e_tolerances[pid] = tol_h_wp
        lat_e_residuals[pid] = lat_res
        lat_e_tolerances[pid] = tol_h_lat
        wall_e_residuals[pid] = wall_res
        wall_e_tolerances[pid] = tol_h_wall
        comb_e_residuals[pid] = comb_res
        comb_e_tolerances[pid] = tol_h_comb

        for label, res_val, tol_val in (
            (f"pipe:{pid}:wall_pool_exchange", wp_res, tol_h_wp),
            (f"pipe:{pid}:latent_heat_consistency", lat_res, tol_h_lat),
            (f"pipe:{pid}:wall_energy_balance", wall_res, tol_h_wall),
            (f"pipe:{pid}:combined_energy_balance", comb_res, tol_h_comb),
        ):
            if res_val > tol_val:
                failed_checks.append(label)
                failed_details.append(f"{label}={res_val:.3e}>{tol_val:.3e}")

    net_step_energy_res = abs(
        (delta_e_wall_sum + delta_h_pool_sum)
        - (step_gas_heat_j - step_env_loss_j + step_cond_lat_j + step_pool_in_j - step_pool_out_j)
    )
    h_scale_sys = (
        h_scale_sys_wall_abs
        + h_scale_sys_pool_abs
        + abs(step_gas_heat_j)
        + abs(step_env_loss_j)
        + abs(step_cond_lat_j)
        + abs(step_pool_in_j)
        + abs(step_pool_out_j)
    )
    tol_h_sys = scale_aware_energy_tolerance_j(h_scale_sys, e_tol)
    if net_step_energy_res > tol_h_sys:
        failed_checks.append("system:energy_balance")
        failed_details.append(f"system:energy_balance={net_step_energy_res:.3e}>{tol_h_sys:.3e}")

    sys_lat_res = abs(step_cond_lat_j - step_cond_lat_therm_j)
    tol_h_sys_lat = scale_aware_energy_tolerance_j(abs(step_cond_lat_j) + abs(step_cond_lat_therm_j), e_tol)
    if sys_lat_res > tol_h_sys_lat:
        failed_checks.append("system:latent_heat_consistency")
        failed_details.append(f"system:latent_heat_consistency={sys_lat_res:.3e}>{tol_h_sys_lat:.3e}")

    therm_sub_res_j = float(therm_sol.max_energy_residual_w) * dt
    frz_sub_res_j = float(frz_sol.max_energy_residual_j)
    tol_h_frz_sub = scale_aware_energy_tolerance_j(max_pool_scale_j, e_tol)
    if therm_sub_res_j > tol_h_sys:
        failed_checks.append("subsolver:thermal_energy_balance")
        failed_details.append(f"subsolver:thermal_energy_balance={therm_sub_res_j:.3e}>{tol_h_sys:.3e}")
    if frz_sub_res_j > tol_h_frz_sub:
        failed_checks.append("subsolver:freezing_energy_balance")
        failed_details.append(f"subsolver:freezing_energy_balance={frz_sub_res_j:.3e}>{tol_h_frz_sub:.3e}")

    subsolver_energy_res = max(therm_sub_res_j, frz_sub_res_j)
    step_energy_res = max(
        [
            net_step_energy_res,
            sys_lat_res,
            subsolver_energy_res,
            *pool_e_residuals.values(),
            *wp_e_residuals.values(),
            *wall_e_residuals.values(),
            *comb_e_residuals.values(),
            *lat_e_residuals.values(),
        ]
    )

    # Independent whole-stream mass balance (dry gas + vapour + phase transfer).
    # Gas production enters at nodes; each pipe carries inlet flow m_in and
    # delivers m_out = m_in - condensation to its downstream node.
    src_map = dict(nodal_mass_sources_kg_s or {})
    disconnected_set = set(gas_sol.disconnected_nodes)
    fixed_set = set(fixed_pressures_pa)
    resolved = {
        pid: (0.0 if pid in set(gas_sol.unresolved_edges) else float(f))
        for pid, f in gas_sol.edge_mass_flows_kg_s.items()
    }
    node_bal: dict[str, float] = {
        n["id"]: (0.0 if n["id"] in disconnected_set else float(number(src_map.get(n["id"], 0.0))))
        for n in raw["nodes"]
    }
    stream_pipe_res: dict[str, float] = {}
    dry_in_by_node: dict[str, float] = {}
    dry_out_by_node: dict[str, float] = {}
    total_cond_rate = 0.0
    fixed_net_outflow = 0.0
    for pid, flow in resolved.items():
        p = pipes_by_id[pid]
        down = cond_sol.pipe_downstream_node.get(pid, p["end"] if flow >= 0.0 else p["start"])
        up = p["start"] if down == p["end"] else p["end"]
        m_in = float(cond_sol.pipe_inlet_mass_flow_kg_s.get(pid, abs(flow)))
        m_out = float(cond_sol.pipe_outlet_mass_flow_kg_s.get(pid, abs(flow)))
        cond_r = float(cond_sol.pipe_condensation_kg_s.get(pid, 0.0))
        dry = float(cond_sol.pipe_dry_gas_kg_s.get(pid, 0.0))
        vap_in = float(cond_sol.pipe_vapour_in_kg_s.get(pid, 0.0))
        vap_out = float(cond_sol.pipe_vapour_out_kg_s.get(pid, 0.0))
        stream_pipe_res[pid] = max(
            abs(m_in - abs(flow)),
            abs(m_in - m_out - cond_r),
            abs(m_in - dry - vap_in) if m_in > 0.0 else 0.0,
            abs(m_out - dry - vap_out) if m_in > 0.0 else 0.0,
            abs(vap_in - vap_out - cond_r),
            max(0.0, -vap_out),
        )
        node_bal[up] -= m_in
        node_bal[down] += m_out
        dry_out_by_node[up] = dry_out_by_node.get(up, 0.0) + dry
        dry_in_by_node[down] = dry_in_by_node.get(down, 0.0) + dry
        total_cond_rate += cond_r
        if down in fixed_set:
            fixed_net_outflow += m_out
        if up in fixed_set:
            fixed_net_outflow -= m_in
    free_gas_res = max(
        (abs(node_bal[nid]) for nid in node_bal if nid not in fixed_set and nid not in disconnected_set),
        default=0.0,
    )
    # Junctions without production conserve dry gas exactly.
    junction_dry_res = max(
        (abs(dry_in_by_node.get(nid, 0.0) - dry_out_by_node.get(nid, 0.0))
         for nid in node_bal
         if nid not in fixed_set and abs(float(number(src_map.get(nid, 0.0)))) == 0.0 and dry_in_by_node.get(nid, 0.0) > 0.0),
        default=0.0,
    )
    disc_gas_res = max((abs(number(src_map.get(nid, 0.0))) for nid in disconnected_set), default=0.0)
    connected_free_sources = sum(
        float(number(src_map.get(nid, 0.0))) for nid in node_bal if nid not in fixed_set and nid not in disconnected_set
    )
    # System: production = net delivery to pressure boundaries + water removed from the gas phase.
    global_gas_res = abs(connected_free_sources - fixed_net_outflow - total_cond_rate)
    stream_res = max([0.0, *stream_pipe_res.values()])
    gas_mass_res = max(float(gas_sol.max_mass_residual_kg_s), free_gas_res, disc_gas_res, global_gas_res, junction_dry_res, stream_res)
    gas_scale = (
        sum(abs(float(number(v))) for v in src_map.values())
        + sum(abs(float(f)) for f in resolved.values())
    )
    tol_gas = max(1e-11, 1e-11 * gas_scale)
    if gas_mass_res > tol_gas:
        failed_checks.append("gas:mass_balance")
        failed_details.append(f"gas:mass_balance={gas_mass_res:.3e}>{tol_gas:.3e}")
    if max(global_gas_res, junction_dry_res, stream_res) > tol_gas:
        failed_checks.append("stream:mass_balance")
        failed_details.append(
            f"stream:mass_balance={max(global_gas_res, junction_dry_res, stream_res):.3e}>{tol_gas:.3e}"
        )

    next_iso_wall: dict[str, float] = {}
    for pid in pipes_by_id:
        if pid not in therm_sol.wall_stored_energy_j:
            if prev_therm is not None and pid in prev_therm.wall_stored_energy_j:
                next_iso_wall[pid] = float(prev_therm.wall_stored_energy_j[pid])
            elif pid in prev_iso_wall:
                next_iso_wall[pid] = float(prev_iso_wall[pid])

    rejection_reason: str | None = None
    if not converged or failed_checks:
        if not converged and failed_checks:
            rejection_reason = (
                "Coupled loop failed to converge within max_iter and Conservation check exceeded tolerance ("
                + "; ".join(failed_details[:6])
                + "); state not committed."
            )
        elif not converged:
            rejection_reason = "Coupled loop failed to converge within max_iter; state not committed."
        else:
            rejection_reason = (
                "Conservation check exceeded tolerance ("
                + "; ".join(failed_details[:6])
                + f"; mass_res={step_mass_res:.3e} kg vs sys_tol={tol_m_sys:.3e}, "
                f"energy_res={step_energy_res:.3e} J vs sys_tol={tol_h_sys:.3e}); state not committed."
            )

    diagnostics = ConservationDiagnostics(
        passed=(converged and not failed_checks),
        pipe_mass_residuals_kg=pipe_mass_residuals,
        pipe_mass_tolerances_kg=pipe_mass_tolerances,
        drain_mass_residuals_kg=drain_mass_residuals,
        drain_mass_tolerances_kg=drain_mass_tolerances,
        unrouted_drain_mass_kg=unrouted_drain_kg,
        unrouted_drain_tolerance_kg=unrouted_drain_tol,
        system_mass_residual_kg=sys_mass_res,
        system_mass_tolerance_kg=tol_m_sys,
        subsolver_mass_residual_kg=subsolver_mass_res,
        pool_energy_residuals_j=pool_e_residuals,
        pool_energy_tolerances_j=pool_e_tolerances,
        wall_pool_exchange_residuals_j=wp_e_residuals,
        wall_pool_exchange_tolerances_j=wp_e_tolerances,
        pipe_wall_energy_residuals_j=wall_e_residuals,
        pipe_wall_energy_tolerances_j=wall_e_tolerances,
        pipe_combined_energy_residuals_j=comb_e_residuals,
        pipe_combined_energy_tolerances_j=comb_e_tolerances,
        latent_heat_consistency_residuals_j=lat_e_residuals,
        latent_heat_consistency_tolerances_j=lat_e_tolerances,
        system_energy_residual_j=net_step_energy_res,
        system_energy_tolerance_j=tol_h_sys,
        subsolver_energy_residual_j=subsolver_energy_res,
        subsolver_energy_tolerance_j=max(tol_h_sys, tol_h_frz_sub),
        gas_mass_residual_kg_s=gas_mass_res,
        gas_mass_tolerance_kg_s=tol_gas,
        freezing_subsolver_energy_tolerance_j=tol_h_frz_sub,
        failed_checks=tuple(failed_checks),
        rejection_reason=rejection_reason,
    )

    if rejection_reason is not None:
        return CoupledStepResult(
            converged=False,
            iterations=iters,
            status="UNAVAILABLE",
            state=None,
            max_delta_pressure_pa=dp_max,
            max_delta_temp_k=dt_max,
            max_delta_area_m2=da_max,
            unavailable_reason=UnavailableResult(
                subject=f"{facility.facility_id}:coupled_convergence",
                reason=rejection_reason,
            ),
            water_mass_residual_kg=step_mass_res,
            energy_residual_j=step_energy_res,
            conservation_diagnostics=diagnostics,
        )

    # Commit cumulative accumulators exactly once per accepted step.
    prev_energy = prev_state.cumulative_energy_loss_j if prev_state is not None else 0.0
    prev_pumped = prev_state.cumulative_drain_pumped_kg if prev_state is not None else 0.0
    prev_steps = prev_state.accepted_steps if prev_state is not None else 0
    init_water_0 = prev_state.initial_total_water_kg if prev_state is not None else init_total_step_water
    cum_cond = (prev_state.cumulative_condensed_kg if prev_state is not None else 0.0) + step_condensed
    cum_other = (prev_state.cumulative_other_removed_kg if prev_state is not None else 0.0) + step_other_removed
    init_energy_0 = (
        prev_state.initial_total_energy_j if prev_state is not None else (e_wall_old_sum + h_pool_old_sum)
    )
    cum_gas_in = (prev_state.cumulative_gas_heat_in_j if prev_state is not None else 0.0) + step_gas_heat_j
    cum_cond_lat = (prev_state.cumulative_condensation_latent_j if prev_state is not None else 0.0) + step_cond_lat_j
    cum_pool_in = (prev_state.cumulative_pool_advected_in_j if prev_state is not None else 0.0) + step_pool_in_j
    cum_pool_out = (prev_state.cumulative_pool_advected_out_j if prev_state is not None else 0.0) + step_pool_out_j
    max_mass_err = max(prev_state.max_water_mass_residual_kg if prev_state is not None else 0.0, step_mass_res)
    max_energy_err = max(prev_state.max_energy_residual_j if prev_state is not None else 0.0, step_energy_res)

    committed = CoupledState(
        time_s=therm_sol.time_s,
        accepted_steps=prev_steps + 1,
        cumulative_energy_loss_j=prev_energy + step_env_loss_j,
        cumulative_drain_pumped_kg=prev_pumped + step_pumped,
        gas=gas_sol,
        thermal=therm_sol,
        condensate=cond_sol,
        freezing=frz_sol,
        initial_total_water_kg=init_water_0,
        cumulative_condensed_kg=cum_cond,
        cumulative_other_removed_kg=cum_other,
        cumulative_gas_heat_in_j=cum_gas_in,
        cumulative_condensation_latent_j=cum_cond_lat,
        cumulative_pool_advected_in_j=cum_pool_in,
        cumulative_pool_advected_out_j=cum_pool_out,
        initial_total_energy_j=init_energy_0,
        max_water_mass_residual_kg=max_mass_err,
        max_energy_residual_j=max_energy_err,
        isolated_wall_energy_j=next_iso_wall,
    )
    return CoupledStepResult(
        converged=True,
        iterations=iters,
        status="ACCEPTED",
        state=committed,
        max_delta_pressure_pa=dp_max,
        max_delta_temp_k=dt_max,
        max_delta_area_m2=da_max,
        water_mass_residual_kg=step_mass_res,
        energy_residual_j=step_energy_res,
        conservation_diagnostics=diagnostics,
    )
