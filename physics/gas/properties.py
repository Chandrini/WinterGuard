"""Gas mixture thermophysical properties with strict composition-basis gating."""
from dataclasses import dataclass
from math import sqrt
from types import MappingProxyType

from physics.data import (
    DataClass,
    MeasurementStatus,
    TrackedQuantity,
    UnavailableResult,
)
from physics.network.geometry import number
from physics.network.partial import (
    CapabilityMatrix,
    PartialFacility,
    VerificationClaim,
    VerifiedEvidenceRecord,
    verify_matrix_evidence_binding,
)

R_UNIVERSAL = 8.31446261815324  # J/(mol*K) exact SI definition
DEFAULT_STD_PRESSURE_PA = 101325.0  # Explicitly labelled standard benchmark only
DEFAULT_STD_TEMP_K = 288.7055555555556  # 60 F = 15.5556 C
MAX_IDEAL_GAS_PRESSURE_PA = 500000.0
MONATOMIC_IDEAL_CP_FLOOR_J_MOL_K = 2.5 * R_UNIVERSAL  # ~20.786 J/(mol*K)

SPECIES_MOLAR_MASS_KG_MOL = {
    "CH4": 0.01604246,
    "CO2": 0.0440095,
    "O2": 0.0319988,
    "N2": 0.0280134,
    "Ar": 0.039948,
    "H2O": 0.01801528,
}

# Representative 298 K viscosity (Pa*s) and Sutherland constants (K). Checked in
# tests against NIST WebBook 1 bar values: |error| <= 1.6 % over the ranges below.
_SPECIES_SUTHERLAND = {
    "CH4": (1.106e-5, 197.8, 298.15),
    "CO2": (1.490e-5, 240.0, 298.15),
    "O2": (2.055e-5, 127.0, 298.15),
    "N2": (1.776e-5, 111.0, 298.15),
    "Ar": (2.262e-5, 142.0, 298.15),
    "H2O": (9.870e-6, 650.0, 298.15),
}

# Ideal-gas Cp/R NASA-7 low-range coefficients (a1..a5), GRI-Mech 3.0 thermo30.dat
# (combustion.berkeley.edu/gri-mech/version30). Valid ranges are those published there.
_NASA7_LOW = {
    "CH4": ((5.14987613, -1.36709788e-2, 4.91800599e-5, -4.84743026e-8, 1.66693956e-11), 200.0, 1000.0),
    "CO2": ((2.35677352, 8.98459677e-3, -7.12356269e-6, 2.45919022e-9, -1.43699548e-13), 200.0, 1000.0),
    "O2": ((3.78245636, -2.99673416e-3, 9.84730201e-6, -9.68129509e-9, 3.24372837e-12), 200.0, 1000.0),
    "N2": ((3.298677, 1.4082404e-3, -3.963222e-6, 5.641515e-9, -2.444854e-12), 300.0, 1000.0),
    "H2O": ((4.19864056, -2.03643410e-3, 6.52040211e-6, -5.48797062e-9, 1.77197817e-12), 200.0, 1000.0),
}

# Dilute-gas conductivity k(T) = k0 + k1*(T-273.15) + k2*(T-273.15)^2 (W/m/K), least-squares
# fit to NIST WebBook 1 bar isobars (max fit error 0.24 %). Valid only over the fitted span.
_SPECIES_K_QUAD = {
    "N2": (0.0239901, 7.48381e-05, -4.25714e-08),
    "CH4": (0.0305688, 0.000132417, 1.48514e-07),
    "CO2": (0.0147678, 7.39481e-05, 3.66931e-08),
    "O2": (0.0243415, 8.07898e-05, -3.52286e-08),
    "Ar": (0.0164767, 5.15032e-05, -3.09714e-08),
    "H2O": (0.0160, 7.5e-05, 0.0),
}

