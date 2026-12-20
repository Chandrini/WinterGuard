"""Moisture saturation bounds, Hansville tank tracking, and surveyed condensation/drainage."""
from dataclasses import dataclass, field
from math import acos, asin, exp, pi, sqrt

from physics.data import (
    DataClass,
    MeasurementStatus,
    SourceCitation,
    TrackedQuantity,
    UnavailableResult,
)
from physics.gas.hydraulics import SurveyedGasSolution
from physics.gas.properties import SPECIES_MOLAR_MASS_KG_MOL
from physics.network.geometry import geometry, liquid_area_m2, number
from physics.network.rejections import PhysicalStateRejected
from .film import FilmStep, advance_film
from physics.network.partial import (
    CapabilityMatrix,
    PartialFacility,
    SyntheticRegressionFacility,
    VerificationClaim,
    VerifiedEvidenceRecord,
    verify_matrix_evidence_binding,
)
from physics.thermal.model import KELVIN_OFFSET, SurveyedThermalState

WATER_DENSITY_KG_M3 = 1000.0
ICE_DENSITY_REF_KG_M3 = 917.0
WATER_LATENT_VAP_J_KG = 2.45e6
M_H2O = SPECIES_MOLAR_MASS_KG_MOL["H2O"]


# Buck (1996) formulations as published for the Buck Research CR-1A hygrometer:
# over liquid water for 0..50 C (accuracy ~0.05 % vs IAPWS over -80..50 C; supercooled
# liquid is not modelled) and over ice for -80..0 C. Extrapolation is rejected.
BUCK_LIQUID_RANGE_C = (0.0, 50.0)
BUCK_ICE_RANGE_C = (-80.0, 0.0)


def saturation_vapour_pressure_pa(temp_c: float) -> float:
    """Buck saturation vapour pressure (Pa) over liquid water (0..50 C) or ice (-80..0 C)."""
    t = float(number(temp_c))
    if t <= -273.15:
        raise ValueError("temperature must exceed absolute zero")
    if not BUCK_ICE_RANGE_C[0] <= t <= BUCK_LIQUID_RANGE_C[1]:
        raise ValueError(
            f"temperature {t} C outside Buck (1996) validity [{BUCK_ICE_RANGE_C[0]}, {BUCK_LIQUID_RANGE_C[1]}] C"
        )
    if t >= 0.0:
        return 611.21 * exp((18.678 - t / 234.5) * (t / (257.14 + t)))
    return 611.15 * exp((23.036 - t / 333.7) * (t / (279.82 + t)))


def humidity_ratio_kg_per_kg_dry(
    temp_c: float,
    pressure_pa: float,
    rh_fraction: float,
    dry_molar_mass_kg_mol: float,
) -> float:
    """Water vapour mass ratio (kg H2O / kg dry gas) from Buck saturation pressure."""
    p = float(number(pressure_pa))
    rh = float(number(rh_fraction))
    m_dry = float(number(dry_molar_mass_kg_mol))
    if p <= 0.0 or not 0.0 <= rh <= 1.0 or m_dry <= 0.0:
        raise ValueError("invalid pressure, relative humidity, or molar mass")
    if rh == 0.0:
        number(temp_c)
        return 0.0  # exactly dry gas: saturation pressure is not needed (no extrapolation)
    p_v = rh * saturation_vapour_pressure_pa(temp_c)
    if p_v >= p:
        raise ValueError("vapour pressure cannot exceed total gas pressure")
    return (M_H2O / m_dry) * (p_v / (p - p_v))


@dataclass(frozen=True)
class SinglePointSaturationLimit:
    """Pure thermodynamic P_sat(T) at one REAL Hansville temperature (actual RH unmeasured)."""

    asset_id: str
    quarter: str
    measurement_datetime: str | None
    temp_c: TrackedQuantity
    saturation_pressure_pa: TrackedQuantity
    citation: SourceCitation
    limitations: str


@dataclass(frozen=True)
class HansvilleCondensateSummary:
    """Traceable Hansville tank/sump records; exact rates stay gated to UnavailableResult."""

    tank_records: tuple[dict, ...]
    sump_s2_records: tuple[dict, ...]
    accumulation_rate_result: TrackedQuantity | UnavailableResult
    sump_s2_volume_result: UnavailableResult
    actual_condensation_rate_result: UnavailableResult


@dataclass(frozen=True)
class SurveyedCondensateState:
    """Closed water balance and liquid geometry state on SyntheticRegressionFacility."""

    time_s: float
    pipe_condensation_kg_s: dict[str, float]
    pipe_latent_heat_w: dict[str, float]
    pipe_liquid_mass_kg: dict[str, float]
    pipe_pool_depth_m: dict[str, float]
    pipe_liquid_area_m2: dict[str, float]
    effective_flow_area_m2: dict[str, float]
    drain_mass_kg: dict[str, float]
    drain_pump_flags: dict[str, str]
    water_balance_residual_kg: float
    data_class: DataClass
    pipe_initial_liquid_kg: dict[str, float] = field(default_factory=dict)
    pipe_initial_ice_kg: dict[str, float] = field(default_factory=dict)
    pipe_condensed_kg: dict[str, float] = field(default_factory=dict)
    pipe_gravity_drained_kg: dict[str, float] = field(default_factory=dict)
    pipe_other_removed_kg: dict[str, float] = field(default_factory=dict)
    pipe_condensate_arrival_temp_k: dict[str, float] = field(default_factory=dict)
    effective_hydraulic_diameter_m: dict[str, float] = field(default_factory=dict)
    drain_pumped_out_kg: dict[str, float] = field(default_factory=dict)
    pipe_inlet_mass_flow_kg_s: dict[str, float] = field(default_factory=dict)
    pipe_outlet_mass_flow_kg_s: dict[str, float] = field(default_factory=dict)
    pipe_dry_gas_kg_s: dict[str, float] = field(default_factory=dict)
    pipe_vapour_in_kg_s: dict[str, float] = field(default_factory=dict)
    pipe_vapour_out_kg_s: dict[str, float] = field(default_factory=dict)
    pipe_downstream_node: dict[str, str] = field(default_factory=dict)
    pipe_free_drained_kg: dict[str, float] = field(default_factory=dict)
    pipe_free_drain_node: dict[str, str] = field(default_factory=dict)
    pipe_pool_wetted_length_m: dict[str, float] = field(default_factory=dict)
    pipe_pool_geometry_basis: dict[str, str] = field(default_factory=dict)
    moving_films: dict[str, FilmStep] = field(default_factory=dict)


