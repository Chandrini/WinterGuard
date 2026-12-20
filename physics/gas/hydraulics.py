"""Component-level gas hydraulics, Hansville pressure diagnostics, and surveyed network solver."""
from dataclasses import dataclass
from math import log10, pi, sqrt

from physics.data import (
    DataClass,
    MeasurementStatus,
    SourceCitation,
    TrackedQuantity,
    UnavailableResult,
)
from physics.data.units import INH2O_4C_TO_PA
from physics.data.weather import WeatherSeries
from physics.network.facility import reachable
from physics.network.geometry import number
from physics.network.partial import (
    CapabilityMatrix,
    DEFAULT_WEATHER_MATCH_TOLERANCE_SECONDS,
    MAX_WEATHER_MATCH_TOLERANCE_SECONDS,
    PartialFacility,
    SyntheticRegressionFacility,
    VerificationClaim,
    VerifiedEvidenceRecord,
    _water_density_kell_kg_m3,
    localize_naive_timestamp,
    verify_matrix_evidence_binding,
)

from .properties import GasProperties

GRAVITY_M_S2 = 9.80665
MIN_NODE_PRESSURE_PA = 1000.0


def haaland_friction_factor(reynolds: float, relative_roughness: float) -> float:
    """Darcy friction factor via Hagen-Poiseuille (laminar) and Haaland (turbulent)."""
    re = number(reynolds)
    eps_d = number(relative_roughness)
    if re < 0.0 or eps_d < 0.0:
        raise ValueError("reynolds and relative_roughness must be non-negative")
    if re == 0.0:
        return 0.0
    if re <= 2100.0:
        return 64.0 / re
    f_turb = (-1.8 * log10((eps_d / 3.7) ** 1.11 + 6.9 / re)) ** -2
    if re < 4000.0:
        w = (re - 2100.0) / 1900.0
        f_lam = 64.0 / 2100.0
        return (1.0 - w) * f_lam + w * f_turb
    return f_turb


@dataclass(frozen=True)
class WellheadPressureDiagnostic:
    """Observed P_static - P_system diagnostic; never claimed as a validated throttling drop."""

    asset_id: str
    quarter: str
    measurement_datetime: str | None
    static_minus_system_inh2o: TrackedQuantity
    static_minus_system_pa: TrackedQuantity
    diagnostic_label: str
    instrument_calibrated: bool
    quality_flags: tuple[str, ...]
    citation: SourceCitation


@dataclass(frozen=True)
class MeteredRoundSummary:
    """Single-date Hansville SCFM summary (never merges split-date rounds)."""

    observation_date: str
    quarter: str
    metered_assets: tuple[str, ...]
    unmetered_assets: tuple[str, ...]
    metered_scfm_sum: TrackedQuantity | UnavailableResult
    blower_inlet_scfm: TrackedQuantity | None
    residual_allocation_forbidden: bool
    notes: str
    synchronization_status: str = "VERIFIED_WITHIN_SKEW"


@dataclass(frozen=True)
class ComponentHydraulicSensitivity:
    """Hypothetical single-segment Darcy-Weisbach sensitivity calculation (no topology claim)."""

    scope: str
    diameter_m: float
    effective_area_m2: float
    hydraulic_diameter_m: float
    length_m: float
    mass_flow_kg_s: float
    velocity_m_s: float
    reynolds: float
    friction_factor: float
    pressure_drop_pa: float
    data_class: DataClass
    limitations: str


@dataclass(frozen=True)
class SurveyedGasSolution:
    """Steady-state nodal absolute pressure (Pa) and edge mass flow (kg/s) for surveyed nets."""

    converged: bool
    iterations: int
    max_mass_residual_kg_s: float
    node_pressures_pa: dict[str, float]
    edge_mass_flows_kg_s: dict[str, float]
    edge_velocities_m_s: dict[str, float]
    edge_reynolds: dict[str, float]
    edge_friction_factors: dict[str, float]
    disconnected_nodes: tuple[str, ...]
    data_class: DataClass
    status: str
    # Edge flows are wet-gas mass flows at the pipe inlet (flow-direction sense).
    # flow_resolution_kg_s is the convergence bound of any iteratively solved
    # edge; flows at or below it are numerically unresolved, not gas sources.
    flow_resolution_kg_s: float = 0.0
    determinate_edges: tuple[str, ...] = ()
    unresolved_edges: tuple[str, ...] = ()


def resolved_edge_flows(solution: "SurveyedGasSolution") -> dict[str, float]:
    """Edge flows with numerically unresolved (sub-resolution) loop flows reported as stagnant."""
    unresolved = set(solution.unresolved_edges)
    return {
        pid: (0.0 if pid in unresolved else float(m))
        for pid, m in solution.edge_mass_flows_kg_s.items()
    }


def _determinate_bridge_flows(
    active_pipes: list[dict],
    connected: set[str],
    fixed_nodes: set[str],
    sources: dict[str, float],
) -> tuple[dict[str, float], list[tuple[str, set[str], str]]]:
    """Exact mass-balance flows on bridges that isolate a region with no pressure boundary.

    Removing a bridge splits the connected network in two. If one side holds no
    fixed-pressure node, steady mass balance fixes the bridge flow to that side's
    net source (zero for a source-free dead end), independent of pressure.
    Returns {edge: flow start->end} and (edge, anchor_free_side, attachment_node).
    """
    adjacency: dict[str, list[tuple[str, str]]] = {n: [] for n in connected}
    for e in active_pipes:
        adjacency[e["u"]].append((e["v"], e["id"]))
        adjacency[e["v"]].append((e["u"], e["id"]))
    flows: dict[str, float] = {}
    sides: list[tuple[str, set[str], str]] = []
    for e in active_pipes:
        seen = {e["u"]}
        stack = [e["u"]]
        while stack:
            node = stack.pop()
            for other, pid in adjacency[node]:
                if pid != e["id"] and other not in seen:
                    seen.add(other)
                    stack.append(other)
        if e["v"] in seen:
            continue  # part of a cycle, not a bridge
        side_u, side_v = seen, connected - seen
        if not side_v & fixed_nodes:
            flows[e["id"]] = -sum(sources.get(n, 0.0) for n in side_v)
            sides.append((e["id"], side_v, e["u"]))
        elif not side_u & fixed_nodes:
            flows[e["id"]] = sum(sources.get(n, 0.0) for n in side_u)
            sides.append((e["id"], side_u, e["v"]))
    return flows, sides