# Published/verified validity range (K) for every species correlation. Extrapolation is rejected.
SPECIES_PROPERTY_VALIDITY_K = {
    "CH4": {"cp": (200.0, 1000.0, "GRI-Mech 3.0 NASA-7"), "viscosity": (200.0, 400.0, "Sutherland vs NIST WebBook"),
            "conductivity": (200.0, 400.0, "fit to NIST WebBook")},
    "CO2": {"cp": (200.0, 1000.0, "GRI-Mech 3.0 NASA-7"), "viscosity": (220.0, 400.0, "Sutherland vs NIST WebBook"),
            "conductivity": (220.0, 400.0, "fit to NIST WebBook")},
    "O2": {"cp": (200.0, 1000.0, "GRI-Mech 3.0 NASA-7"), "viscosity": (200.0, 400.0, "Sutherland vs NIST WebBook"),
           "conductivity": (200.0, 400.0, "fit to NIST WebBook")},
    "N2": {"cp": (200.0, 1000.0, "7R/2 rigid diatomic below 300 K; GRI-Mech 3.0 NASA-7 300-1000 K"),
           "viscosity": (200.0, 400.0, "Sutherland vs NIST WebBook"), "conductivity": (200.0, 400.0, "fit to NIST WebBook")},
    "Ar": {"cp": (200.0, 1000.0, "monatomic ideal gas 5R/2"), "viscosity": (200.0, 400.0, "Sutherland vs NIST WebBook"),
           "conductivity": (200.0, 400.0, "fit to NIST WebBook")},
    "H2O": {"cp": (200.0, 1000.0, "GRI-Mech 3.0 NASA-7"),
            "viscosity": (273.15, 373.15, "Sutherland; NOT independently verified in this repository"),
            "conductivity": (273.15, 373.15, "linear; NOT independently verified in this repository")},
}


def mixture_validity_range_k(species) -> tuple[float, float]:
    """Intersection of every correlation's validity range for the species present."""
    lo = max(r[0] for sp in species for r in SPECIES_PROPERTY_VALIDITY_K[sp].values())
    hi = min(r[1] for sp in species for r in SPECIES_PROPERTY_VALIDITY_K[sp].values())
    return lo, hi


# Backwards-compatible overall bounds (envelope of all species; mixtures are narrower).
MIN_VALID_GAS_TEMP_K = 200.0
MAX_VALID_GAS_TEMP_K = 400.0

SCFM_TO_STD_M3_S = 0.028316846592 / 60.0  # Exact international ft3/min -> m3/s


@dataclass(frozen=True)
class GasComposition:
    """Deeply immutable gas composition in mole/volume fractions (no implicit N2 assumption)."""

    fractions: MappingProxyType | dict[str, float]
    basis_label: str  # "dry" or "wet"
    data_class: DataClass

    def __post_init__(self):
        if self.basis_label not in ("dry", "wet"):
            raise ValueError("basis_label must be 'dry' or 'wet'")
        if not isinstance(self.data_class, DataClass):
            raise ValueError("data_class must be a DataClass")
        if not isinstance(self.fractions, (dict, MappingProxyType)) or not self.fractions:
            raise ValueError("fractions must be a non-empty mapping")
        cleaned: dict[str, float] = {}
        total = 0.0
        for sp, val in self.fractions.items():
            if sp not in SPECIES_MOLAR_MASS_KG_MOL:
                raise ValueError(f"unsupported gas species without thermophysical constants: {sp!r}")
            v = number(val)
            if not 0.0 <= v <= 1.0:
                raise ValueError(f"invalid mole fraction for {sp}: {v}")
            cleaned[sp] = v
            total += v
        if abs(total - 1.0) > 1e-3:
            raise ValueError(f"gas composition fractions must sum to 1.0 (got {total:.6f})")
        if self.basis_label == "dry" and cleaned.get("H2O", 0.0) > 0.0:
            raise ValueError("dry-basis GasComposition cannot include non-zero H2O mole fraction")
        object.__setattr__(self, "fractions", MappingProxyType(cleaned))


