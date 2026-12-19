"""Thermal diagnostics for Hansville and spatial pipe/wall/soil solver for surveyed nets."""
from dataclasses import dataclass, field
from math import acosh, exp, log, pi, sqrt

from .radiation import RadiationBoundary
from physics.data import (
    DataClass,
    MeasurementStatus,
    SourceCitation,
    TrackedQuantity,
    UnavailableResult,
)
from physics.data.units import KELVIN_OFFSET
from physics.gas.hydraulics import SurveyedGasSolution
from physics.gas.properties import (
    GasComposition,
    GasProperties,
    compute_gas_properties,
    compute_hansville_scfm_mass_flow,
    validate_hansville_composition_evidence,
)
from physics.network.engineering import (
    exposed_loss_w_m2,
    ground_flux_w_m2,
    wall_benchmark,
)
from physics.network.geometry import number
from physics.network.partial import (
    CapabilityMatrix,
    PartialFacility,
    SyntheticRegressionFacility,
    VerificationClaim,
    VerifiedEvidenceRecord,
    verify_matrix_evidence_binding,
)

DEFAULT_EXPOSED_H_FLOOR_W_M2K = 2.0
FREEZING_POINT_K = KELVIN_OFFSET
FUSION_LATENT_J_KG = 334000.0
LIQUID_WATER_CP_J_KG_K = 4184.0
SOLID_ICE_CP_J_KG_K = 2090.0


def solve_pool_enthalpy_implicit(
    m_total_kg: float,
    h_pre_j: float,
    t_wall_k: float,
    ua_pool_w_k: float,
    dt_s: float,
) -> tuple[float, float, float, float, float]:
    """Solve implicit Backward-Euler pool energy/phase state for fixed pipe wall T_wall.

    Solves H(T_p) - H_pre = UA_pool * dt * (T_wall - T_p) relative to solid ice at
    273.15 K (0 J). Unconditionally stable across all m_total > 0 and dt_s > 0.

    Returns (t_pool_new_k, h_new_j, m_liq_new_kg, m_ice_new_kg, q_wall_to_pool_w).
    """
    m_tot = float(number(m_total_kg))
    h_pre = float(number(h_pre_j))
    t_w = float(number(t_wall_k))
    ua = float(number(ua_pool_w_k))
    dt = float(number(dt_s))
    if dt <= 0.0 or ua < 0.0 or m_tot < 0.0:
        raise ValueError("invalid pool solver inputs")
    if m_tot <= 0.0:
        return t_w, 0.0, 0.0, 0.0, 0.0
    if ua == 0.0:
        max_lat_ua0 = m_tot * FUSION_LATENT_J_KG
        if h_pre <= 0.0:
            t_ua0 = FREEZING_POINT_K + (h_pre / (m_tot * SOLID_ICE_CP_J_KG_K))
            return t_ua0, h_pre, 0.0, m_tot, 0.0
        if h_pre >= max_lat_ua0:
            t_ua0 = FREEZING_POINT_K + ((h_pre - max_lat_ua0) / (m_tot * LIQUID_WATER_CP_J_KG_K))
            return t_ua0, h_pre, m_tot, 0.0, 0.0
        m_liq_ua0 = min(m_tot, max(0.0, h_pre / FUSION_LATENT_J_KG))
        return FREEZING_POINT_K, h_pre, m_liq_ua0, m_tot - m_liq_ua0, 0.0

    k = ua * dt
    r_rhs = h_pre + k * t_w
    max_lat = m_tot * FUSION_LATENT_J_KG
    c_ice_tot = m_tot * SOLID_ICE_CP_J_KG_K
    c_liq_tot = m_tot * LIQUID_WATER_CP_J_KG_K
    if r_rhs <= k * FREEZING_POINT_K:
        t_new = FREEZING_POINT_K + (h_pre + k * (t_w - FREEZING_POINT_K)) / (c_ice_tot + k)
        h_new = c_ice_tot * (t_new - FREEZING_POINT_K)
        m_ice = m_tot
        m_liq = 0.0
        q_wall_to_pool = ua * (c_ice_tot * (t_w - FREEZING_POINT_K) - h_pre) / (c_ice_tot + k)
    elif r_rhs >= max_lat + k * FREEZING_POINT_K:
        t_new = FREEZING_POINT_K + ((h_pre - max_lat) + k * (t_w - FREEZING_POINT_K)) / (c_liq_tot + k)
        h_new = max_lat + c_liq_tot * (t_new - FREEZING_POINT_K)
        m_liq = m_tot
        m_ice = 0.0
        q_wall_to_pool = ua * (c_liq_tot * (t_w - FREEZING_POINT_K) - (h_pre - max_lat)) / (c_liq_tot + k)
    else:
        t_new = FREEZING_POINT_K
        h_new = h_pre + k * (t_w - FREEZING_POINT_K)
        m_liq = min(m_tot, max(0.0, h_new / FUSION_LATENT_J_KG))
        m_ice = m_tot - m_liq
        q_wall_to_pool = ua * (t_w - FREEZING_POINT_K)
    return t_new, h_new, m_liq, m_ice, q_wall_to_pool