def _resolve_calibrated_inh2o_factor(cal_rec: VerifiedEvidenceRecord) -> float:
    basis = cal_rec.verified_basis
    if "pa_per_inh2o" in basis:
        return number(basis["pa_per_inh2o"])
    return _water_density_kell_kg_m3(number(basis["water_density_ref_c"])) * GRAVITY_M_S2 * 0.0254


def compute_wellhead_pressure_diagnostics(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
    *,
    calibrated_pa_per_inh2o: float | None = None,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | None = None,
) -> tuple[tuple[WellheadPressureDiagnostic | UnavailableResult, ...], bool]:
    """Compute timestamped observed P_static - P_system diagnostics from Hansville REAL records."""
    if not isinstance(partial, PartialFacility):
        raise ValueError("PartialFacility required")
    bound, err = verify_matrix_evidence_binding(
        matrix,
        partial,
        "instrument_calibrated_pressure_and_wellhead_diagnostic",
        (VerificationClaim.INH2O_REFERENCE_CALIBRATION,),
        verified_evidence,
    )
    is_calibrated = err is None
    if is_calibrated:
        pa_factor = _resolve_calibrated_inh2o_factor(bound[VerificationClaim.INH2O_REFERENCE_CALIBRATION])
        if calibrated_pa_per_inh2o is not None and abs(number(calibrated_pa_per_inh2o) - pa_factor) > 1e-4:
            raise ValueError(
                f"calibrated_pa_per_inh2o ({calibrated_pa_per_inh2o}) conflicts with verified "
                f"INH2O_REFERENCE_CALIBRATION factor ({pa_factor:.5f})"
            )
    else:
        if calibrated_pa_per_inh2o is not None:
            raise ValueError(
                "calibrated_pa_per_inh2o cannot be supplied unless instrument_calibrated_pressure_and_wellhead_diagnostic is AVAILABLE"
            )
        pa_factor = INH2O_4C_TO_PA
    basis_note = (
        f"Verified instrument factor {pa_factor:.5f} Pa/inH2O; observed diagnostic only (not validated throttling drop)."
        if is_calibrated
        else "Unverified conventional 4 C factor (249.08891 Pa/inH2O); DERIVED diagnostic only, not instrument-calibrated."
    )

    results = []
    for row in partial.dataset.wells:
        if "ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE" in row.quality_flags:
            results.append(
                UnavailableResult(
                    subject=f"{row.quarter}:{row.asset_id}:wellhead_pressure_diagnostic",
                    reason="Excluded due to source quality flag ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE.",
                    missing_fields=("system_pressure_inH2O",),
                )
            )
            continue
        missing_cols = []
        if row.static_pressure_pa.status != MeasurementStatus.AVAILABLE:
            missing_cols.append("static_pressure_inH2O")
        if row.system_pressure_pa.status != MeasurementStatus.AVAILABLE:
            missing_cols.append("system_pressure_inH2O")
        if missing_cols:
            results.append(
                UnavailableResult(
                    subject=f"{row.quarter}:{row.asset_id}:wellhead_pressure_diagnostic",
                    reason="Static and/or system pressure is unavailable; diagnostic cannot be computed.",
                    missing_fields=tuple(missing_cols),
                )
            )
            continue
        static_raw = number(float(row.static_pressure_pa.raw_value))
        sys_raw = number(float(row.system_pressure_pa.raw_value))
        diff_inh2o = static_raw - sys_raw
        diff_pa = diff_inh2o * pa_factor
        results.append(
            WellheadPressureDiagnostic(
                asset_id=row.asset_id,
                quarter=row.quarter,
                measurement_datetime=row.measurement_datetime,
                static_minus_system_inh2o=TrackedQuantity(
                    value=diff_inh2o,
                    unit="inH2O",
                    status=MeasurementStatus.AVAILABLE,
                    data_class=DataClass.DERIVED,
                    raw_value=f"{static_raw} - ({sys_raw})",
                    raw_unit="inH2O",
                    formula_id="static_pressure_inH2O - system_pressure_inH2O",
                    conversion_basis="Observed wellhead pressure diagnostic only; not a validated throttling drop.",
                    quality_flags=row.quality_flags,
                    citation=row.citation,
                ),
                static_minus_system_pa=TrackedQuantity(
                    value=diff_pa,
                    unit="Pa",
                    status=MeasurementStatus.AVAILABLE,
                    data_class=DataClass.DERIVED,
                    raw_value=diff_inh2o,
                    raw_unit="inH2O",
                    formula_id=f"(static_inH2O - system_inH2O) * {pa_factor:.5f}",
                    conversion_basis=basis_note,
                    quality_flags=row.quality_flags,
                    citation=row.citation,
                ),
                diagnostic_label="OBSERVED_PRESSURE_DIAGNOSTIC",
                instrument_calibrated=is_calibrated,
                quality_flags=row.quality_flags,
                citation=row.citation,
            )
        )
    return tuple(results), is_calibrated