@dataclass(frozen=True)
class GasProperties:
    """Thermophysical mixture state computed under ideal-gas approximation."""

    temp_k: float
    pressure_pa: float
    molar_mass_kg_mol: float
    density_kg_m3: float
    viscosity_pa_s: float
    cp_j_kg_k: float
    thermal_conductivity_w_mk: float
    prandtl: float
    data_class: DataClass
    approximation_note: str
    cv_j_kg_k: float = 0.0
    gamma: float = 1.3


def _species_viscosity(sp: str, temp_k: float) -> float:
    mu0, s_const, t0 = _SPECIES_SUTHERLAND[sp]
    return mu0 * (temp_k / t0) ** 1.5 * (t0 + s_const) / (temp_k + s_const)


def _species_cp_molar(sp: str, temp_k: float) -> float:
    if sp == "Ar":
        return MONATOMIC_IDEAL_CP_FLOOR_J_MOL_K
    if sp == "N2" and temp_k < 300.0:
        # Vibrational contribution of N2 is < 0.1 % below 300 K (rigid diatomic limit).
        return 3.5 * R_UNIVERSAL
    a, lo, hi = _NASA7_LOW[sp]
    if not lo <= temp_k <= hi:
        raise ValueError(f"{sp} heat capacity requested at {temp_k} K outside published range [{lo}, {hi}] K")
    return R_UNIVERSAL * (a[0] + a[1] * temp_k + a[2] * temp_k ** 2 + a[3] * temp_k ** 3 + a[4] * temp_k ** 4)


def _species_k(sp: str, temp_k: float) -> float:
    k0, k1, k2 = _SPECIES_K_QUAD[sp]
    dt = temp_k - 273.15
    return k0 + k1 * dt + k2 * dt * dt


def compute_gas_properties(
    composition: GasComposition,
    temp_k: float,
    pressure_pa: float,
    *,
    data_class: DataClass = DataClass.DERIVED,
) -> GasProperties:
    """Compute ideal-gas mixture properties using Wilke viscosity and Mason-Saxena conductivity."""
    if not isinstance(composition, GasComposition):
        raise ValueError("GasComposition required")
    if not isinstance(data_class, DataClass):
        raise ValueError("data_class must be a DataClass")
    t_k = float(number(temp_k))
    p_pa = float(number(pressure_pa))
    if p_pa <= 0.0:
        raise ValueError("pressure_pa must be positive")
    total_x = sum(composition.fractions.values())
    norm = {sp: x / total_x for sp, x in composition.fractions.items() if x > 0.0}
    t_lo, t_hi = mixture_validity_range_k(norm)
    if not t_lo <= t_k <= t_hi:
        raise ValueError(
            f"temp_k ({t_k} K) outside validated property range [{t_lo}, {t_hi}] K for species {sorted(norm)}; "
            "extrapolation is not supported"
        )

    m_mix = sum(x * SPECIES_MOLAR_MASS_KG_MOL[sp] for sp, x in norm.items())
    rho = (p_pa * m_mix) / (R_UNIVERSAL * t_k)
    cp_molar = sum(x * _species_cp_molar(sp, t_k) for sp, x in norm.items())
    cp_mass = cp_molar / m_mix
    r_specific = R_UNIVERSAL / m_mix
    cv_mass = cp_mass - r_specific
    gamma = cp_mass / cv_mass

    # Wilke (1950) mixing for viscosity; Mason-Saxena (epsilon = 1.065 for i != j) for conductivity.
    mu_i = {sp: _species_viscosity(sp, t_k) for sp in norm}
    k_i = {sp: _species_k(sp, t_k) for sp in norm}
    mu_mix = 0.0
    k_mix = 0.0
    for sp_i, x_i in norm.items():
        denom_mu = 0.0
        denom_k = 0.0
        m_i = SPECIES_MOLAR_MASS_KG_MOL[sp_i]
        for sp_j, x_j in norm.items():
            m_j = SPECIES_MOLAR_MASS_KG_MOL[sp_j]
            phi = (1.0 + sqrt(mu_i[sp_i] / mu_i[sp_j]) * (m_j / m_i) ** 0.25) ** 2 / sqrt(
                8.0 * (1.0 + m_i / m_j)
            )
            denom_mu += x_j * phi
            a_ij = phi if sp_i == sp_j else 1.065 * phi
            denom_k += x_j * a_ij
        mu_mix += x_i * mu_i[sp_i] / denom_mu
        k_mix += x_i * k_i[sp_i] / denom_k

    pr = mu_mix * cp_mass / k_mix
    high_p_note = (
        f" Warning: P={p_pa:.0f} Pa exceeds low-pressure ideal-gas bound ({MAX_IDEAL_GAS_PRESSURE_PA:.0f} Pa)."
        if p_pa > MAX_IDEAL_GAS_PRESSURE_PA
        else ""
    )
    return GasProperties(
        temp_k=t_k,
        pressure_pa=p_pa,
        molar_mass_kg_mol=m_mix,
        density_kg_m3=rho,
        viscosity_pa_s=mu_mix,
        cp_j_kg_k=cp_mass,
        thermal_conductivity_w_mk=k_mix,
        prandtl=pr,
        cv_j_kg_k=cv_mass,
        gamma=gamma,
        data_class=data_class,
        approximation_note=(
            f"Ideal-gas mixture ({composition.basis_label} basis, Z=1.0) with Wilke viscosity & Mason-Saxena conductivity; "
            f"validated {t_lo:.0f}-{t_hi:.0f} K for this composition (see SPECIES_PROPERTY_VALIDITY_K); "
            f"low-pressure landfill gas (~80-120 kPa)."
            f"{high_p_note}"
        ),
    )