def hansville_single_point_saturation_limits(
    partial: PartialFacility,
) -> tuple[SinglePointSaturationLimit, ...]:
    """Compute theoretical P_sat(T) at individual timestamped Hansville temperatures."""
    if not isinstance(partial, PartialFacility):
        raise ValueError("PartialFacility required")
    limits = []
    for w in partial.dataset.wells:
        if w.wellhead_temp_c.status != MeasurementStatus.AVAILABLE:
            continue
        if "ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE" in w.quality_flags:
            continue
        p_sat = saturation_vapour_pressure_pa(w.wellhead_temp_c.value)
        limits.append(
            SinglePointSaturationLimit(
                asset_id=w.asset_id,
                quarter=w.quarter,
                measurement_datetime=w.measurement_datetime,
                temp_c=w.wellhead_temp_c,
                saturation_pressure_pa=TrackedQuantity(
                    value=p_sat,
                    unit="Pa",
                    status=MeasurementStatus.AVAILABLE,
                    data_class=DataClass.DERIVED,
                    formula_id="Buck saturation curve P_sat(T_C)",
                    conversion_basis="Theoretical 100%-saturation vapour pressure at single-point REAL temperature; actual gas RH is unmeasured.",
                    quality_flags=w.quality_flags,
                    citation=w.citation,
                ),
                citation=w.citation,
                limitations="Single-point saturation pressure only; actual condensation rates remain UNAVAILABLE.",
            )
        )
    for b in partial.dataset.blowers:
        if b.gas_temp_c.status != MeasurementStatus.AVAILABLE:
            continue
        p_sat = saturation_vapour_pressure_pa(b.gas_temp_c.value)
        limits.append(
            SinglePointSaturationLimit(
                asset_id=f"BLOWER-COMP:{b.port}",
                quarter=b.quarter,
                measurement_datetime=b.measurement_datetime,
                temp_c=b.gas_temp_c,
                saturation_pressure_pa=TrackedQuantity(
                    value=p_sat,
                    unit="Pa",
                    status=MeasurementStatus.AVAILABLE,
                    data_class=DataClass.DERIVED,
                    formula_id="Buck saturation curve P_sat(T_C)",
                    conversion_basis="Theoretical 100%-saturation vapour pressure at single-point REAL temperature; actual gas RH is unmeasured.",
                    quality_flags=b.quality_flags,
                    citation=b.citation,
                ),
                citation=b.citation,
                limitations="Single-point saturation pressure only; actual condensation rates remain UNAVAILABLE.",
            )
        )
    return tuple(limits)


def hansville_condensate_inventory_summary(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | None = None,
) -> HansvilleCondensateSummary:
    """Summarize REAL/DERIVED condensate records while preserving exact UNAVAILABLE gates."""
    if not isinstance(partial, PartialFacility):
        raise ValueError("PartialFacility required")
    tank_recs = []
    s2_recs = []
    for c in partial.dataset.condensate:
        entry = {
            "quarter": c.quarter,
            "observation_date": c.observation_date,
            "asset_id": c.asset_id,
            "capacity_m3": c.capacity_m3,
            "observed_volume_m3": c.observed_volume_m3,
            "observed_fill_fraction": c.observed_fill_fraction,
            "operational_status": c.operational_status,
            "maintenance_event": c.maintenance_event,
            "citation": c.citation,
        }
        if c.asset_id == "COND-TANK-1":
            tank_recs.append(entry)
        elif c.asset_id == "S-2":
            s2_recs.append(entry)

    bound, err = verify_matrix_evidence_binding(
        matrix,
        partial,
        "exact_condensate_tank_accumulation_rate",
        (VerificationClaim.CONDENSATE_TRANSFER_RECORD,),
        verified_evidence,
    )
    rate_res: TrackedQuantity | UnavailableResult
    if err is not None:
        rate_res = err
    elif verified_evidence is None:
        rate_res = UnavailableResult(
            subject=f"{partial.facility_id}:exact_condensate_tank_accumulation_rate",
            reason="Verified transfer manifest required at calculation time to compute exact rate.",
            missing_fields=("transfer_manifest_record",),
        )
    else:
        from datetime import date

        tr = bound[VerificationClaim.CONDENSATE_TRANSFER_RECORD]
        basis = tr.verified_basis
        days = (date.fromisoformat(basis["subsequent_observation_date"]) - date.fromisoformat(basis["pump_out_date"])).days
        if basis.get("post_pump_out_volume_gal") is not None:
            v0_gal = number(basis["post_pump_out_volume_gal"])
        else:
            v0_gal = number(basis["pre_pump_out_volume_gal"]) - number(basis["removed_quantity_gal"])
        dv_gal = number(basis["subsequent_volume_gal"]) - v0_gal
        rate_gal_day = dv_gal / days
        rate_m3_s = (rate_gal_day * 0.003785411784) / 86400.0
        rate_res = TrackedQuantity(
            value=rate_m3_s,
            unit="m3/s",
            status=MeasurementStatus.AVAILABLE,
            data_class=DataClass.DERIVED,
            raw_value=rate_gal_day,
            raw_unit="gal/day",
            formula_id="(subsequent_volume_gal - post_pump_out_volume_gal) / delta_days * 0.003785411784 / 86400",
            conversion_basis=(
                f"COND-TANK-1 transfer record {basis['pump_out_date']} to "
                f"{basis['subsequent_observation_date']} ({days} days, dV={dv_gal:.2f} gal)."
            ),
            citation=tr.citation,
        )

    return HansvilleCondensateSummary(
        tank_records=tuple(tank_recs),
        sump_s2_records=tuple(s2_recs),
        accumulation_rate_result=rate_res,
        sump_s2_volume_result=matrix.require("pipe_low_point_depth_and_sump_s2_volume"),
        actual_condensation_rate_result=matrix.require("actual_condensation_rate_and_cooling_yield"),
    )