def _linearize_pool_exchange_for_wall(
    m_total_kg: float,
    h_pre_j: float,
    ua_pool_w_k: float,
    dt_s: float,
    a_wall_w: float,
    b_wall_w_k: float,
) -> tuple[float, float]:
    """Select exact active piecewise-linear pool conductance (g_eff, t_eff) for wall solve."""
    if m_total_kg <= 0.0 or ua_pool_w_k <= 0.0:
        return 0.0, FREEZING_POINT_K
    c_ice_tot = m_total_kg * SOLID_ICE_CP_J_KG_K
    c_liq_tot = m_total_kg * LIQUID_WATER_CP_J_KG_K
    if c_ice_tot <= 0.0 or c_liq_tot <= 0.0:
        return 0.0, FREEZING_POINT_K
    k = ua_pool_w_k * dt_s
    t_a = FREEZING_POINT_K - (h_pre_j / k)
    q_wall_ta = a_wall_w - b_wall_w_k * t_a
    q_pool_ta = -h_pre_j / dt_s
    if q_wall_ta <= q_pool_ta:
        c_ice_rate = c_ice_tot / dt_s
        g_eff = (ua_pool_w_k * c_ice_rate) / (ua_pool_w_k + c_ice_rate)
        t_eff = FREEZING_POINT_K + (h_pre_j / c_ice_tot)
        return g_eff, t_eff

    max_lat = m_total_kg * FUSION_LATENT_J_KG
    t_b = FREEZING_POINT_K + ((max_lat - h_pre_j) / k)
    q_wall_tb = a_wall_w - b_wall_w_k * t_b
    q_pool_tb = (max_lat - h_pre_j) / dt_s
    if q_wall_tb >= q_pool_tb:
        c_liq_rate = c_liq_tot / dt_s
        g_eff = (ua_pool_w_k * c_liq_rate) / (ua_pool_w_k + c_liq_rate)
        t_eff = FREEZING_POINT_K + ((h_pre_j - max_lat) / c_liq_tot)
        return g_eff, t_eff

    return ua_pool_w_k, FREEZING_POINT_K


@dataclass(frozen=True)
class BlowerTempRiseRecord:
    """Observed port-to-port temperature rise across Hansville blowers (not motor/work heat)."""

    quarter: str
    measurement_datetime: str | None
    observed_temp_rise_k: TrackedQuantity
    limitations: str
    quality_flags: tuple[str, ...]
    citation: SourceCitation


@dataclass(frozen=True)
class ThermalScreeningRecord:
    """Measured temperature screening relative to 0 C with source-backed flags only."""

    asset_id: str
    quarter: str
    measurement_datetime: str | None
    temp_c: TrackedQuantity
    margin_above_zero_c: float | None
    anomaly_excluded: bool
    quality_flags: tuple[str, ...]
    citation: SourceCitation
    note: str


@dataclass(frozen=True)
class BlowerEnthalpyResult:
    """Gated sensible enthalpy change m_dot * cp * dT across Hansville blower ports."""

    quarter: str
    mass_flow_kg_s: TrackedQuantity
    cp_j_kg_k: float
    observed_temp_rise_k: TrackedQuantity
    sensible_enthalpy_rate_w: TrackedQuantity
    limitations: str


@dataclass(frozen=True)
class SurveyedThermalState:
    """Pipe-segment thermal state (K, W, J) on a surveyed/synthetic network."""

    time_s: float
    pipe_wall_temp_k: dict[str, float]
    pipe_gas_in_k: dict[str, float]
    pipe_gas_out_k: dict[str, float]
    node_gas_temp_k: dict[str, float]
    exposed_heat_loss_w: float
    buried_heat_loss_w: float
    pipe_heat_loss_w: dict[str, float]
    wall_stored_energy_j: dict[str, float]
    max_energy_residual_w: float
    data_class: DataClass
    pipe_pool_heat_w: dict[str, float] = field(default_factory=dict)
    pipe_condensation_latent_w: dict[str, float] = field(default_factory=dict)
    pipe_gas_to_wall_heat_w: dict[str, float] = field(default_factory=dict)
    pipe_heat_capacity_j_k: dict[str, float] = field(default_factory=dict)
    outer_surface_k: dict[str, float] = field(default_factory=dict)
    radiation_loss_w: dict[str, float] = field(default_factory=dict)
    convection_loss_w: dict[str, float] = field(default_factory=dict)
    radiation_basis: str = 'not supplied' 