def scfm_to_mass_flow_kg_s(
    scfm: float,
    molar_mass_kg_mol: float,
    *,
    p_std_pa: float,
    t_std_k: float,
) -> float:
    """Convert standard volumetric flow (SCFM) to mass flow (kg/s) at documented (P_std, T_std)."""
    q_scfm = number(scfm)
    if q_scfm < 0.0:
        raise ValueError("SCFM cannot be negative")
    m_kg_mol = number(molar_mass_kg_mol)
    p_std = number(p_std_pa)
    t_std = number(t_std_k)
    if m_kg_mol <= 0.0 or p_std <= 0.0 or t_std <= 0.0:
        raise ValueError("molar mass, p_std_pa, and t_std_k must be positive")
    v_std_m3_s = q_scfm * SCFM_TO_STD_M3_S
    rho_std = (p_std * m_kg_mol) / (R_UNIVERSAL * t_std)
    return v_std_m3_s * rho_std


def scfm_to_actual_m3_h(
    scfm: float,
    *,
    p_std_pa: float,
    t_std_k: float,
    actual_pressure_pa: float,
    actual_temp_k: float,
) -> float:
    """Convert SCFM to actual cubic meters per hour (ACFM equivalent in m3/h) via ideal-gas law."""
    q_scfm = number(scfm)
    p_s = number(p_std_pa)
    t_s = number(t_std_k)
    p_a = number(actual_pressure_pa)
    t_a = number(actual_temp_k)
    if q_scfm < 0.0 or p_s <= 0.0 or t_s <= 0.0 or p_a <= 0.0 or t_a <= 0.0:
        raise ValueError("invalid SCFM/ACFM state parameters")
    return q_scfm * SCFM_TO_STD_M3_S * 3600.0 * (p_s / p_a) * (t_a / t_s)


def actual_m3h_to_mass_flow_kg_s(
    actual_m3_h: float,
    density_kg_m3: float,
) -> float:
    """Convert actual volumetric flow (m3/h) to mass flow (kg/s)."""
    q_act = number(actual_m3_h)
    rho = number(density_kg_m3)
    if q_act < 0.0 or rho <= 0.0:
        raise ValueError("actual_m3_h must be non-negative and density positive")
    return (q_act / 3600.0) * rho