def compute_hansville_absolute_pressure(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
    weather: WeatherSeries,
    *,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | None = None,
    tolerance_seconds: int = DEFAULT_WEATHER_MATCH_TOLERANCE_SECONDS,
) -> tuple[TrackedQuantity | UnavailableResult, ...] | UnavailableResult:
    """Compute gated absolute pressures (Pa) for Hansville rows from REAL barometric weather."""
    bound, err = verify_matrix_evidence_binding(
        matrix,
        partial,
        "calibrated_absolute_pressure",
        (VerificationClaim.INH2O_REFERENCE_CALIBRATION, VerificationClaim.TIMESTAMP_TIMEZONE),
        verified_evidence,
    )
    if err is not None:
        return err
    tol = number(tolerance_seconds)
    if not 0.0 <= tol <= MAX_WEATHER_MATCH_TOLERANCE_SECONDS or not isinstance(weather, WeatherSeries) or weather.data_class != DataClass.REAL:
        raise ValueError("valid REAL WeatherSeries and tolerance_seconds required")
    tz_basis = bound[VerificationClaim.TIMESTAMP_TIMEZONE].verified_basis
    pa_factor = _resolve_calibrated_inh2o_factor(bound[VerificationClaim.INH2O_REFERENCE_CALIBRATION])

    out = []
    for row in partial.dataset.wells:
        if "ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE" in row.quality_flags or row.system_pressure_pa.status != MeasurementStatus.AVAILABLE or row.observed_at is None:
            out.append(UnavailableResult(subject=f"{row.quarter}:{row.asset_id}:absolute_pressure", reason="Unavailable or anomalous gauge pressure or timestamp."))
            continue
        t_utc = localize_naive_timestamp(row.observed_at, tz_basis, asset_id=row.asset_id, raw_key=row.measurement_datetime)
        nearest = min(weather.observations, key=lambda obs: abs((obs.observed_at - t_utc).total_seconds()))
        if abs((nearest.observed_at - t_utc).total_seconds()) > tol or nearest.barometric_pa.status != MeasurementStatus.AVAILABLE:
            out.append(UnavailableResult(subject=f"{row.quarter}:{row.asset_id}:absolute_pressure", reason="No matched REAL barometric_pa observation within tolerance."))
            continue
        gauge_inh2o = number(float(row.system_pressure_pa.raw_value))
        p_abs = float(nearest.barometric_pa.value) + gauge_inh2o * pa_factor
        out.append(
            TrackedQuantity(
                value=p_abs,
                unit="Pa",
                status=MeasurementStatus.AVAILABLE,
                data_class=DataClass.DERIVED,
                raw_value=gauge_inh2o,
                raw_unit="inH2O",
                formula_id=f"P_baro_Pa + system_pressure_inH2O * {pa_factor:.5f}",
                conversion_basis=f"Calibrated gauge factor {pa_factor:.5f} Pa/inH2O + matched REAL barometric pressure ({nearest.utc}).",
                quality_flags=row.quality_flags,
                citation=row.citation,
            )
        )
    return tuple(out)


def summarize_metered_scfm_by_date(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
    *,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | None = None,
) -> tuple[MeteredRoundSummary, ...] | UnavailableResult:
    """Summarize metered SCFM strictly per individual date without residual allocation."""
    bound, err = verify_matrix_evidence_binding(
        matrix,
        partial,
        "metered_vs_blower_scfm_comparison",
        (
            VerificationClaim.SCFM_STANDARD_CONDITIONS,
            VerificationClaim.TIMESTAMP_TIMEZONE,
            VerificationClaim.ROUND_SYNCHRONIZATION,
        ),
        verified_evidence,
    )
    # A documented round protocol permits a calendar-date inventory, not a
    # simultaneous comparison. Never downgrade mismatched caller evidence.
    if err is not None:
        if not isinstance(matrix.require("metered_vs_blower_scfm_comparison"), UnavailableResult):
            return err
        _, diagnostic_error = verify_matrix_evidence_binding(
            matrix, partial, "documented_si_normalization_and_provenance",
            (VerificationClaim.SCFM_STANDARD_CONDITIONS, VerificationClaim.ROUND_SYNCHRONIZATION),
            verified_evidence,
        )
        if diagnostic_error is not None:
            return err
    else:
        tz_basis = bound[VerificationClaim.TIMESTAMP_TIMEZONE].verified_basis
        max_skew_s = number(bound[VerificationClaim.ROUND_SYNCHRONIZATION].verified_basis["max_skew_seconds"])

    blower_inlets: dict[tuple[str, str], tuple] = {}
    for b in partial.dataset.blowers:
        if err is not None or b.port != "Blower Inlet" or b.observed_at is None:
            continue
        b_utc = localize_naive_timestamp(b.observed_at, tz_basis, asset_id=b.port, raw_key=b.measurement_datetime)
        key = (b.observed_at.date().isoformat(), b.quarter)
        if key in blower_inlets:
            raise ValueError(f"duplicate Blower Inlet record for {key}")
        blower_inlets[key] = (b.flow_rate_scfm, b_utc)

    by_date: dict[tuple[str, str], list] = {}
    missing_ts_assets: list[str] = []
    for row in partial.dataset.wells:
        if row.observed_at is None:
            missing_ts_assets.append(f"{row.quarter}:{row.asset_id}")
            continue
        key = (row.observed_at.date().isoformat(), row.quarter)
        by_date.setdefault(key, []).append(row)

    summaries = []
    for (obs_date, quarter), rows in sorted(by_date.items()):
        metered = [r for r in rows if r.flow_rate_scfm.status == MeasurementStatus.AVAILABLE]
        unmetered = [r.asset_id for r in rows if r.flow_rate_scfm.status != MeasurementStatus.AVAILABLE]
        total_scfm = sum(number(r.flow_rate_scfm.value) for r in metered)
        all_flags = tuple(dict.fromkeys(f for r in metered for f in r.quality_flags))
        first_citation = metered[0].citation if metered else rows[0].citation

        blower_entry = blower_inlets.get((obs_date, quarter))
        matched_blower = None
        sync_status = "UNVERIFIED_TIMING" if err else "NO_SAME_DATE_BLOWER_INLET"
        if blower_entry is not None:
            b_qty, b_utc = blower_entry
            if b_qty.status == MeasurementStatus.AVAILABLE and metered:
                skews = [
                    abs((localize_naive_timestamp(r.observed_at, tz_basis, asset_id=r.asset_id, raw_key=r.measurement_datetime) - b_utc).total_seconds())
                    for r in metered
                ]
                if max(skews) <= max_skew_s:
                    matched_blower = b_qty
                    sync_status = f"VERIFIED_WITHIN_SKEW_{int(round(max(skews)))}S"
                else:
                    sync_status = f"UNSYNCHRONIZED_SKEW_{int(round(max(skews)))}S_EXCEEDS_{int(round(max_skew_s))}S"

        summaries.append(
            MeteredRoundSummary(
                observation_date=obs_date,
                quarter=quarter,
                metered_assets=tuple(r.asset_id for r in metered),
                unmetered_assets=tuple(unmetered),
                metered_scfm_sum=err or (UnavailableResult(
                    subject=f"{obs_date}:metered_scfm", reason="No metered flows on this date."
                ) if not metered else TrackedQuantity(
                    value=total_scfm,
                    unit="SCFM",
                    status=MeasurementStatus.AVAILABLE,
                    data_class=DataClass.DERIVED,
                    formula_id="sum(available flow_rate_scfm on same date)",
                    conversion_basis="Unallocated metered sum only; missing flows are never zero or allocated.",
                    quality_flags=all_flags,
                    citation=first_citation,
                )),
                blower_inlet_scfm=matched_blower,
                residual_allocation_forbidden=True,
                notes=(
                    "Individual date preserved; split-date rounds never merged."
                    + (f" Missing timestamps excluded: {missing_ts_assets}." if missing_ts_assets else "")
                ),
                synchronization_status=sync_status,
            )
        )
    return tuple(summaries)