def extract_blower_temp_rises(partial: PartialFacility) -> tuple[BlowerTempRiseRecord, ...]:
    """Extract DERIVED observed temperature rises from Hansville blower.csv."""
    if not isinstance(partial, PartialFacility):
        raise ValueError("PartialFacility required")
    records = []
    for row in partial.dataset.blowers:
        if row.observed_temp_rise_k.status == MeasurementStatus.AVAILABLE:
            records.append(
                BlowerTempRiseRecord(
                    quarter=row.quarter,
                    measurement_datetime=row.measurement_datetime,
                    observed_temp_rise_k=row.observed_temp_rise_k,
                    limitations=(
                        "Observed temperature difference between Blower Inlet and Blower Outlet "
                        "(5-7 minutes apart); not compression work or motor heat."
                    ),
                    quality_flags=row.quality_flags,
                    citation=row.citation,
                )
            )
    return tuple(records)


def screen_hansville_thermal_records(partial: PartialFacility) -> tuple[ThermalScreeningRecord, ...]:
    """Screen REAL temperatures vs 0 C using source-backed quality flags (no 110 F rule)."""
    if not isinstance(partial, PartialFacility):
        raise ValueError("PartialFacility required")
    out = []
    for w in partial.dataset.wells:
        if w.wellhead_temp_c.status != MeasurementStatus.AVAILABLE:
            continue
        is_anomaly = "ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE" in w.quality_flags
        margin = None if is_anomaly else float(w.wellhead_temp_c.value)
        out.append(
            ThermalScreeningRecord(
                asset_id=w.asset_id,
                quarter=w.quarter,
                measurement_datetime=w.measurement_datetime,
                temp_c=w.wellhead_temp_c,
                margin_above_zero_c=margin,
                anomaly_excluded=is_anomaly,
                quality_flags=w.quality_flags,
                citation=w.citation,
                note=(
                    "Excluded from 0 C margin screening due to source flag ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE."
                    if is_anomaly
                    else "Temperature margin vs 0 C only; does not imply condensation, ice, or blockage."
                ),
            )
        )
    for b in partial.dataset.blowers:
        if b.gas_temp_c.status != MeasurementStatus.AVAILABLE:
            continue
        out.append(
            ThermalScreeningRecord(
                asset_id=f"BLOWER-COMP:{b.port}",
                quarter=b.quarter,
                measurement_datetime=b.measurement_datetime,
                temp_c=b.gas_temp_c,
                margin_above_zero_c=float(b.gas_temp_c.value),
                anomaly_excluded=False,
                quality_flags=b.quality_flags,
                citation=b.citation,
                note="Temperature margin vs 0 C only; does not imply condensation, ice, or blockage.",
            )
        )
    return tuple(out)


def compute_blower_sensible_enthalpy(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | None,
    quarter: str,
    composition_fractions: dict[str, float],
) -> BlowerEnthalpyResult | UnavailableResult:
    """Compute gated m_dot * cp * dT for a quarter without barometric or inH2O dependency."""
    bound, err = verify_matrix_evidence_binding(
        matrix,
        partial,
        "blower_sensible_enthalpy_rate",
        (
            VerificationClaim.SCFM_STANDARD_CONDITIONS,
            VerificationClaim.BALANCE_GAS_SPECIATION,
            VerificationClaim.DRY_WET_MOISTURE_BASIS,
            VerificationClaim.MOLECULAR_WEIGHT_BASIS,
            VerificationClaim.BLOWER_STEADY_FLOW,
            VerificationClaim.HEAT_CAPACITY_BASIS,
        ),
        verified_evidence,
    )
    if err is not None:
        return err

    inlet = next(
        (b for b in partial.dataset.blowers if b.quarter == quarter and b.port == "Blower Inlet"),
        None,
    )
    outlet = next(
        (b for b in partial.dataset.blowers if b.quarter == quarter and b.port == "Blower Outlet"),
        None,
    )
    if (
        inlet is None
        or outlet is None
        or inlet.gas_temp_k.status != MeasurementStatus.AVAILABLE
        or outlet.gas_temp_k.status != MeasurementStatus.AVAILABLE
        or outlet.observed_temp_rise_k.status != MeasurementStatus.AVAILABLE
    ):
        return UnavailableResult(
            subject=f"hansville:{quarter}:blower_sensible_enthalpy",
            reason="Missing Blower Inlet/Outlet gas temperature or observed temperature rise.",
            missing_fields=("blower_inlet.gas_temp_k", "blower_outlet.gas_temp_k", "observed_temp_rise_k"),
        )
    m_dot_qty = compute_hansville_scfm_mass_flow(
        partial, matrix, verified_evidence, inlet.flow_rate_scfm, composition_fractions
    )
    if isinstance(m_dot_qty, UnavailableResult):
        return m_dot_qty

    scfm_basis = bound[VerificationClaim.SCFM_STANDARD_CONDITIONS].verified_basis
    cp_basis = bound[VerificationClaim.HEAT_CAPACITY_BASIS].verified_basis
    steady_basis = bound[VerificationClaim.BLOWER_STEADY_FLOW].verified_basis
    comp = validate_hansville_composition_evidence(
        partial, bound, composition_fractions, inlet.flow_rate_scfm
    )
    t_mean_k = 0.5 * (number(inlet.gas_temp_k.value) + number(outlet.gas_temp_k.value))
    props = compute_gas_properties(comp, t_mean_k, scfm_basis["p_std_pa"], data_class=DataClass.DERIVED)
    dt_k = number(outlet.observed_temp_rise_k.value)
    q_w = m_dot_qty.value * props.cp_j_kg_k * dt_k
    u_q_w = (
        abs(m_dot_qty.uncertainty) * props.cp_j_kg_k * abs(dt_k)
        if m_dot_qty.uncertainty is not None
        else None
    )
    return BlowerEnthalpyResult(
        quarter=quarter,
        mass_flow_kg_s=m_dot_qty,
        cp_j_kg_k=props.cp_j_kg_k,
        observed_temp_rise_k=outlet.observed_temp_rise_k,
        sensible_enthalpy_rate_w=TrackedQuantity(
            value=q_w,
            unit="W",
            status=MeasurementStatus.AVAILABLE,
            data_class=DataClass.DERIVED,
            uncertainty=u_q_w,
            formula_id="m_dot_scfm * cp_ideal(T_mean) * observed_dT_K",
            conversion_basis=(
                f"Ideal-gas sensible enthalpy rate ({cp_basis['method']}; {steady_basis['criterion']}); "
                "distinct from actual volumetric flow and motor/isentropic shaft power."
            ),
            quality_flags=tuple(dict.fromkeys(inlet.quality_flags + outlet.quality_flags)),
            citation=outlet.citation,
        ),
        limitations=matrix.get("blower_sensible_enthalpy_rate").limitations,
    )


