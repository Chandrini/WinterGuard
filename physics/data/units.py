"""SI unit conversions with documented reference bases and provenance retention."""
from collections.abc import Callable

from physics.network.geometry import number

from .provenance import DataClass, MeasurementStatus, TrackedQuantity

FAHRENHEIT_OFFSET = 32.0
FAHRENHEIT_SCALE = 5.0 / 9.0
KELVIN_OFFSET = 273.15
FEET_TO_METERS = 0.3048
INCHES_TO_METERS = 0.0254
US_GALLONS_TO_M3 = 0.003785411784
# Conventional inH2O at 4 C (1000 kg/m3 * 9.80665 m/s2 * 0.0254 m).
INH2O_4C_TO_PA = 249.08891
# Alternative 60 F water-column factor documented for reference comparison.
INH2O_60F_TO_PA = 248.84

INH2O_CONVERSION_BASIS = (
    "Conventional 4 C water-column factor (249.08891 Pa/inH2O); "
    "source instrument calibration temperature unconfirmed; raw inH2O retained."
)
IDEAL_GAS_MOLAR_APPROX_BASIS = (
    "Volume-percent converted to volume fraction (% / 100); treated as approximate "
    "molar fraction only under ideal-gas approximation; dry vs. wet basis unconfirmed."
)
SCFM_BASIS_UNCONFIRMED = (
    "Retained in SCFM; conversion to mass flow or actual m3/s unavailable without "
    "documented instrument standard (P_std, T_std) and gas composition basis."
)


def _transform(
    qty: TrackedQuantity,
    fn: Callable[[float], float],
    target_unit: str,
    *,
    formula_id: str,
    conversion_basis: str | None = None,
    scale_for_uncertainty: float | None = None,
) -> TrackedQuantity:
    """Apply a monotonic unit transform while preserving raw values and missing state."""
    raw_value = qty.raw_value if qty.raw_value is not None else qty.value
    raw_unit = qty.raw_unit if qty.raw_unit is not None else qty.unit
    uncertainty = (
        None
        if qty.uncertainty is None or scale_for_uncertainty is None
        else number(qty.uncertainty) * scale_for_uncertainty
    )
    if qty.status == MeasurementStatus.NOT_AVAILABLE:
        return TrackedQuantity(
            value=None,
            unit=target_unit,
            status=MeasurementStatus.NOT_AVAILABLE,
            data_class=qty.data_class,
            raw_value=raw_value,
            raw_unit=raw_unit,
            formula_id=formula_id,
            conversion_basis=conversion_basis,
            quality_flags=qty.quality_flags,
            citation=qty.citation,
            uncertainty=uncertainty,
        )
    if qty.status == MeasurementStatus.RANGE:
        lo, hi = qty.interval
        return TrackedQuantity(
            value=None,
            interval=(fn(lo), fn(hi)),
            unit=target_unit,
            status=MeasurementStatus.RANGE,
            data_class=DataClass.DERIVED,
            raw_value=raw_value,
            raw_unit=raw_unit,
            formula_id=formula_id,
            conversion_basis=conversion_basis,
            quality_flags=qty.quality_flags,
            citation=qty.citation,
            uncertainty=uncertainty,
        )
    return TrackedQuantity(
        value=fn(number(qty.value)),
        unit=target_unit,
        status=MeasurementStatus.AVAILABLE,
        data_class=DataClass.DERIVED,
        raw_value=raw_value,
        raw_unit=raw_unit,
        formula_id=formula_id,
        conversion_basis=conversion_basis,
        quality_flags=qty.quality_flags,
        citation=qty.citation,
        uncertainty=uncertainty,
    )


def f_to_c(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert degF temperature to degC."""
    return _transform(
        qty,
        lambda t_f: (t_f - FAHRENHEIT_OFFSET) * FAHRENHEIT_SCALE,
        "degC",
        formula_id="(T_F - 32) * 5/9",
        scale_for_uncertainty=FAHRENHEIT_SCALE,
    )


def f_to_k(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert degF temperature to K."""
    return _transform(
        qty,
        lambda t_f: (t_f - FAHRENHEIT_OFFSET) * FAHRENHEIT_SCALE + KELVIN_OFFSET,
        "K",
        formula_id="(T_F - 32) * 5/9 + 273.15",
        scale_for_uncertainty=FAHRENHEIT_SCALE,
    )


def delta_f_to_k(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert a temperature difference in degF to K (equal to delta degC)."""
    return _transform(
        qty,
        lambda dt_f: dt_f * FAHRENHEIT_SCALE,
        "K",
        formula_id="dT_F * 5/9",
        conversion_basis="Observed port temperature difference only; not compression/motor heat.",
        scale_for_uncertainty=FAHRENHEIT_SCALE,
    )


def inh2o_to_pa(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert gauge/differential pressure from inH2O to Pa with documented ref basis."""
    return _transform(
        qty,
        lambda p: p * INH2O_4C_TO_PA,
        "Pa",
        formula_id="P_inH2O * 249.08891",
        conversion_basis=INH2O_CONVERSION_BASIS,
        scale_for_uncertainty=INH2O_4C_TO_PA,
    )


def ft_to_m(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert feet to metres."""
    return _transform(
        qty,
        lambda length_ft: length_ft * FEET_TO_METERS,
        "m",
        formula_id="L_ft * 0.3048",
        scale_for_uncertainty=FEET_TO_METERS,
    )


def in_to_m(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert inches to metres."""
    return _transform(
        qty,
        lambda d_in: d_in * INCHES_TO_METERS,
        "m",
        formula_id="D_in * 0.0254",
        scale_for_uncertainty=INCHES_TO_METERS,
    )


def gal_to_m3(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert US gallons to cubic metres."""
    return _transform(
        qty,
        lambda vol_gal: vol_gal * US_GALLONS_TO_M3,
        "m3",
        formula_id="V_gal * 0.003785411784",
        scale_for_uncertainty=US_GALLONS_TO_M3,
    )


def pct_vol_to_fraction(qty: TrackedQuantity) -> TrackedQuantity:
    """Convert % by volume to volume fraction, documenting ideal-gas approximation."""
    if qty.status == MeasurementStatus.AVAILABLE and not 0.0 <= number(qty.value) <= 100.0:
        raise ValueError(f"percentage out of [0, 100]: {qty.value}")
    return _transform(
        qty,
        lambda pct: pct / 100.0,
        "vol_fraction",
        formula_id="pct_vol / 100",
        conversion_basis=IDEAL_GAS_MOLAR_APPROX_BASIS,
        scale_for_uncertainty=0.01,
    )


def scfm_passthrough(qty: TrackedQuantity) -> TrackedQuantity:
    """Retain SCFM without guessing standard pressure/temperature basis."""
    return TrackedQuantity(
        value=qty.value,
        interval=qty.interval,
        unit="SCFM",
        status=qty.status,
        data_class=qty.data_class,
        raw_value=qty.raw_value if qty.raw_value is not None else qty.value,
        raw_unit="SCFM",
        conversion_basis=SCFM_BASIS_UNCONFIRMED,
        quality_flags=qty.quality_flags,
        citation=qty.citation,
        uncertainty=qty.uncertainty,
    )