def simulate_component_hydraulic_sensitivity(
    *,
    diameter_m: float,
    length_m: float,
    mass_flow_kg_s: float,
    gas_props: GasProperties,
    roughness_m: float = 1.5e-6,
    k_minor: float = 0.0,
    dz_m: float = 0.0,
    effective_area_m2: float | None = None,
    hydraulic_diameter_m: float | None = None,
) -> ComponentHydraulicSensitivity:
    """Hypothetical single-segment pressure-drop calculation for sensitivity testing only."""
    if not isinstance(gas_props, GasProperties):
        raise ValueError("GasProperties required")
    d = float(number(diameter_m))
    length = float(number(length_m))
    m_dot = float(number(mass_flow_kg_s))
    eps = float(number(roughness_m))
    k_loc = float(number(k_minor))
    dz = float(number(dz_m))
    if d <= 0.0 or length <= 0.0 or eps < 0.0 or k_loc < 0.0:
        raise ValueError("invalid component dimensions or loss coefficients")

    bore_area = pi * d * d / 4.0
    a_eff = bore_area if effective_area_m2 is None else float(number(effective_area_m2))
    d_h = d if hydraulic_diameter_m is None else float(number(hydraulic_diameter_m))
    if a_eff <= 0.0 or a_eff > bore_area + 1e-12 or d_h <= 0.0:
        raise ValueError("effective_area_m2 and hydraulic_diameter_m must be valid positive values")

    vel = m_dot / (gas_props.density_kg_m3 * a_eff)
    re = gas_props.density_kg_m3 * abs(vel) * d_h / gas_props.viscosity_pa_s
    f = haaland_friction_factor(re, eps / d_h)
    if re <= 2100.0:
        dp_fric = (32.0 * gas_props.viscosity_pa_s * length * m_dot) / (
            gas_props.density_kg_m3 * d_h * d_h * a_eff
        )
    else:
        dp_fric = f * (length / d_h) * (m_dot * abs(m_dot)) / (2.0 * gas_props.density_kg_m3 * a_eff * a_eff)
    dp_minor = k_loc * (m_dot * abs(m_dot)) / (2.0 * gas_props.density_kg_m3 * a_eff * a_eff)
    dp_total = dp_fric + dp_minor + gas_props.density_kg_m3 * GRAVITY_M_S2 * dz
    return ComponentHydraulicSensitivity(
        scope="COMPONENT_SENSITIVITY_ONLY",
        diameter_m=d,
        effective_area_m2=a_eff,
        hydraulic_diameter_m=d_h,
        length_m=length,
        mass_flow_kg_s=m_dot,
        velocity_m_s=vel,
        reynolds=re,
        friction_factor=f,
        pressure_drop_pa=dp_total,
        data_class=DataClass.SIMULATED,
        limitations=(
            "Single hypothetical pipe segment calculation only; does not establish Hansville "
            "pipe connectivity, lengths, or network vacuum distribution."
        ),
    )