def _solve_pool_depth_m(diameter_m: float, target_area_m2: float) -> float:
    """Invert circular segment liquid_area_m2(diameter_m, depth_m) via bisection."""
    a_bore = pi * diameter_m * diameter_m / 4.0
    if target_area_m2 <= 0.0:
        return 0.0
    if target_area_m2 >= a_bore:
        return diameter_m
    lo, hi = 0.0, diameter_m
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if liquid_area_m2(diameter_m, mid) < target_area_m2:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def open_channel_segment_geometry(
    diameter_m: float,
    blocked_area_m2: float,
) -> tuple[float, float, float, float]:
    """Compute exact circular-segment open area and wetted-perimeter hydraulic diameter.

    Reuses Phase 1 liquid_area_m2(diameter_m, depth_m). For a horizontal stratified
    pool/ice layer of depth h, the open gas wetted perimeter is the exposed upper
    wall arc plus the flat pool/ice interface chord:
        P_wet = R * theta_open + 2 * sqrt(c * (D - c)),  D_h = 4 * A_open / P_wet.

    Returns (pool_depth_m, blocked_area_m2, effective_open_area_m2, hydraulic_diameter_m).
    """
    d = float(number(diameter_m))
    a_blk_in = float(number(blocked_area_m2))
    if d <= 0.0 or a_blk_in < 0.0:
        raise ValueError("diameter_m must be positive and blocked_area_m2 non-negative")
    r = 0.5 * d
    a_bore = pi * r * r
    if a_blk_in <= 0.0:
        return 0.0, 0.0, a_bore, d
    a_blk = min(a_bore, a_blk_in)
    depth_m = d if a_blk >= a_bore else _solve_pool_depth_m(d, a_blk)
    a_eff = max(1e-6 * a_bore, a_bore - a_blk)
    c_open = _solve_pool_depth_m(d, a_eff)
    if c_open <= r:
        theta_open = 4.0 * asin(sqrt(min(1.0, c_open / d)))
        chord = 2.0 * sqrt(max(0.0, c_open * (d - c_open)))
    else:
        h_blk = max(0.0, d - c_open)
        alpha_pool = 4.0 * asin(sqrt(min(1.0, h_blk / d)))
        theta_open = 2.0 * pi - alpha_pool
        chord = 2.0 * sqrt(max(0.0, h_blk * (d - h_blk)))
    p_wet = r * theta_open + chord
    d_h = (4.0 * a_eff / p_wet) if p_wet > 0.0 else d
    return depth_m, a_blk, a_eff, min(d, d_h)


def pipe_low_point_indices(pipe: dict) -> list[int]:
    """Indices of strict interior minima of a pipe invert profile."""
    pts = pipe["profile_m"]
    return [
        i for i in range(1, len(pts) - 1)
        if float(pts[i][1]) < float(pts[i - 1][1]) and float(pts[i][1]) < float(pts[i + 1][1])
    ]


def _clipped_segment_area_m2(d: float, depth_m: float) -> float:
    if depth_m <= 0.0:
        return 0.0
    if depth_m >= d:
        return pi * d * d / 4.0
    return float(liquid_area_m2(d, depth_m))


def _segment_area_antiderivative(d: float, c: float) -> float:
    """F(c) = integral_0^c A_segment(y) dy for a circle of diameter d (exact, clipped)."""
    r = 0.5 * d
    if c <= 0.0:
        return 0.0
    if c >= d:
        return pi * r ** 3 + pi * r * r * (c - d)
    u = r - c
    s2 = max(0.0, r * r - u * u)
    return -r * r * u * acos(max(-1.0, min(1.0, u / r))) + r * r * sqrt(s2) - s2 ** 1.5 / 3.0