def internal_convection_h(
    reynolds: float,
    prandtl: float,
    k_gas_w_mk: float,
    hydraulic_diameter_m: float,
    friction_factor: float,
) -> float:
    """Internal forced-convection heat transfer coefficient W/(m2*K)."""
    re = number(reynolds)
    pr = number(prandtl)
    k_g = number(k_gas_w_mk)
    d_h = number(hydraulic_diameter_m)
    f = number(friction_factor)
    if re < 0.0 or f < 0.0 or d_h <= 0.0 or k_g <= 0.0 or pr <= 0.0:
        raise ValueError("invalid internal convection parameters")
    if re <= 2100.0 or f == 0.0:
        nu = 3.66
    else:
        nu_gn = ((f / 8.0) * (re - 1000.0) * pr) / (1.0 + 12.7 * sqrt(f / 8.0) * (pr ** (2.0 / 3.0) - 1.0))
        if re < 2300.0:
            w = (re - 2100.0) / 200.0
            nu = (1.0 - w) * 3.66 + w * max(3.66, nu_gn)
        else:
            nu = max(3.66, nu_gn)
    return nu * k_g / d_h


AIR_PROPERTY_RANGE_K = (200.0, 350.0)


def _dry_air_properties(temp_k: float) -> tuple[float, float, float]:
    """Dry air (nu_m2_s, k_w_mk, prandtl) at 1 atm, validated 200-350 K against
    Incropera et al., Fundamentals of Heat and Mass Transfer, Table A.4. No clamping:
    film temperatures outside the validated range are rejected."""
    tf = float(number(temp_k))
    if not AIR_PROPERTY_RANGE_K[0] <= tf <= AIR_PROPERTY_RANGE_K[1]:
        raise ValueError(f"air film temperature {tf} K outside validated range {AIR_PROPERTY_RANGE_K} K")
    # Sutherland air dynamic viscosity (kg/(m*s)) & ideal-gas rho = P*M/(R*T)
    mu = 1.716e-5 * (tf / 273.15) ** 1.5 * (273.15 + 110.4) / (tf + 110.4)
    rho = (101325.0 * 0.0289647) / (8.31446261815324 * tf)
    nu = mu / rho
    # Sutherland conductivity law for air (White, Viscous Fluid Flow, S_k = 194 K).
    k_air = 0.0241 * (tf / 273.15) ** 1.5 * (273.15 + 194.0) / (tf + 194.0)
    cp_air = 1006.0
    pr = mu * cp_air / k_air
    return nu, k_air, pr