def _solve_linear(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve dense linear system A*x = b via Gaussian elimination with partial pivoting."""
    n = len(rhs)
    a = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-18:
            raise ZeroDivisionError("singular hydraulic Jacobian")
        a[col], a[pivot] = a[pivot], a[col]
        div = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= div
        for r in range(n):
            if r != col and a[r][col] != 0.0:
                factor = a[r][col]
                for j in range(col, n + 1):
                    a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def _segment_fric_dp(
    m_mag: float,
    *,
    seg_len_m: float,
    d_h: float,
    a_eff: float,
    roughness_m: float,
    rho: float,
    mu: float,
) -> tuple[float, float, float]:
    """Frictional loss over seg_len_m using exact Poiseuille (Re <= 2100) or Haaland/blend."""
    if m_mag <= 0.0 or seg_len_m <= 0.0:
        return 0.0, 0.0, 0.0
    re = m_mag * d_h / (mu * a_eff)
    f = haaland_friction_factor(re, roughness_m / d_h)
    if re <= 2100.0:
        dp = (32.0 * mu * seg_len_m * m_mag) / (rho * d_h * d_h * a_eff)
    else:
        dp = f * (seg_len_m / d_h) * (m_mag * m_mag) / (2.0 * rho * a_eff * a_eff)
    return dp, re, f


def _edge_dp_mag(
    m_mag: float,
    *,
    length_m: float,
    d_h: float,
    a_eff: float,
    d_bore: float,
    a_bore: float,
    restricted_length_m: float,
    roughness_m: float,
    k_minor: float,
    rho: float,
    mu: float,
) -> tuple[float, float, float]:
    """Return (dp_friction_plus_minor, reynolds, friction_factor) over clear + restricted spans."""
    if m_mag <= 0.0:
        return 0.0, 0.0, 0.0
    clear_len = max(0.0, length_m - restricted_length_m)
    dp_clear, re_clear, f_clear = _segment_fric_dp(
        m_mag, seg_len_m=clear_len, d_h=d_bore, a_eff=a_bore, roughness_m=roughness_m, rho=rho, mu=mu
    )
    dp_rest, re_rest, f_rest = _segment_fric_dp(
        m_mag, seg_len_m=restricted_length_m, d_h=d_h, a_eff=a_eff, roughness_m=roughness_m, rho=rho, mu=mu
    )
    dp_minor = k_minor * (m_mag * m_mag) / (2.0 * rho * a_eff * a_eff)
    if restricted_length_m > 0.0:
        return dp_clear + dp_rest + dp_minor, re_rest, f_rest
    return dp_clear + dp_minor, re_clear, f_clear


def _edge_flow_and_deriv(
    dp_drive: float,
    *,
    length_m: float,
    d_h: float,
    a_eff: float,
    d_bore: float,
    a_bore: float,
    restricted_length_m: float,
    roughness_m: float,
    k_minor: float,
    rho: float,
    mu: float,
) -> tuple[float, float, float, float]:
    """Solve edge mass flow m_dot(dp_drive) and derivative d(m_dot)/d(dp_drive)."""
    clear_len = max(0.0, length_m - restricted_length_m)
    r_lam_tot = (32.0 * mu * clear_len) / (rho * d_bore * d_bore * a_bore) + (
        (32.0 * mu * restricted_length_m) / (rho * d_h * d_h * a_eff) if restricted_length_m > 0.0 else 0.0
    )
    c_lam = 1.0 / max(1e-18, r_lam_tot)
    if abs(dp_drive) <= 1e-15:
        return 0.0, c_lam, 0.0, 0.0

    sign = 1.0 if dp_drive >= 0.0 else -1.0
    mag_dp = abs(dp_drive)

    kwargs = dict(
        length_m=length_m,
        d_h=d_h,
        a_eff=a_eff,
        d_bore=d_bore,
        a_bore=a_bore,
        restricted_length_m=restricted_length_m,
        roughness_m=roughness_m,
        k_minor=k_minor,
        rho=rho,
        mu=mu,
    )
    hi = max(1e-6, mag_dp * c_lam)
    while _edge_dp_mag(hi, **kwargs)[0] < mag_dp:
        hi *= 2.0
        if hi > 1e9:
            raise OverflowError("edge mass-flow bracket exceeded physical bounds")
    lo = 0.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _edge_dp_mag(mid, **kwargs)[0] < mag_dp:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-15 * max(1.0, mid):
            break
    m_mag = 0.5 * (lo + hi)
    dp_val, re, f = _edge_dp_mag(m_mag, **kwargs)
    eps_m = max(1e-10, 1e-6 * m_mag)
    dp_plus, _, _ = _edge_dp_mag(m_mag + eps_m, **kwargs)
    d_dp_dm = max(1e-12, (dp_plus - dp_val) / eps_m)
    return sign * m_mag, 1.0 / d_dp_dm, re, f


def solve_surveyed_gas_network(
    facility,
    gas_props: GasProperties,
    *,
    fixed_pressures_pa: dict[str, float],
    nodal_mass_sources_kg_s: dict[str, float] | None = None,
    closed_pipes: tuple[str, ...] | set[str] = (),
    roughness_m: float = 1.5e-6,
    pipe_k_minor: dict[str, float] | None = None,
    effective_areas_m2: dict[str, float] | None = None,
    hydraulic_diameters_m: dict[str, float] | None = None,
    restricted_lengths_m_by_pipe: dict[str, float] | None = None,
    pipe_densities_kg_m3: dict[str, float] | None = None,
    pipe_viscosities_pa_s: dict[str, float] | None = None,
    max_iter: int = 50,
    residual_tol_kg_s: float = 1e-11,
) -> SurveyedGasSolution | UnavailableResult:
    """Solve steady-state network pressures and flows on SyntheticRegressionFacility only."""
    if isinstance(facility, PartialFacility):
        return facility.require_surveyed_topology()
    if not isinstance(facility, SyntheticRegressionFacility):
        raise ValueError("SyntheticRegressionFacility or PartialFacility required")
    if not isinstance(gas_props, GasProperties):
        raise ValueError("GasProperties required")

    eps_r = float(number(roughness_m))
    tol_kg_s = float(number(residual_tol_kg_s))
    if eps_r < 0.0 or tol_kg_s <= 0.0 or type(max_iter) is not int or max_iter < 1:
        raise ValueError("roughness_m >= 0, residual_tol_kg_s > 0, and integer max_iter >= 1 required")

    raw = facility.raw_facility
    nodes = [n["id"] for n in raw["nodes"]]
    node_set = set(nodes)
    pipe_ids = {p["id"] for p in raw["pipes"]}

    if not fixed_pressures_pa or not set(fixed_pressures_pa) <= node_set:
        raise ValueError("fixed_pressures_pa must reference valid facility nodes")
    validated_fixed = {}
    for nid, p_val in fixed_pressures_pa.items():
        pf = float(number(p_val))
        if pf <= MIN_NODE_PRESSURE_PA:
            raise ValueError(f"fixed pressure on {nid} must exceed {MIN_NODE_PRESSURE_PA} Pa")
        validated_fixed[nid] = pf

    closed_set = set(closed_pipes)
    if not closed_set <= pipe_ids:
        raise ValueError(f"unknown pipe IDs in closed_pipes: {sorted(closed_set - pipe_ids)}")

    sources = dict(nodal_mass_sources_kg_s or {})
    if not set(sources) <= node_set:
        raise ValueError(f"unknown node IDs in nodal_mass_sources_kg_s: {sorted(set(sources) - node_set)}")
    sources = {k: float(number(v)) for k, v in sources.items()}

    k_map = dict(pipe_k_minor or {})
    area_map = dict(effective_areas_m2 or {})
    dh_map = dict(hydraulic_diameters_m or {})
    rlen_map = dict(restricted_lengths_m_by_pipe or {})
    rho_map = dict(pipe_densities_kg_m3 or {})
    mu_map = dict(pipe_viscosities_pa_s or {})
    for label, mp in (
        ("pipe_k_minor", k_map),
        ("effective_areas_m2", area_map),
        ("hydraulic_diameters_m", dh_map),
        ("restricted_lengths_m_by_pipe", rlen_map),
        ("pipe_densities_kg_m3", rho_map),
        ("pipe_viscosities_pa_s", mu_map),
    ):
        if not set(mp) <= pipe_ids:
            raise ValueError(f"unknown pipe IDs in {label}: {sorted(set(mp) - pipe_ids)}")

    connected = set()
    for anchor in validated_fixed:
        connected |= reachable(raw, anchor, closed=closed_set)
    disconnected = tuple(sorted(node_set - connected))
    disconnected_source_imbalance = max(
        (abs(sources.get(n, 0.0)) for n in disconnected),
        default=0.0,
    )

    active_pipes = []
    geom_report = facility.validation_report["geometry"]
    for p in raw["pipes"]:
        pid = p["id"]
        if pid in closed_set or p["start"] not in connected or p["end"] not in connected:
            continue
        geom = geom_report[pid]
        length_m = float(geom["length_m"])
        d_bore = float(p["id_m"])
        a_bore = float(geom["area_m2"])
        a_eff = float(number(area_map[pid])) if pid in area_map else a_bore
        d_h = float(number(dh_map[pid])) if pid in dh_map else d_bore
        r_len = float(number(rlen_map[pid])) if pid in rlen_map else length_m
        k_val = float(number(k_map[pid])) if pid in k_map else 0.0
        rho_val = float(number(rho_map[pid])) if pid in rho_map else gas_props.density_kg_m3
        mu_val = float(number(mu_map[pid])) if pid in mu_map else gas_props.viscosity_pa_s
        if (
            a_eff <= 0.0
            or a_eff > a_bore + 1e-12
            or d_h <= 0.0
            or not (0.0 <= r_len <= length_m)
            or k_val < 0.0
            or rho_val <= 0.0
            or mu_val <= 0.0
        ):
            raise ValueError(f"invalid hydraulic parameters on pipe {pid}")
        dz = float(p["profile_m"][-1][1] - p["profile_m"][0][1])
        active_pipes.append({
            "id": pid,
            "u": p["start"],
            "v": p["end"],
            "length_m": length_m,
            "d_bore": d_bore,
            "a_bore": a_bore,
            "restricted_length_m": r_len,
            "a_eff": a_eff,
            "d_h": d_h,
            "dz_m": dz,
            "k_minor": k_val,
            "rho": rho_val,
            "mu": mu_val,
        })

    free_nodes = sorted(n for n in connected if n not in validated_fixed)
    p_ref_init = sum(validated_fixed.values()) / len(validated_fixed)
    pressures = {n: float(validated_fixed.get(n, p_ref_init)) for n in connected}
    free_idx = {n: i for i, n in enumerate(free_nodes)}

    # A connected tree with one pressure anchor is statically determinate:
    # each edge carries the exact net source downstream of it. Solve flow by
    # mass balance and integrate pressure from the anchor; residual noise from
    # nearly equal absolute pressures cannot reverse a no-flow branch.
    if len(validated_fixed) == 1 and len(active_pipes) == len(free_nodes):
        anchor = next(iter(validated_fixed))
        incident = {n: [] for n in connected}
        for edge in active_pipes:
            incident[edge["u"]].append(edge)
            incident[edge["v"]].append(edge)
        parent_edge, order, pending = {}, [anchor], [anchor]
        while pending:
            node = pending.pop()
            for edge in incident[node]:
                other = edge["v"] if edge["u"] == node else edge["u"]
                if other != anchor and other not in parent_edge:
                    parent_edge[other] = (node, edge)
                    order.append(other)
                    pending.append(other)
        subtree = {n: sources.get(n, 0.0) for n in connected}
        for node in reversed(order[1:]):
            subtree[parent_edge[node][0]] += subtree[node]
        tree_pressures = dict(validated_fixed)
        tree_flows, tree_vel, tree_re, tree_f = {}, {}, {}, {}
        for node in order[1:]:
            upstream, edge = parent_edge[node]
            flow = subtree[node] if edge["u"] == node else -subtree[node]
            dp_mag, re, f = _edge_dp_mag(
                abs(flow), length_m=edge["length_m"], d_h=edge["d_h"], a_eff=edge["a_eff"],
                d_bore=edge["d_bore"], a_bore=edge["a_bore"],
                restricted_length_m=edge["restricted_length_m"], roughness_m=eps_r,
                k_minor=edge["k_minor"], rho=edge["rho"], mu=edge["mu"],
            )
            drop_u_to_v = (dp_mag if flow >= 0.0 else -dp_mag) + edge["rho"] * GRAVITY_M_S2 * edge["dz_m"]
            tree_pressures[node] = (
                tree_pressures[upstream] + drop_u_to_v if edge["u"] == node
                else tree_pressures[upstream] - drop_u_to_v
            )
            tree_flows[edge["id"]] = flow
            tree_vel[edge["id"]] = flow / (edge["rho"] * edge["a_eff"])
            tree_re[edge["id"]] = re
            tree_f[edge["id"]] = f
        tree_ok = (
            len(order) == len(connected)
            and min(tree_pressures.values()) > MIN_NODE_PRESSURE_PA
            and disconnected_source_imbalance <= tol_kg_s
        )
        if tree_ok:
            return SurveyedGasSolution(
                converged=True, iterations=0,
                max_mass_residual_kg_s=disconnected_source_imbalance,
                node_pressures_pa=tree_pressures, edge_mass_flows_kg_s=tree_flows,
                edge_velocities_m_s=tree_vel, edge_reynolds=tree_re,
                edge_friction_factors=tree_f, disconnected_nodes=disconnected,
                data_class=DataClass.SIMULATED, status="CONVERGED",
                flow_resolution_kg_s=0.0, determinate_edges=tuple(sorted(tree_flows)),
            )

    def _evaluate(p_state: dict[str, float], *, build_jacobian: bool):
        n_free = len(free_nodes)
        jac = [[0.0] * n_free for _ in range(n_free)] if build_jacobian else None
        res = [sources.get(n, 0.0) for n in free_nodes]
        e_flows, e_vel, e_re, e_f = {}, {}, {}, {}
        for e in active_pipes:
            u, v = e["u"], e["v"]
            dp_drive = (p_state[u] - p_state[v]) - e["rho"] * GRAVITY_M_S2 * e["dz_m"]
            m_dot, dmd_dp, re, f = _edge_flow_and_deriv(
                dp_drive,
                length_m=e["length_m"],
                d_h=e["d_h"],
                a_eff=e["a_eff"],
                d_bore=e["d_bore"],
                a_bore=e["a_bore"],
                restricted_length_m=e["restricted_length_m"],
                roughness_m=eps_r,
                k_minor=e["k_minor"],
                rho=e["rho"],
                mu=e["mu"],
            )
            pid = e["id"]
            e_flows[pid] = m_dot
            e_vel[pid] = m_dot / (e["rho"] * e["a_eff"])
            e_re[pid] = re
            e_f[pid] = f
            if u in free_idx:
                iu = free_idx[u]
                res[iu] -= m_dot
                if jac is not None:
                    jac[iu][iu] -= dmd_dp
                    if v in free_idx:
                        jac[iu][free_idx[v]] += dmd_dp
            if v in free_idx:
                iv = free_idx[v]
                res[iv] += m_dot
                if jac is not None:
                    jac[iv][iv] -= dmd_dp
                    if u in free_idx:
                        jac[iv][free_idx[u]] += dmd_dp
        max_free_res = max((abs(r) for r in res), default=0.0)
        return res, jac, max(max_free_res, disconnected_source_imbalance), e_flows, e_vel, e_re, e_f

    if not free_nodes:
        _, _, max_res, edge_flows, edge_vel, edge_re, edge_f = _evaluate(pressures, build_jacobian=False)
        ok = disconnected_source_imbalance <= tol_kg_s
        return SurveyedGasSolution(
            converged=ok,
            iterations=0,
            max_mass_residual_kg_s=max_res,
            node_pressures_pa=pressures,
            edge_mass_flows_kg_s=edge_flows,
            edge_velocities_m_s=edge_vel,
            edge_reynolds=edge_re,
            edge_friction_factors=edge_f,
            disconnected_nodes=disconnected,
            data_class=DataClass.SIMULATED,
            status="CONVERGED" if ok else "UNAVAILABLE",
        )

    if disconnected_source_imbalance > tol_kg_s:
        _, _, max_res, edge_flows, edge_vel, edge_re, edge_f = _evaluate(pressures, build_jacobian=False)
        return SurveyedGasSolution(
            converged=False,
            iterations=0,
            max_mass_residual_kg_s=max_res,
            node_pressures_pa=pressures,
            edge_mass_flows_kg_s=edge_flows,
            edge_velocities_m_s=edge_vel,
            edge_reynolds=edge_re,
            edge_friction_factors=edge_f,
            disconnected_nodes=disconnected,
            data_class=DataClass.SIMULATED,
            status="UNAVAILABLE",
        )

    converged = False
    iters = 0
    for it in range(1, max_iter + 1):
        iters = it
        res, jac, max_res, edge_flows, edge_vel, edge_re, edge_f = _evaluate(pressures, build_jacobian=True)
        if max_res <= tol_kg_s:
            converged = True
            break
        try:
            delta_p = _solve_linear(jac, [-r for r in res])
        except ZeroDivisionError:
            converged = False
            break

        # Enforce strictly positive pressure floor and strictly decreasing residual during backtracking.
        alpha = 1.0
        for n, i in free_idx.items():
            if pressures[n] <= MIN_NODE_PRESSURE_PA and delta_p[i] <= 0.0:
                alpha = 0.0
                break
            if delta_p[i] < 0.0 and pressures[n] + alpha * delta_p[i] <= MIN_NODE_PRESSURE_PA:
                alpha = min(alpha, 0.5 * (pressures[n] - MIN_NODE_PRESSURE_PA) / (-delta_p[i]))
        if alpha <= 0.0:
            break

        accepted_trial = False
        for _ in range(25):
            trial_p = dict(pressures)
            for n, i in free_idx.items():
                trial_p[n] += alpha * delta_p[i]
            _, _, trial_max, _, _, _, _ = _evaluate(trial_p, build_jacobian=False)
            if trial_max < max_res:
                pressures = trial_p
                accepted_trial = True
                break
            alpha *= 0.5
        if not accepted_trial:
            break

    # Synchronize returned fluxes, velocities, Reynolds, friction, and residuals with final pressures.
    _, _, max_res, edge_flows, edge_vel, edge_re, edge_f = _evaluate(pressures, build_jacobian=False)
    if max_res <= tol_kg_s:
        converged = True

    determinate: dict[str, float] = {}
    if converged:
        # Replace iterate noise on statically determinate bridges with the exact
        # mass-balance flow, then re-integrate pressures through tree-shaped
        # pressure-free regions so pressures and flows stay mutually consistent.
        edges_by_id = {e["id"]: e for e in active_pipes}
        determinate, sides = _determinate_bridge_flows(active_pipes, connected, set(validated_fixed), sources)
        for pid, flow in determinate.items():
            e = edges_by_id[pid]
            _, re, f = _edge_dp_mag(
                abs(flow), length_m=e["length_m"], d_h=e["d_h"], a_eff=e["a_eff"], d_bore=e["d_bore"],
                a_bore=e["a_bore"], restricted_length_m=e["restricted_length_m"], roughness_m=eps_r,
                k_minor=e["k_minor"], rho=e["rho"], mu=e["mu"],
            )
            edge_flows[pid] = flow
            edge_vel[pid] = flow / (e["rho"] * e["a_eff"])
            edge_re[pid] = re
            edge_f[pid] = f
        integrated: set[str] = set()
        for bridge_id, side, attach in sorted(sides, key=lambda item: -len(item[1])):
            if side & integrated:
                continue
            side_edges = [e for e in active_pipes if e["u"] in side and e["v"] in side]
            if len(side_edges) != len(side) - 1:
                continue  # region contains a loop; keep its iterated pressures
            known = {attach: pressures[attach]}
            frontier = [attach]
            usable = side_edges + [edges_by_id[bridge_id]]
            while frontier:
                node = frontier.pop()
                for e in usable:
                    if node not in (e["u"], e["v"]):
                        continue
                    other = e["v"] if e["u"] == node else e["u"]
                    if other in known:
                        continue
                    flow = edge_flows[e["id"]]
                    dp_mag, _, _ = _edge_dp_mag(
                        abs(flow), length_m=e["length_m"], d_h=e["d_h"], a_eff=e["a_eff"], d_bore=e["d_bore"],
                        a_bore=e["a_bore"], restricted_length_m=e["restricted_length_m"], roughness_m=eps_r,
                        k_minor=e["k_minor"], rho=e["rho"], mu=e["mu"],
                    )
                    drop_u_to_v = (dp_mag if flow >= 0.0 else -dp_mag) + e["rho"] * GRAVITY_M_S2 * e["dz_m"]
                    known[other] = known[node] - drop_u_to_v if e["u"] == node else known[node] + drop_u_to_v
                    frontier.append(other)
            for node, value in known.items():
                if node not in validated_fixed:
                    pressures[node] = value
            integrated |= side
        residual_by_node = {n: sources.get(n, 0.0) for n in free_nodes}
        for e in active_pipes:
            flow = edge_flows[e["id"]]
            if e["u"] in residual_by_node:
                residual_by_node[e["u"]] -= flow
            if e["v"] in residual_by_node:
                residual_by_node[e["v"]] += flow
        max_res = max([abs(r) for r in residual_by_node.values()] + [disconnected_source_imbalance])
        converged = max_res <= tol_kg_s and min(pressures.values()) > MIN_NODE_PRESSURE_PA

    iterated_edges = [e["id"] for e in active_pipes if e["id"] not in determinate]
    resolution = tol_kg_s if iterated_edges else 0.0
    return SurveyedGasSolution(
        converged=converged,
        iterations=iters,
        max_mass_residual_kg_s=max_res,
        node_pressures_pa=pressures,
        edge_mass_flows_kg_s=edge_flows,
        edge_velocities_m_s=edge_vel,
        edge_reynolds=edge_re,
        edge_friction_factors=edge_f,
        disconnected_nodes=disconnected,
        data_class=DataClass.SIMULATED,
        status="CONVERGED" if converged else "UNAVAILABLE",
        flow_resolution_kg_s=resolution,
        determinate_edges=tuple(sorted(determinate)),
        unresolved_edges=tuple(sorted(pid for pid in iterated_edges if abs(edge_flows[pid]) <= resolution)),
    )