def validate_hansville_composition_evidence(
    partial: PartialFacility,
    bound: dict[VerificationClaim, VerifiedEvidenceRecord],
    composition_fractions: dict[str, float] | MappingProxyType,
    scfm_qty: TrackedQuantity | None = None,
    *,
    quarter: str | None = None,
    asset_id: str | None = None,
) -> GasComposition:
    """Validate caller composition against speciation, dry/wet basis, and measured Hansville gas %."""
    dry_wet = bound[VerificationClaim.DRY_WET_MOISTURE_BASIS].verified_basis
    spec = bound[VerificationClaim.BALANCE_GAS_SPECIATION].verified_basis["species"]
    comp = GasComposition(
        fractions=composition_fractions,
        basis_label=dry_wet["gas_basis"],
        data_class=DataClass.DERIVED,
    )
    if comp.basis_label == "wet" and comp.fractions.get("H2O", 0.0) <= 0.0:
        raise ValueError("wet-basis composition requires positive H2O fraction matching DRY_WET_MOISTURE_BASIS")

    allowed_balance = {"CH4", "CO2", "O2"}
    if isinstance(spec, MappingProxyType):
        spec_norm = {s: v for s, v in spec.items() if s != "H2O_trace"}
        allowed_balance |= set(spec_norm)
    else:
        for tok in spec:
            allowed_balance.add("H2O" if tok == "H2O_trace" else tok)
    unexpected = {sp for sp, val in comp.fractions.items() if val > 0.0 and sp not in allowed_balance}
    if unexpected:
        raise ValueError(
            f"composition_fractions contains unverified species {sorted(unexpected)} absent from BALANCE_GAS_SPECIATION"
        )

    # Verify measured CH4, CO2, O2 when matching Hansville monitoring row is uniquely identifiable.
    matched_rows = []
    if scfm_qty is not None:
        for row in (*partial.dataset.wells, *partial.dataset.blowers):
            if row.flow_rate_scfm == scfm_qty:
                matched_rows.append(row)
    elif quarter is not None and asset_id is not None:
        for row in partial.dataset.wells:
            if row.quarter == quarter and row.asset_id == asset_id:
                matched_rows.append(row)
        for row in partial.dataset.blowers:
            if row.quarter == quarter and row.port == asset_id:
                matched_rows.append(row)

    if len(matched_rows) == 1:
        row = matched_rows[0]
        total_x = sum(comp.fractions.values())
        norm_fracs = {sp: x / total_x for sp, x in comp.fractions.items()}
        for field_name, sp_key in (("ch4_fraction", "CH4"), ("co2_fraction", "CO2"), ("o2_fraction", "O2")):
            q = getattr(row, field_name)
            if q.status == MeasurementStatus.AVAILABLE and q.value is not None:
                measured_dry = float(q.value)
                supplied = norm_fracs.get(sp_key, 0.0)
                if comp.basis_label == "wet" and norm_fracs.get("H2O", 0.0) < 1.0:
                    supplied_cmp = supplied / (1.0 - norm_fracs.get("H2O", 0.0))
                else:
                    supplied_cmp = supplied
                if abs(supplied_cmp - measured_dry) > 0.015:
                    raise ValueError(
                        f"composition_fractions[{sp_key}]={supplied_cmp:.4f} conflicts with REAL measured "
                        f"Hansville {sp_key}={measured_dry:.4f} on {getattr(row, 'asset_id', getattr(row, 'port', ''))}"
                    )
    return comp


def compute_hansville_gas_properties(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | None,
    temp_k: float,
    pressure_pa: float,
    composition_fractions: dict[str, float],
    *,
    quarter: str | None = None,
    asset_id: str | None = None,
) -> GasProperties | UnavailableResult:
    """Gated gas mixture thermophysical properties for Hansville; requires speciation, moisture, MW."""
    bound, err = verify_matrix_evidence_binding(
        matrix,
        partial,
        "gas_mixture_thermophysical_properties",
        (
            VerificationClaim.BALANCE_GAS_SPECIATION,
            VerificationClaim.DRY_WET_MOISTURE_BASIS,
            VerificationClaim.MOLECULAR_WEIGHT_BASIS,
        ),
        verified_evidence,
    )
    if err is not None:
        return err
    comp = validate_hansville_composition_evidence(
        partial, bound, composition_fractions, quarter=quarter, asset_id=asset_id
    )
    return compute_gas_properties(comp, temp_k, pressure_pa, data_class=DataClass.DERIVED)