def external_air_convection_h(
    wind_m_s: float,
    od_m: float,
    *,
    film_temp_k: float = KELVIN_OFFSET,
) -> float:
    """Churchill-Bernstein external cross-flow convection coefficient W/(m2*K)."""
    u = number(wind_m_s)
    od = number(od_m)
    tf = number(film_temp_k)
    if u < 0.0 or od <= 0.0 or tf <= 0.0:
        raise ValueError("wind_m_s >= 0, od_m > 0, and film_temp_k > 0 required")
    nu_air, k_air, pr_air = _dry_air_properties(tf)
    re = u * od / nu_air
    if re < 1.0:
        return DEFAULT_EXPOSED_H_FLOOR_W_M2K
    nu = 0.3 + (0.62 * sqrt(re) * (pr_air ** (1.0 / 3.0))) / (
        (1.0 + (0.4 / pr_air) ** (2.0 / 3.0)) ** 0.25
    ) * (1.0 + (re / 282000.0) ** (5.0 / 8.0)) ** 0.8
    return max(DEFAULT_EXPOSED_H_FLOOR_W_M2K, nu * k_air / od)


def buried_soil_resistance_per_m(
    cover_m: float,
    od_m: float,
    k_soil_w_mk: float,
    *,
    snow_depth_m: float = 0.0,
    k_snow_w_mk: float = 0.2,
) -> float:
    """Exact cylindrical buried pipe soil thermal resistance (K*m/W) plus optional snow resistance."""
    cov = number(cover_m)
    od = number(od_m)
    k_s = number(k_soil_w_mk)
    snow = number(snow_depth_m)
    k_sn = number(k_snow_w_mk)
    if cov <= 0.0 or od <= 0.0 or k_s <= 0.0 or snow < 0.0 or k_sn <= 0.0:
        raise ValueError("invalid burial or snow thermal parameters")
    z_c = cov + 0.5 * od
    r_soil = acosh(2.0 * z_c / od) / (2.0 * pi * k_s)
    if snow > 0.0:
        # Series 1D resistance over effective surface trench width (~od + 2*cov).
        r_soil += snow / (k_sn * (od + 2.0 * cov))
    return r_soil


def _pipe_wall_properties(pipe: dict) -> tuple[float, float]:
    """Use surveyed pipe wall_k/rho/cp when fully provided; otherwise Phase 1 HDPE benchmark."""
    di, do = number(pipe["id_m"]), number(pipe["od_m"])
    if not 0.0 < di < do:
        raise ValueError(f"invalid wall diameters on {pipe['id']}")
    wk, wr, wcp = pipe.get("wall_k_w_mk"), pipe.get("wall_rho_kg_m3"), pipe.get("wall_cp_j_kgk")
    if None not in (wk, wr, wcp):
        k = number(wk)
        rho = number(wr)
        cp = number(wcp)
        if k <= 0.0 or rho <= 0.0 or cp <= 0.0:
            raise ValueError(f"pipe wall thermal properties must be positive on {pipe['id']}")
        return log(do / di) / (2.0 * pi * k), pi * (do ** 2 - di ** 2) * rho * cp / 4.0
    bench = wall_benchmark(pipe)
    return float(bench["radial_resistance_K_m_W"]), float(bench["heat_capacity_J_mK"])


