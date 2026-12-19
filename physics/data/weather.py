"""External meteorological boundary contract kept separate from landfill sensors."""
from dataclasses import dataclass
from datetime import datetime, timezone
import re

from physics.data.provenance import DataClass, MeasurementStatus, TrackedQuantity
from physics.network.geometry import number

HYPOTHETICAL_SENSITIVITY_TAG = "HYPOTHETICAL_SENSITIVITY_INPUT"
_STRICT_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
_PLACEHOLDER_WEATHER_TOKENS = frozenset({
    "unknown",
    "tbd",
    "na",
    "n/a",
    "none",
    "null",
    "placeholder",
    "mock",
    "fake",
    "dummy",
    "x",
})


def _check_metadata_label(text: str, field_name: str) -> str:
    """Require non-empty non-placeholder station or source label."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{field_name} is required")
    cleaned = text.strip()
    if cleaned.lower() in _PLACEHOLDER_WEATHER_TOKENS:
        raise ValueError(f"{field_name} cannot be a placeholder value: {text!r}")
    return cleaned


def _parse_utc(text: str) -> datetime:
    """Parse strict ISO-8601 UTC timestamp ending in 'Z' (fractional seconds supported)."""
    if not isinstance(text, str) or not _STRICT_UTC_RE.match(text):
        raise ValueError("strict ISO-8601 UTC timestamp 'YYYY-MM-DDTHH:MM:SS[.f]Z' required")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo != timezone.utc:
        raise ValueError("UTC timezone required")
    return dt


def _check_quantity_unit(qty: TrackedQuantity, expected_unit: str, name: str) -> None:
    """Verify status, unit, immutability, and physical domain bounds on weather quantities."""
    if not isinstance(qty, TrackedQuantity):
        raise ValueError(f"{name} must be TrackedQuantity")
    if not isinstance(qty.status, MeasurementStatus):
        raise ValueError(f"{name} has invalid MeasurementStatus")
    if not isinstance(qty.quality_flags, tuple):
        raise ValueError(f"{name}.quality_flags must be an immutable tuple")
    if qty.unit != expected_unit:
        raise ValueError(f"{name} must use unit {expected_unit!r}, got {qty.unit!r}")
    if qty.status == MeasurementStatus.NOT_AVAILABLE:
        return
    if qty.status == MeasurementStatus.RANGE:
        if not isinstance(qty.interval, tuple) or len(qty.interval) != 2:
            raise ValueError(f"{name} RANGE requires immutable 2-tuple (low, high) interval")
        lo, hi = number(qty.interval[0]), number(qty.interval[1])
        if lo > hi:
            raise ValueError(f"{name} RANGE lower bound exceeds upper bound")
        values = (lo, hi)
    elif qty.status == MeasurementStatus.AVAILABLE:
        if qty.value is None:
            raise ValueError(f"{name} AVAILABLE requires scalar value")
        values = (number(qty.value),)
    else:
        raise ValueError(f"unsupported MeasurementStatus on {name}: {qty.status}")
    for v in values:
        if name == "air_temp_c" and not (-273.15 < v <= 100.0):
            raise ValueError("air_temp_c must be finite within (-273.15, 100.0] degC")
        if name == "barometric_pa" and not (30000.0 <= v <= 120000.0):
            raise ValueError("barometric_pa must be finite within [30000, 120000] Pa")
        if name == "wind_m_s" and not (0.0 <= v <= 150.0):
            raise ValueError("wind_m_s must be within [0, 150] m/s")
        if name == "snow_depth_m" and not (0.0 <= v <= 20.0):
            raise ValueError("snow_depth_m must be within [0, 20] m")
        if name == "rh_fraction" and not 0.0 <= v <= 1.0:
            raise ValueError("rh_fraction must be within [0, 1]")


@dataclass(frozen=True)
class WeatherObservation:
    """Single external meteorological boundary record (never a landfill sensor reading)."""

    station_id: str
    source: str
    utc: str
    observed_at: datetime
    data_class: DataClass
    air_temp_c: TrackedQuantity
    barometric_pa: TrackedQuantity
    wind_m_s: TrackedQuantity
    rh_fraction: TrackedQuantity
    snow_depth_m: TrackedQuantity
    method_id: str | None = None
    limitations: str | None = None

    def __post_init__(self):
        _check_metadata_label(self.station_id, "station_id")
        _check_metadata_label(self.source, "source")
        parsed = _parse_utc(self.utc)
        if not isinstance(self.observed_at, datetime) or self.observed_at.tzinfo != timezone.utc:
            raise ValueError("observed_at must be a timezone.utc datetime matching utc")
        if self.observed_at != parsed:
            raise ValueError("observed_at does not match utc string")
        if self.data_class not in (DataClass.REAL, DataClass.GENERATED):
            raise ValueError("weather data_class must be REAL or GENERATED")
        if self.data_class == DataClass.GENERATED:
            if not isinstance(self.method_id, str) or not self.method_id.strip():
                raise ValueError("GENERATED weather requires non-empty method_id string")
            if not isinstance(self.limitations, str) or not self.limitations.strip():
                raise ValueError("GENERATED weather requires non-empty limitations string")
            if HYPOTHETICAL_SENSITIVITY_TAG not in self.limitations:
                raise ValueError(
                    f"GENERATED weather limitations must include {HYPOTHETICAL_SENSITIVITY_TAG}"
                )
        for field_name, unit in (
            ("air_temp_c", "degC"),
            ("barometric_pa", "Pa"),
            ("wind_m_s", "m/s"),
            ("rh_fraction", "1"),
            ("snow_depth_m", "m"),
        ):
            qty = getattr(self, field_name)
            _check_quantity_unit(qty, unit, field_name)
            if qty.data_class != self.data_class:
                raise ValueError(f"{field_name} data_class mismatch with WeatherObservation")


@dataclass(frozen=True)
class WeatherSeries:
    """Deeply immutable sequence of external meteorological boundary observations."""

    station_id: str
    source: str
    data_class: DataClass
    observations: tuple[WeatherObservation, ...]
    limitations: str | None = None

    def __post_init__(self):
        _check_metadata_label(self.station_id, "station_id")
        _check_metadata_label(self.source, "source")
        if self.data_class not in (DataClass.REAL, DataClass.GENERATED):
            raise ValueError("weather series data_class must be REAL or GENERATED")
        if self.data_class == DataClass.GENERATED:
            if not isinstance(self.limitations, str) or HYPOTHETICAL_SENSITIVITY_TAG not in self.limitations:
                raise ValueError(
                    f"GENERATED WeatherSeries requires limitations containing {HYPOTHETICAL_SENSITIVITY_TAG}"
                )
        if not isinstance(self.observations, tuple):
            raise ValueError("observations must be an immutable tuple")
        if not self.observations:
            raise ValueError("WeatherSeries requires at least one observation")
        prev_t = None
        for obs in self.observations:
            if not isinstance(obs, WeatherObservation):
                raise ValueError("invalid WeatherObservation entry")
            if obs.station_id != self.station_id:
                raise ValueError("inconsistent station_id in WeatherSeries")
            if obs.source != self.source:
                raise ValueError("inconsistent source in WeatherSeries")
            if obs.data_class != self.data_class:
                raise ValueError("inconsistent data_class in WeatherSeries")
            if prev_t is not None and obs.observed_at <= prev_t:
                raise ValueError("WeatherSeries timestamps must be strictly increasing")
            prev_t = obs.observed_at
