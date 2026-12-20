"""Provenance, availability, and quality primitives for Phase 2A data ingestion."""
from dataclasses import dataclass
from enum import Enum

from physics.network.geometry import number


class DataClass(str, Enum):
    """Mandatory Phase 2 data classification."""

    REAL = "REAL"
    DERIVED = "DERIVED"
    GENERATED = "GENERATED"
    SIMULATED = "SIMULATED"


class MeasurementStatus(str, Enum):
    """Explicit availability status; NOT_AVAILABLE is never coerced to zero."""

    AVAILABLE = "AVAILABLE"
    RANGE = "RANGE"
    NOT_AVAILABLE = "NOT_AVAILABLE"


@dataclass(frozen=True)
class SourceCitation:
    """Documented report and page traceability for a record or quantity."""

    source_report: str | None
    source_pdf_page: str | None
    recorded_at: str | None = None


@dataclass(frozen=True)
class UnavailableResult:
    """Explicit boundary returned when required real engineering inputs are absent."""

    subject: str
    reason: str
    missing_fields: tuple[str, ...] = ()
    required_documents: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrackedQuantity:
    """Scalar or interval engineering value with full unit and provenance metadata."""

    value: float | None
    unit: str
    status: MeasurementStatus = MeasurementStatus.AVAILABLE
    data_class: DataClass = DataClass.REAL
    interval: tuple[float, float] | None = None
    raw_value: str | float | int | None = None
    raw_unit: str | None = None
    formula_id: str | None = None
    method_id: str | None = None
    conversion_basis: str | None = None
    quality_flags: tuple[str, ...] = ()
    citation: SourceCitation | None = None
    uncertainty: float | None = None

    def __post_init__(self):
        if not isinstance(self.status, MeasurementStatus):
            raise ValueError("invalid measurement status")
        if not isinstance(self.data_class, DataClass):
            raise ValueError("invalid data class")
        if self.status == MeasurementStatus.NOT_AVAILABLE:
            if self.value is not None or self.interval is not None:
                raise ValueError("NOT_AVAILABLE quantity cannot carry a numeric value")
        elif self.status == MeasurementStatus.AVAILABLE:
            if self.value is None or self.interval is not None:
                raise ValueError("AVAILABLE quantity requires scalar value without interval")
            number(self.value)
        elif self.status == MeasurementStatus.RANGE:
            if self.value is not None or self.interval is None or len(self.interval) != 2:
                raise ValueError("RANGE quantity requires a (low, high) interval only")
            lo, hi = number(self.interval[0]), number(self.interval[1])
            if lo > hi:
                raise ValueError("RANGE lower bound exceeds upper bound")
        if self.uncertainty is not None and number(self.uncertainty) < 0:
            raise ValueError("uncertainty cannot be negative")


def parse_semicolon_tokens(text: str | None) -> tuple[str, ...]:
    """Split semicolon-delimited report metadata while preserving token order."""
    if text is None:
        return ()
    return tuple(part.strip() for part in text.split(";") if part.strip())


def parse_numeric_or_range(raw: str | None) -> tuple[float | None, tuple[float, float] | None, MeasurementStatus]:
    """Parse a scalar number, a 'low-high' interval, or 'NOT_AVAILABLE'."""
    if raw is None:
        return None, None, MeasurementStatus.NOT_AVAILABLE
    text = raw.strip()
    if not text or text.upper() == "NOT_AVAILABLE":
        return None, None, MeasurementStatus.NOT_AVAILABLE
    try:
        return float(number(float(text))), None, MeasurementStatus.AVAILABLE
    except ValueError:
        pass
    parts = text.split("-")
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        lo = float(number(float(parts[0].strip())))
        hi = float(number(float(parts[1].strip())))
        return None, (lo, hi), MeasurementStatus.RANGE
    raise ValueError(f"unrecognized numeric or range token: {raw!r}")


def not_available(
    unit: str,
    *,
    raw_value: str | None = "NOT_AVAILABLE",
    raw_unit: str | None = None,
    data_class: DataClass = DataClass.REAL,
    quality_flags: tuple[str, ...] = (),
    citation: SourceCitation | None = None,
) -> TrackedQuantity:
    """Construct an explicit NOT_AVAILABLE TrackedQuantity."""
    return TrackedQuantity(
        value=None,
        unit=unit,
        status=MeasurementStatus.NOT_AVAILABLE,
        data_class=data_class,
        raw_value=raw_value,
        raw_unit=raw_unit,
        quality_flags=quality_flags,
        citation=citation,
    )