def _reach_liquid(d: float, p1, p2, level_m: float) -> tuple[float, float]:
    """Exact liquid volume and wetted along-axis length on one straight reach below level."""
    dx = float(p2[0]) - float(p1[0])
    dz = float(p2[1]) - float(p1[1])
    length = sqrt(dx * dx + dz * dz)
    cos_t = dx / length
    h1 = level_m - float(p1[1])
    h2 = level_m - float(p2[1])
    if h1 <= 0.0 and h2 <= 0.0:
        return 0.0, 0.0
    if abs(h2 - h1) <= 1e-15:
        return length * _clipped_segment_area_m2(d, h1 * cos_t), length
    g = lambda h: _segment_area_antiderivative(d, h * cos_t) / cos_t
    volume = length * (g(h2) - g(h1)) / (h2 - h1)
    wetted = length if (h1 > 0.0 and h2 > 0.0) else length * max(h1, h2) / abs(h2 - h1)
    return volume, wetted


def retention_pool_geometry(pipe: dict, volume_m3: float, *, override_length_m: float | None = None) -> dict:
    """Geometry of retained liquid+ice in a pipe from its surveyed (or synthetic) profile.

    Liquid fills the single interior sag from its invert upward. Capacity ends at
    whichever comes first: the lower rim (spill level) or complete bore blockage at
    the sag. Depth is measured perpendicular to the steeper-adjacent reach axis
    (conservative). A uniform pool length is used only when explicitly supplied as a
    hypothetical override. Pipes without exactly one interior low point cannot
    retain liquid and are rejected. Raises PhysicalStateRejected for impossible inventory.
    """
    d = float(pipe["id_m"])
    a_bore = pi * d * d / 4.0
    vol = float(number(volume_m3))
    if vol < 0.0:
        raise ValueError(f"negative retained volume on {pipe['id']}")
    if override_length_m is not None:
        length = float(number(override_length_m))
        if length <= 0.0:
            raise ValueError(f"pool length override on {pipe['id']} must be positive")
        capacity = a_bore * length
        basis = "HYPOTHETICAL_POOL_LENGTH_OVERRIDE"
        if vol >= capacity * (1.0 - 1e-12) and vol > 0.0:
            raise PhysicalStateRejected(
                "COMPLETE_FLOW_AREA_BLOCKAGE",
                f"retained water volume on {pipe['id']} fills the hypothetical pool bore",
                asset_id=pipe["id"], volume_m3=vol, capacity_m3=capacity, basis=basis,
            )
        if vol <= 0.0:
            return dict(depth_m=0.0, wetted_length_m=0.0, mean_liquid_area_m2=0.0, effective_area_m2=a_bore,
                        hydraulic_diameter_m=d, min_effective_area_m2=a_bore, capacity_m3=capacity, basis=basis)
        depth, a_blk, a_eff, d_h = open_channel_segment_geometry(d, vol / length)
        return dict(depth_m=depth, wetted_length_m=length, mean_liquid_area_m2=a_blk, effective_area_m2=a_eff,
                    hydraulic_diameter_m=d_h, min_effective_area_m2=a_eff, capacity_m3=capacity, basis=basis)

    pts = [(float(x), float(z)) for x, z in pipe["profile_m"]]
    lows = pipe_low_point_indices(pipe)
    if len(lows) != 1:
        if vol <= 0.0:
            return dict(depth_m=0.0, wetted_length_m=0.0, mean_liquid_area_m2=0.0, effective_area_m2=a_bore,
                        hydraulic_diameter_m=d, min_effective_area_m2=a_bore, capacity_m3=0.0,
                        basis="NO_RETENTION_LOW_POINT")
        raise PhysicalStateRejected(
            "NO_SUPPORTED_LOW_POINT" if not lows else "MULTIPLE_LOW_POINTS_UNSUPPORTED",
            f"pipe {pipe['id']} has {len(lows)} interior low points; retained liquid geometry is unsupported",
            asset_id=pipe["id"], volume_m3=vol, low_point_count=len(lows),
        )
    i_min = lows[0]
    z_min = pts[i_min][1]
    left = max(range(0, i_min + 1), key=lambda i: pts[i][1])
    right = max(range(i_min, len(pts)), key=lambda i: pts[i][1])
    z_spill = min(pts[left][1], pts[right][1])
    cos_adj = []
    for a, b in ((i_min - 1, i_min), (i_min, i_min + 1)):
        dx = pts[b][0] - pts[a][0]
        dz = pts[b][1] - pts[a][1]
        cos_adj.append(dx / sqrt(dx * dx + dz * dz))
    cos_vertex = max(cos_adj)
    z_block = z_min + d / cos_vertex
    z_cap = min(z_spill, z_block)
    reaches = [(pts[i], pts[i + 1]) for i in range(left, right)]

    def volume_at(level: float) -> tuple[float, float]:
        total_v = total_l = 0.0
        for p1, p2 in reaches:
            v, w = _reach_liquid(d, p1, p2, level)
            total_v += v
            total_l += w
        return total_v, total_l

    capacity, _ = volume_at(z_cap)
    basis = "FACILITY_PROFILE_SAG"
    if vol <= 0.0:
        return dict(depth_m=0.0, wetted_length_m=0.0, mean_liquid_area_m2=0.0, effective_area_m2=a_bore,
                    hydraulic_diameter_m=d, min_effective_area_m2=a_bore, capacity_m3=capacity, basis=basis)
    if vol >= capacity * (1.0 - 1e-12):
        spill_limited = z_spill < z_block
        raise PhysicalStateRejected(
            "POOL_SPILL_LEVEL_EXCEEDED" if spill_limited else "COMPLETE_FLOW_AREA_BLOCKAGE",
            f"retained water volume {vol:.6g} m3 on {pipe['id']} reaches the "
            + ("sag spill level (spill routing is not modelled)" if spill_limited else "full bore at the low point"),
            asset_id=pipe["id"], volume_m3=vol, capacity_m3=capacity, basis=basis,
        )
    lo, hi = z_min, z_cap
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if volume_at(mid)[0] < vol:
            lo = mid
        else:
            hi = mid
    level = 0.5 * (lo + hi)
    _, wetted = volume_at(level)
    mean_area = vol / wetted
    _, a_blk, a_eff, d_h = open_channel_segment_geometry(d, mean_area)
    vertex_depth = min(d, (level - z_min) * cos_vertex)
    return dict(
        depth_m=vertex_depth,
        wetted_length_m=wetted,
        mean_liquid_area_m2=a_blk,
        effective_area_m2=a_eff,
        hydraulic_diameter_m=d_h,
        min_effective_area_m2=max(0.0, a_bore - _clipped_segment_area_m2(d, vertex_depth)),
        capacity_m3=capacity,
        basis=basis,
    )