def compute_hansville_scfm_mass_flow(
    partial: PartialFacility,
    matrix: CapabilityMatrix,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | None,
    scfm_qty: TrackedQuantity,
    composition_fractions: dict[str, float],
) -> TrackedQuantity | UnavailableResult:
    """Gated SCFM -> kg/s conversion for Hansville strictly bound to CapabilityMatrix evidence."""
    bound, err = verify_matrix_evidence_binding(
        matrix,
        partial,
        "calibrated_scfm_mass_flow",
        (
            VerificationClaim.SCFM_STANDARD_CONDITIONS,
            VerificationClaim.BALANCE_GAS_SPECIATION,
            VerificationClaim.DRY_WET_MOISTURE_BASIS,
            VerificationClaim.MOLECULAR_WEIGHT_BASIS,
        ),
        verified_evidence,
    )
    if err is not None:
        return err
    if not isinstance(scfm_qty, TrackedQuantity):
        raise ValueError("scfm_qty must be TrackedQuantity")
    if scfm_qty.unit != "SCFM":
        raise ValueError(f"compute_hansville_scfm_mass_flow requires unit='SCFM', got {scfm_qty.unit!r}")
    if scfm_qty.status == MeasurementStatus.NOT_AVAILABLE:
        return UnavailableResult(
            subject="hansville:scfm_mass_flow",
            reason="Flow measurement is NOT_AVAILABLE; missing flow is never treated as zero.",
            missing_fields=("flow_rate_scfm",),
        )
    if scfm_qty.status != MeasurementStatus.AVAILABLE:
        return UnavailableResult(
            subject="hansville:scfm_mass_flow",
            reason=f"Flow measurement status is {scfm_qty.status.value}; exact scalar mass flow requires AVAILABLE flow.",
            missing_fields=("flow_rate_scfm",),
        )

    scfm_basis = bound[VerificationClaim.SCFM_STANDARD_CONDITIONS].verified_basis
    comp = validate_hansville_composition_evidence(partial, bound, composition_fractions, scfm_qty)
    total_x = sum(comp.fractions.values())
    norm = {sp: x / total_x for sp, x in comp.fractions.items()}
    m_mix = sum(x * SPECIES_MOLAR_MASS_KG_MOL[sp] for sp, x in norm.items())
    m_dot = scfm_to_mass_flow_kg_s(
        scfm_qty.value,
        m_mix,
        p_std_pa=scfm_basis["p_std_pa"],
        t_std_k=scfm_basis["t_std_k"],
    )
    rho_std = (number(scfm_basis["p_std_pa"]) * m_mix) / (R_UNIVERSAL * number(scfm_basis["t_std_k"]))
    uncertainty_kg_s = (
        abs(number(scfm_qty.uncertainty)) * SCFM_TO_STD_M3_S * rho_std
        if scfm_qty.uncertainty is not None
        else None
    )
    return TrackedQuantity(
        value=m_dot,
        unit="kg/s",
        status=MeasurementStatus.AVAILABLE,
        data_class=DataClass.DERIVED,
        raw_value=scfm_qty.raw_value,
        raw_unit="SCFM",
        uncertainty=uncertainty_kg_s,
        formula_id="SCFM * 0.028316846592 / 60 * (P_std * M_mix / (R_u * T_std))",
        conversion_basis=(
            f"Ideal-gas standard density at verified (P_std={scfm_basis['p_std_pa']} Pa, "
            f"T_std={scfm_basis['t_std_k']} K); distinct from actual volumetric flow ACFM."
        ),
        quality_flags=scfm_qty.quality_flags,
        citation=scfm_qty.citation,
    )