def step_surveyed_thermal(
    facility,
    gas_solution: SurveyedGasSolution,
    gas_props: GasProperties,
    prev_state: SurveyedThermalState | None,
    *,
    source_gas_temp_k: dict[str, float],
    ambient_temp_k: float,
    soil_temp_k: float,
    wind_m_s: float,
    dt_s: float,
    snow_depth_m: float = 0.0,
    k_soil_w_mk: float = 1.2,
    default_cover_m: float = 1.0,
    latent_heat_w_by_pipe: dict[str, float] | None = None,
    exposed_h_override_w_m2k: float | None = None,
    radiation: RadiationBoundary | None = None,
    buried_soil_temp_depth_m: float = 1.0,
    pool_thermal_params_by_pipe: dict[str, tuple[float, float, float]] | None = None,
    initial_wall_temp_k: dict[str, float] | None = None,
    hydraulic_diameters_m: dict[str, float] | None = None,
) -> SurveyedThermalState | UnavailableResult:
    """Advance gas and pipe-wall temperatures over dt_s without mutating prev_state."""
    if isinstance(facility, PartialFacility):
        return UnavailableResult(
            subject=f"{facility.facility_id}:spatial_pipe_wall_and_soil_thermal_profile",
            reason="Hansville pipe material, wall thickness, burial cover depth, and soil thermal properties are absent.",
            missing_fields=("wall_k_w_mk", "wall_rho_kg_m3", "wall_cp_j_kgk", "cover_m", "k_soil"),
        )
    if not isinstance(facility, SyntheticRegressionFacility):
        raise ValueError("SyntheticRegressionFacility or PartialFacility required")
    if not isinstance(gas_solution, SurveyedGasSolution) or not gas_solution.converged:
        raise ValueError("converged SurveyedGasSolution required")
    if not isinstance(gas_props, GasProperties):
        raise ValueError("GasProperties required")

    dt = float(number(dt_s))
    t_amb = float(number(ambient_temp_k))
    t_soil = float(number(soil_temp_k))
    w_speed = float(number(wind_m_s))
    snow = float(number(snow_depth_m))
    k_soil = float(number(k_soil_w_mk))
    cov_default = float(number(default_cover_m))
    if dt <= 0.0 or t_amb <= 0.0 or t_soil <= 0.0 or w_speed < 0.0 or snow < 0.0 or k_soil <= 0.0 or cov_default <= 0.0:
        raise ValueError("invalid thermal boundary parameters")
    if exposed_h_override_w_m2k is not None and number(exposed_h_override_w_m2k) <= 0.0:
        raise ValueError("exposed_h_override_w_m2k must be positive")
    g_flux_ref = ground_flux_w_m2(
        t_amb - KELVIN_OFFSET, t_soil - KELVIN_OFFSET, 0.0, buried_soil_temp_depth_m, k_soil
    )
    if g_flux_ref is None:
        raise ValueError("invalid ground boundary parameters")

    raw = facility.raw_facility
    nodes_set = {n["id"] for n in raw["nodes"]}
    pipes_by_id = {p["id"]: p for p in raw["pipes"]}
    geom_report = facility.validation_report["geometry"]

    unknown_src_nodes = set(source_gas_temp_k) - nodes_set
    if unknown_src_nodes:
        raise ValueError(f"unknown nodes in source_gas_temp_k: {sorted(unknown_src_nodes)}")
    q_lat_map = dict(latent_heat_w_by_pipe or {})
    pool_map = dict(pool_thermal_params_by_pipe or {})
    init_wall_map = dict(initial_wall_temp_k or {})
    dh_map = dict(hydraulic_diameters_m or {})
    for label, mapping in (
        ("latent_heat_w_by_pipe", q_lat_map),
        ("pool_thermal_params_by_pipe", pool_map),
        ("initial_wall_temp_k", init_wall_map),
        ("hydraulic_diameters_m", dh_map),
    ):
        unknown = set(mapping) - set(pipes_by_id)
        if unknown:
            raise ValueError(f"unknown pipes in {label}: {sorted(unknown)}")
    for pid_p, p_tuple in pool_map.items():
        if not isinstance(p_tuple, tuple) or len(p_tuple) != 3:
            raise ValueError(f"pool_thermal_params_by_pipe[{pid_p}] must be 3-tuple")
        m_p, h_p, ua_p = p_tuple
        if number(m_p) < 0.0 or number(ua_p) < 0.0:
            raise ValueError(f"negative pool mass or UA on {pid_p}")
        number(h_p)

    prev_wall = prev_state.pipe_wall_temp_k if prev_state is not None else init_wall_map
    node_temp = {n: float(number(t)) for n, t in source_gas_temp_k.items()}
    for n, t in node_temp.items():
        if t <= 0.0:
            raise ValueError(f"non-positive gas source temperature on {n}")

    # Sub-resolution loop flows are numerically unresolved: treat them as stagnant
    # (no advection) rather than as gas leaving a source-free node.
    unresolved = set(getattr(gas_solution, "unresolved_edges", ()))
    active_edges = [
        (pid, pipes_by_id[pid], 0.0 if pid in unresolved else gas_solution.edge_mass_flows_kg_s[pid])
        for pid in pipes_by_id
        if pid in gas_solution.edge_mass_flows_kg_s
    ]

    # Build flow-directed graph for topological ordering (falling back to fixed-point iteration on cycles).
    outgoing_by_node: dict[str, list[tuple[str, dict, float, str, str]]] = {}
    indegree: dict[str, int] = {nid: 0 for nid in nodes_set}
    for pid, p, m_dot in active_edges:
        u, v = p["start"], p["end"]
        up_node, down_node = (u, v) if m_dot >= 0.0 else (v, u)
        outgoing_by_node.setdefault(up_node, []).append((pid, p, m_dot, up_node, down_node))
        indegree[down_node] = indegree.get(down_node, 0) + 1
        if abs(m_dot) > 1e-12 and indegree[up_node] == 0 and up_node not in node_temp:
            # Verify whether up_node has zero incoming active edges after loop finishes below
            pass

    for pid, p, m_dot in active_edges:
        if abs(m_dot) > 1e-12:
            up_node = p["start"] if m_dot >= 0.0 else p["end"]
            if indegree.get(up_node, 0) == 0 and up_node not in node_temp:
                raise ValueError(f"missing source_gas_temp_k for active inflow node {up_node!r}")

    ready = sorted(nid for nid, deg in indegree.items() if deg == 0)
    topo_edges: list[tuple[str, dict, float, str, str]] = []
    indeg_work = dict(indegree)
    idx_q = 0
    while idx_q < len(ready):
        nid = ready[idx_q]
        idx_q += 1
        for edge in outgoing_by_node.get(nid, ()):
            topo_edges.append(edge)
            down = edge[4]
            indeg_work[down] -= 1
            if indeg_work[down] == 0:
                ready.append(down)
    is_dag = len(topo_edges) == len(active_edges)
    ordered_edges = topo_edges if is_dag else [
        (pid, p, m_dot, p["start"] if m_dot >= 0.0 else p["end"], p["end"] if m_dot >= 0.0 else p["start"])
        for pid, p, m_dot in active_edges
    ]

    pipe_wall_out, pipe_gas_in, pipe_gas_out, pipe_loss, wall_energy = {}, {}, {}, {}, {}
    pipe_pool_heat, pipe_gas_heat, pipe_cond_lat, pipe_cap = {}, {}, {}, {}
    surface, radiation_w, convection_w = {}, {}, {}
    max_res_w = 0.0

    def _solve_all_edges_once() -> tuple[float, float]:
        nonlocal max_res_w
        max_res_w = 0.0
        incoming_mass_temp: dict[str, list[tuple[float, float]]] = {}
        for pid, p, m_dot, up_node, down_node in ordered_edges:
            t_in = node_temp.get(up_node, t_amb)
            geom = geom_report[pid]
            length = float(geom["length_m"])
            d_in = float(p["id_m"])
            od = float(p["od_m"])
            d_h_int = float(number(dh_map[pid])) if pid in dh_map else d_in
            r_wall_per_m, c_wall_per_m = _pipe_wall_properties(p)
            c_wall = c_wall_per_m * length

            h_int = internal_convection_h(
                gas_solution.edge_reynolds[pid],
                gas_props.prandtl,
                gas_props.thermal_conductivity_w_mk,
                d_h_int,
                gas_solution.edge_friction_factors[pid],
            )
            r_int_per_m = 1.0 / (pi * d_in * h_int)

            t_w_prev = float(prev_wall.get(pid, t_amb if p["exposure"] == "exposed" else t_soil))
            if p["exposure"] == "exposed":
                h_ext = (
                    float(number(exposed_h_override_w_m2k))
                    if exposed_h_override_w_m2k is not None
                    else external_air_convection_h(w_speed, od + (2*radiation.insulation_m if radiation else 0.), film_temp_k=0.5 * (t_w_prev + t_amb))
                )
                r_ext_per_m = 1.0 / (pi * od * h_ext)
                t_sink = t_amb
            else:
                cov = cov_default if p["cover_m"] is None else float(p["cover_m"])
                r_ext_per_m = buried_soil_resistance_per_m(cov, od, k_soil, snow_depth_m=snow)
                t_sink = t_soil

            m_abs = abs(m_dot)
            if m_abs > 1e-12:
                ntu = length / (m_abs * gas_props.cp_j_kg_k * r_int_per_m)
                g_gas = m_abs * gas_props.cp_j_kg_k * (1.0 - exp(-ntu))
            else:
                ntu = 0.0
                g_gas = 0.0
            g_ext = length / (r_wall_per_m + r_ext_per_m)
            q_lat = float(number(q_lat_map.get(pid, 0.0)))

            a_wall = (c_wall / dt) * t_w_prev + g_gas * t_in + g_ext * t_sink + q_lat
            b_wall = (c_wall / dt) + g_gas + g_ext
            m_pool, h_pool_pre, ua_pool = pool_map.get(pid, (0.0, 0.0, 0.0))
            g_pool_eff, t_pool_eff = _linearize_pool_exchange_for_wall(
                float(m_pool), float(h_pool_pre), float(ua_pool), dt, a_wall, b_wall
            )

            t_w_new = (a_wall + g_pool_eff * t_pool_eff) / (b_wall + g_pool_eff)
            if radiation is not None and p['exposure'] == 'exposed':
                # Solve inner wall and outer skin together. Use the exact factored
                # fourth-power secant at each skin estimate; the radiation is in
                # parallel with convection, outside the wall/insulation resistance.
                ts = t_w_prev
                for _ in range(40):
                    g_ext, t_sink, r_total, area = radiation.conductance(
                        ts, od, r_wall_per_m, length, t_amb, h_ext)
                    a_wall = (c_wall/dt)*t_w_prev + g_gas*t_in + g_ext*t_sink + q_lat
                    b_wall = c_wall/dt + g_gas + g_ext
                    gp, tp = _linearize_pool_exchange_for_wall(
                        float(m_pool), float(h_pool_pre), float(ua_pool), dt, a_wall, b_wall)
                    t_w_new = (a_wall + gp*tp)/(b_wall + gp)
                    updated = t_w_new - r_total*g_ext*(t_w_new-t_sink)
                    if abs(updated-ts) < 1e-11:
                        ts = updated
                        break
                    ts = updated
                else:
                    raise ValueError('exposed skin temperature failed to converge')
                surface[pid] = ts
                radiation_w[pid] = radiation.exchange(ts, area)
                convection_w[pid] = h_ext*area*(ts-t_amb)
            t_out = t_w_new + (t_in - t_w_new) * exp(-ntu) if m_abs > 1e-12 else t_w_new

            q_gas_to_wall = g_gas * (t_in - t_w_new)
            q_wall_to_ext = g_ext * (t_w_new - t_sink)
            if float(m_pool) > 0.0 and float(ua_pool) > 0.0:
                _, _, _, _, q_wall_to_pool = solve_pool_enthalpy_implicit(
                    float(m_pool), float(h_pool_pre), t_w_new, float(ua_pool), dt
                )
            else:
                q_wall_to_pool = 0.0
            if p["exposure"] == "exposed":
                q_flux_surface = exposed_loss_w_m2(t_w_new - KELVIN_OFFSET, t_amb - KELVIN_OFFSET, h_ext)
                if q_flux_surface is None or (t_w_new - t_amb) * q_flux_surface < -1e-12:
                    raise ValueError(f"exposed flux sign inconsistency on {pid}")

            residual = abs((c_wall / dt) * (t_w_new - t_w_prev) - (q_gas_to_wall - q_wall_to_ext + q_lat - q_wall_to_pool))
            max_res_w = max(max_res_w, residual)

            pipe_wall_out[pid] = t_w_new
            pipe_gas_in[pid] = t_in
            pipe_gas_out[pid] = t_out
            pipe_loss[pid] = q_wall_to_ext
            wall_energy[pid] = c_wall * t_w_new
            pipe_pool_heat[pid] = q_wall_to_pool
            pipe_gas_heat[pid] = q_gas_to_wall
            pipe_cond_lat[pid] = q_lat
            pipe_cap[pid] = c_wall

            if m_abs > 1e-12:
                if is_dag:
                    # Mix immediately when all incoming edges to down_node have arrived
                    incoming_mass_temp.setdefault(down_node, []).append((m_abs, t_out))
                    if len(incoming_mass_temp[down_node]) == indegree[down_node] and down_node not in source_gas_temp_k:
                        tot_m = sum(m for m, _ in incoming_mass_temp[down_node])
                        if tot_m > 0.0:
                            node_temp[down_node] = sum(m * t for m, t in incoming_mass_temp[down_node]) / tot_m
                else:
                    incoming_mass_temp.setdefault(down_node, []).append((m_abs, t_out))

        max_node_delta = 0.0
        for node_id, pairs in incoming_mass_temp.items():
            if node_id not in source_gas_temp_k:
                tot_m = sum(m for m, _ in pairs)
                if tot_m > 0.0:
                    new_t = sum(m * t for m, t in pairs) / tot_m
                    max_node_delta = max(max_node_delta, abs(new_t - node_temp.get(node_id, new_t)))
                    node_temp[node_id] = new_t
        return max_node_delta, max_res_w

    if is_dag:
        _solve_all_edges_once()
    else:
        max_node_delta = float("inf")
        for _ in range(30):
            max_node_delta, _ = _solve_all_edges_once()
            if max_node_delta <= 1e-10:
                _solve_all_edges_once()
                break
        if max_node_delta > 1e-10:
            raise ValueError("thermal flow cycle failed to converge nodal gas temperatures")

    exposed_loss_total = 0.0
    buried_loss_total = 0.0
    for pid, p, _ in active_edges:
        if p["exposure"] == "exposed":
            exposed_loss_total += pipe_loss[pid]
        else:
            buried_loss_total += pipe_loss[pid]

    prev_t = prev_state.time_s if prev_state is not None else 0.0
    return SurveyedThermalState(
        time_s=prev_t + dt,
        pipe_wall_temp_k=pipe_wall_out,
        pipe_gas_in_k=pipe_gas_in,
        pipe_gas_out_k=pipe_gas_out,
        node_gas_temp_k=node_temp,
        exposed_heat_loss_w=exposed_loss_total,
        buried_heat_loss_w=buried_loss_total,
        pipe_heat_loss_w=pipe_loss,
        wall_stored_energy_j=wall_energy,
        max_energy_residual_w=max_res_w,
        data_class=DataClass.SIMULATED,
        pipe_pool_heat_w=pipe_pool_heat,
        pipe_condensation_latent_w=pipe_cond_lat,
        pipe_gas_to_wall_heat_w=pipe_gas_heat,
        pipe_heat_capacity_j_k=pipe_cap,
        outer_surface_k=surface, radiation_loss_w=radiation_w, convection_loss_w=convection_w,
        radiation_basis='explicit gray outer-surface boundary' if radiation else 'not supplied; convection-only benchmark', 
    )