def step_surveyed_condensate(
    facility,
    gas_solution: SurveyedGasSolution,
    thermal_state: SurveyedThermalState,
    prev_state: SurveyedCondensateState | None,
    *,
    dry_molar_mass_kg_mol: float,
    inlet_rh_fraction: float,
    dt_s: float,
    gravity_drain_kg_s_by_pipe: dict[str, float] | None = None,
    pump_out_kg_s_by_drain: dict[str, float | None] | None = None,
    pump_reported_on_by_drain: dict[str, bool] | None = None,
    pool_length_m_by_pipe: dict[str, float] | None = None,
    prev_freezing_state: object | None = None,
    other_removed_kg_s_by_pipe: dict[str, float] | None = None,
    initial_pipe_liquid_kg: dict[str, float] | None = None,
    initial_pipe_ice_kg: dict[str, float] | None = None,
    initial_drain_mass_kg: dict[str, float] | None = None,
    nodal_mass_sources_kg_s: dict[str, float] | None = None,
    film_boundaries=None,
) -> SurveyedCondensateState | UnavailableResult:
    """Advance moisture condensation, pipe low-point pooling, and drain inventory on synthetic net."""
    if isinstance(facility, PartialFacility):
        return UnavailableResult(
            subject=f"{facility.facility_id}:actual_condensation_rate_and_cooling_yield",
            reason="Hansville gas humidity, simultaneous temperatures, and pipe low-point profiles are unavailable.",
            missing_fields=("relative_humidity", "simultaneous_observations", "profile_m"),
        )
    if not isinstance(facility, SyntheticRegressionFacility):
        raise ValueError("SyntheticRegressionFacility or PartialFacility required")

    dt = float(number(dt_s))
    rh_in = float(number(inlet_rh_fraction))
    m_dry = float(number(dry_molar_mass_kg_mol))
    if dt <= 0.0 or not 0.0 <= rh_in <= 1.0 or m_dry <= 0.0:
        raise ValueError("invalid dt_s, inlet_rh_fraction, or dry_molar_mass_kg_mol")

    raw = facility.raw_facility
    pipes = {p["id"]: p for p in raw["pipes"]}
    geom_report = facility.validation_report["geometry"]
    drains = {d["id"]: d for d in raw["drains"]}
    drains_by_pipe: dict[str, list[str]] = {}
    for did, d in drains.items():
        drains_by_pipe.setdefault(d["pipe"], []).append(did)

    prev_pipe_mass = prev_state.pipe_liquid_mass_kg if prev_state is not None else {}
    prev_drain_mass = prev_state.drain_mass_kg if prev_state is not None else {}
    grav_map = dict(gravity_drain_kg_s_by_pipe or {})
    pump_map = dict(pump_out_kg_s_by_drain or {})
    pump_on_map = dict(pump_reported_on_by_drain or {})
    pool_len_map = dict(pool_length_m_by_pipe or {})
    other_map = dict(other_removed_kg_s_by_pipe or {})
    init_liq_map = dict(initial_pipe_liquid_kg or {})
    init_ice_map = dict(initial_pipe_ice_kg or {})
    init_drain_map = dict(initial_drain_mass_kg or {})

    for label, mapping, valid_ids in (
        ("gravity_drain_kg_s_by_pipe", grav_map, pipes),
        ("other_removed_kg_s_by_pipe", other_map, pipes),
        ("pool_length_m_by_pipe", pool_len_map, pipes),
        ("initial_pipe_liquid_kg", init_liq_map, pipes),
        ("initial_pipe_ice_kg", init_ice_map, pipes),
        ("pump_out_kg_s_by_drain", pump_map, drains),
        ("pump_reported_on_by_drain", pump_on_map, drains),
        ("initial_drain_mass_kg", init_drain_map, drains),
    ):
        unknown = set(mapping) - set(valid_ids)
        if unknown:
            raise ValueError(f"unknown asset IDs in {label}: {sorted(unknown)}")

    from physics.gas.hydraulics import resolved_edge_flows

    flows = resolved_edge_flows(gas_solution)
    sources = {k: float(number(v)) for k, v in (nodal_mass_sources_kg_s or {}).items()}
    cond_rate, lat_heat, pipe_mass, pool_depth, liq_area, eff_area = {}, {}, {}, {}, {}, {}
    eff_dh, wetted_len, pool_basis = {}, {}, {}
    pipe_init_liq, pipe_init_ice, pipe_cond_kg, pipe_grav_kg, pipe_other_kg, pipe_cond_t = (
        {}, {}, {}, {}, {}, {}
    )
    m_in_map, m_out_map, dry_map, vap_in_map, vap_out_map, down_map = {}, {}, {}, {}, {}, {}
    free_drained, free_drain_node = {}, {}
    films = {}
    film_boundaries = film_boundaries or {}
    drain_arrivals_kg = {did: 0.0 for did in drains}
    total_cond_kg = 0.0
    total_other_kg = 0.0
    total_pumped_out_kg = 0.0
    prev_total_mass = 0.0

    # Whole-stream convention: edge flows are wet mass (dry gas + vapour) at the
    # pipe inlet. Dry gas is conserved along a pipe; condensed vapour leaves the gas
    # phase, so outlet flow = inlet flow - condensation rate. Junctions mix dry gas
    # and vapour streams (plus any nodal source at inlet_rh) on a mass basis.
    nodes_set = {n["id"] for n in raw["nodes"]}
    outgoing_edges: dict[str, list[tuple[str, str]]] = {}
    flowing_in: dict[str, int] = {nid: 0 for nid in nodes_set}
    for pid, p in pipes.items():
        if pid not in flows:
            continue
        m_dot = flows[pid]
        up_node, down_node = (p["start"], p["end"]) if m_dot >= 0.0 else (p["end"], p["start"])
        outgoing_edges.setdefault(up_node, []).append((pid, down_node))
        if m_dot != 0.0:
            flowing_in[down_node] += 1

    ready_nodes = sorted(nid for nid, deg in flowing_in.items() if deg == 0)
    topo_pipes: list[str] = []
    seen_in = {nid: 0 for nid in nodes_set}
    iq = 0
    while iq < len(ready_nodes):
        nid = ready_nodes[iq]
        iq += 1
        for pid, down_node in outgoing_edges.get(nid, ()):
            topo_pipes.append(pid)
            if flows[pid] != 0.0:
                seen_in[down_node] += 1
                if seen_in[down_node] == flowing_in[down_node]:
                    ready_nodes.append(down_node)
    ordered_pids = topo_pipes + [pid for pid in pipes if pid not in topo_pipes]

    node_streams: dict[str, list[tuple[float, float]]] = {}
    node_ratio: dict[str, float] = {}

    def _inlet_ratio(node: str, pid: str, t_in_c: float, p_in: float) -> float:
        if node in node_ratio:
            return node_ratio[node]
        streams = list(node_streams.get(node, ()))
        src = sources.get(node, 0.0)
        if src > 0.0:
            w_src = humidity_ratio_kg_per_kg_dry(t_in_c, p_in, rh_in, m_dry)
            streams.append((src / (1.0 + w_src), src * w_src / (1.0 + w_src)))
        tot_dry = sum(md for md, _ in streams)
        if tot_dry > 0.0:
            node_ratio[node] = sum(mv for _, mv in streams) / tot_dry
        else:
            node_ratio[node] = humidity_ratio_kg_per_kg_dry(t_in_c, p_in, rh_in, m_dry)
        return node_ratio[node]

    for pid in ordered_pids:
        p = pipes[pid]
        m_dot_raw = flows.get(pid, 0.0)
        m_dot = abs(m_dot_raw)
        up_node, down_node = (p["start"], p["end"]) if m_dot_raw >= 0.0 else (p["end"], p["start"])
        p_in = max(1000.0, float(gas_solution.node_pressures_pa.get(up_node, 101000.0)))
        p_out = max(1000.0, float(gas_solution.node_pressures_pa.get(down_node, 101000.0)))
        t_in_c = thermal_state.pipe_gas_in_k.get(pid, KELVIN_OFFSET) - KELVIN_OFFSET
        t_out_c = thermal_state.pipe_gas_out_k.get(pid, KELVIN_OFFSET) - KELVIN_OFFSET
        if m_dot > 0.0:
            w_in = _inlet_ratio(up_node, pid, t_in_c, p_in)
            m_dry_flow = m_dot / (1.0 + w_in)
            w_out = min(w_in, humidity_ratio_kg_per_kg_dry(t_out_c, p_out, 1.0, m_dry)) if w_in > 0.0 else 0.0
            m_cond = max(0.0, m_dry_flow * (w_in - w_out))
        else:
            w_in = w_out = m_dry_flow = m_cond = 0.0
        m_in_map[pid] = m_dot
        m_out_map[pid] = m_dot - m_cond
        dry_map[pid] = m_dry_flow
        vap_in_map[pid] = m_dry_flow * w_in
        vap_out_map[pid] = m_dry_flow * w_in - m_cond
        down_map[pid] = down_node
        if m_dot > 0.0:
            node_streams.setdefault(down_node, []).append((m_dry_flow, m_dry_flow * w_in - m_cond))
        cond_rate[pid] = m_cond
        lat_heat[pid] = m_cond * WATER_LATENT_VAP_J_KG

    for pid in pipes:
        p = pipes[pid]
        if prev_freezing_state is not None:
            init_liq = float(number(prev_freezing_state.liquid_mass_kg.get(pid, 0.0)))
            init_ice = float(number(prev_freezing_state.ice_mass_kg.get(pid, 0.0)))
        elif prev_state is not None:
            init_liq = float(number(prev_pipe_mass.get(pid, 0.0)))
            init_ice = float(number(prev_state.pipe_initial_ice_kg.get(pid, 0.0)))
        else:
            init_liq = float(number(init_liq_map.get(pid, 0.0)))
            init_ice = float(number(init_ice_map.get(pid, 0.0)))
        if init_liq < 0.0 or init_ice < 0.0:
            raise ValueError(f"initial pipe water/ice inventory cannot be negative on {pid}")
        cond_kg = cond_rate[pid] * dt
        total_cond_kg += cond_kg
        prev_total_mass += init_liq + init_ice
        retains = pid in pool_len_map or len(pipe_low_point_indices(p)) == 1
        free_kg = 0.0
        if pid in film_boundaries and retains:
            raise ValueError(f'{pid} cannot have both film and pool retention models')
        use_film = pid in film_boundaries and pid in thermal_state.pipe_wall_temp_k
        if use_film:
            if (init_liq or init_ice) and (prev_state is None or pid not in prev_state.moving_films):
                raise PhysicalStateRejected('MISSING_FILM_HISTORY', 'Film inventory requires prior enthalpy')
            film = advance_film(p, film_boundaries[pid], liquid=init_liq, ice=init_ice,
                                initial_j=prev_state.moving_films[pid].stored_j if prev_state and pid in prev_state.moving_films else 0.,
                                condensate=cond_kg, arrival_k=max(KELVIN_OFFSET, thermal_state.pipe_gas_out_k[pid]),
                                wall_k=thermal_state.pipe_wall_temp_k[pid], dt=dt)
            films[pid] = film
            free_kg = film.drained_kg
            free_drain_node[pid] = p['start'] if p['profile_m'][0][1] < p['profile_m'][-1][1] else p['end']
        elif not retains:
            if cond_kg and thermal_state.pipe_wall_temp_k[pid] < KELVIN_OFFSET:
                raise PhysicalStateRejected('MISSING_FILM_BOUNDARY', 'Cannot assume free drainage at a freezing wall', asset_id=pid)
            # No supported low point: liquid cannot be retained; condensate free-drains
            # by gravity to the lower pipe end. Its fate beyond that node is not modelled
            # and is recorded as removed from the pipe inventory at that node.
            if init_liq > 0.0 or init_ice > 0.0:
                raise PhysicalStateRejected(
                    "LIQUID_IN_PIPE_WITHOUT_LOW_POINT",
                    f"pipe {pid} has no single interior low point and cannot retain water",
                    asset_id=pid, liquid_kg=init_liq, ice_kg=init_ice,
                )
            z_start, z_end = float(p["profile_m"][0][1]), float(p["profile_m"][-1][1])
            if z_start == z_end and cond_kg > 0.0:
                raise PhysicalStateRejected(
                    "FLAT_PROFILE_DRAINAGE_UNSUPPORTED",
                    f"pipe {pid} has a flat profile; condensate drainage direction is undefined",
                    asset_id=pid, condensed_kg=cond_kg,
                )
            free_kg = cond_kg
            free_drain_node[pid] = p["start"] if z_start < z_end else p["end"]
        free_drained[pid] = free_kg

        # Only physically available liquid water may gravity-drain; ice never drains.
        avail_liq = film.mobile_kg if use_film else init_liq + cond_kg - free_kg
        if use_film and (grav_map.get(pid) or other_map.get(pid)):
            raise PhysicalStateRejected('FILM_OUTLET_CONFLICT', 'Film and auxiliary drainage cannot share an outlet')
        grav_cap = float(number(grav_map.get(pid, 0.0)))
        if grav_cap < 0.0:
            raise ValueError(f"negative gravity drainage rate on {pid}")
        if drains_by_pipe.get(pid) and grav_cap > 0.0:
            drained_kg = avail_liq if grav_cap * dt >= avail_liq else grav_cap * dt
            per_drain_kg = drained_kg / len(drains_by_pipe[pid])
            for did in drains_by_pipe[pid]:
                drain_arrivals_kg[did] += per_drain_kg
        else:
            drained_kg = 0.0

        other_rate = float(number(other_map.get(pid, 0.0)))
        if other_rate < 0.0:
            raise ValueError(f"negative water removal rate on {pid}")
        other_kg = other_rate * dt
        rem_liquid = avail_liq - drained_kg
        if other_kg > rem_liquid + 1e-12 * rem_liquid:
            raise PhysicalStateRejected(
                "REMOVAL_EXCEEDS_AVAILABLE_LIQUID",
                f"removed water ({other_kg} kg) on {pid} exceeds available liquid ({rem_liquid} kg); "
                "frozen ice cannot be extracted as liquid",
                asset_id=pid, requested_kg=other_kg, available_kg=rem_liquid,
            )
        other_kg = min(other_kg, rem_liquid)
        new_m = rem_liquid - other_kg
        other_kg += free_kg  # free drainage is a non-drain removal from the pipe inventory
        total_other_kg += other_kg

        t_wall_pid = float(thermal_state.pipe_wall_temp_k.get(pid, KELVIN_OFFSET))
        vol_m3 = (new_m / WATER_DENSITY_KG_M3) + (init_ice / ICE_DENSITY_REF_KG_M3)
        if use_film:
            pool = dict(depth_m=0., mean_liquid_area_m2=0., effective_area_m2=film.flow_area_m2,
                        hydraulic_diameter_m=film.hydraulic_diameter_m, wetted_length_m=film.length_m,
                        basis='MOVING_STRIP_NOT_A_LOW_POINT_POOL')
        else:
            pool = retention_pool_geometry(p, vol_m3, override_length_m=pool_len_map.get(pid))

        pipe_init_liq[pid] = init_liq
        pipe_init_ice[pid] = init_ice
        pipe_cond_kg[pid] = cond_kg
        pipe_grav_kg[pid] = drained_kg
        pipe_other_kg[pid] = other_kg
        pipe_cond_t[pid] = (max(KELVIN_OFFSET, thermal_state.pipe_gas_out_k[pid]) if use_film
                            else max(KELVIN_OFFSET, t_wall_pid))
        pipe_mass[pid] = new_m
        pool_depth[pid] = pool["depth_m"]
        liq_area[pid] = pool["mean_liquid_area_m2"]
        eff_area[pid] = pool["effective_area_m2"]
        eff_dh[pid] = pool["hydraulic_diameter_m"]
        wetted_len[pid] = pool["wetted_length_m"]
        pool_basis[pid] = pool["basis"]

    drain_mass, drain_pumped, pump_flags = {}, {}, {}
    max_sub_res = 0.0
    for did in drains:
        if prev_state is not None:
            prev_d = float(number(prev_drain_mass.get(did, 0.0)))
        else:
            prev_d = float(number(init_drain_map.get(did, 0.0)))
        if prev_d < 0.0:
            raise ValueError(f"negative initial drain inventory on {did}")
        prev_total_mass += prev_d
        arr_kg = drain_arrivals_kg[did]
        raw_pump = pump_map.get(did, 0.0)
        pump_on = bool(pump_on_map.get(did, False))
        # Pump state alone is NEVER a flow measurement: measured 0 or None -> 0 drainage.
        if raw_pump is None:
            actual_pump = 0.0
            pump_flags[did] = "PUMP_ON_UNMEASURED_ZERO_DRAINAGE" if pump_on else "NO_MEASURED_DISCHARGE"
        else:
            actual_pump = float(number(raw_pump))
            if actual_pump < 0.0:
                raise ValueError(f"negative pump discharge on {did}")
            if pump_on and actual_pump == 0.0:
                pump_flags[did] = "PUMP_REPORTED_ON_WITH_ZERO_DRAINAGE"
            else:
                pump_flags[did] = "MEASURED_DISCHARGE" if actual_pump > 0.0 else "IDLE"
        pumped_kg = actual_pump * dt
        available_kg = prev_d + arr_kg
        if pumped_kg > available_kg * (1.0 + 1e-12):
            raise PhysicalStateRejected(
                "PUMP_DISCHARGE_EXCEEDS_INVENTORY",
                f"requested discharge {pumped_kg:.6g} kg from {did} exceeds available inventory {available_kg:.6g} kg",
                asset_id=did, requested_discharge_kg=pumped_kg, requested_rate_kg_s=actual_pump,
                available_inventory_kg=available_kg, dt_s=dt,
            )
        pumped_kg = min(pumped_kg, available_kg)
        drain_mass[did] = available_kg - pumped_kg
        drain_pumped[did] = pumped_kg
        total_pumped_out_kg += pumped_kg
        max_sub_res = max(max_sub_res, abs((drain_mass[did] - prev_d) - (arr_kg - pumped_kg)))

    ice_post = {pid: films[pid].attached_ice_kg if pid in films else pipe_init_ice[pid] for pid in pipes}
    for pid in pipes:
        pipe_res = abs(
            (pipe_mass[pid] + ice_post[pid])
            - (pipe_init_liq[pid] + pipe_init_ice[pid] + pipe_cond_kg[pid] - pipe_grav_kg[pid] - pipe_other_kg[pid])
        )
        max_sub_res = max(max_sub_res, pipe_res)

    new_total_mass = sum(pipe_mass.values()) + sum(ice_post.values()) + sum(drain_mass.values())
    balance_res = max(
        max_sub_res,
        abs((new_total_mass - prev_total_mass) - (total_cond_kg - total_pumped_out_kg - total_other_kg)),
    )

    return SurveyedCondensateState(
        time_s=thermal_state.time_s,
        pipe_condensation_kg_s=cond_rate,
        pipe_latent_heat_w=lat_heat,
        pipe_liquid_mass_kg=pipe_mass,
        pipe_pool_depth_m=pool_depth,
        pipe_liquid_area_m2=liq_area,
        effective_flow_area_m2=eff_area,
        drain_mass_kg=drain_mass,
        drain_pump_flags=pump_flags,
        water_balance_residual_kg=balance_res,
        data_class=DataClass.SIMULATED,
        pipe_initial_liquid_kg=pipe_init_liq,
        pipe_initial_ice_kg=pipe_init_ice,
        pipe_condensed_kg=pipe_cond_kg,
        pipe_gravity_drained_kg=pipe_grav_kg,
        pipe_other_removed_kg=pipe_other_kg,
        pipe_condensate_arrival_temp_k=pipe_cond_t,
        effective_hydraulic_diameter_m=eff_dh,
        drain_pumped_out_kg=drain_pumped,
        pipe_inlet_mass_flow_kg_s=m_in_map,
        pipe_outlet_mass_flow_kg_s=m_out_map,
        pipe_dry_gas_kg_s=dry_map,
        pipe_vapour_in_kg_s=vap_in_map,
        pipe_vapour_out_kg_s=vap_out_map,
        pipe_downstream_node=down_map,
        pipe_free_drained_kg=free_drained,
        pipe_free_drain_node=free_drain_node,
        pipe_pool_wetted_length_m=wetted_len,
        pipe_pool_geometry_basis=pool_basis,
        moving_films=films,
    )
