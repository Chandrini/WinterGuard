"""Canonical single-channel sensor registrations and immutable measurements.

Configuration is operator-supplied through a trusted composition root, not HTTP.
Thresholds and timing below are never inferred from unlabelled observations.
"""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
import math
import re
from types import MappingProxyType

from backend.store import parse_utc, utc_text
from physics.data.units import INH2O_4C_TO_PA, US_GALLONS_TO_M3


def identifier(value):
    return type(value) is str and re.fullmatch('[a-zA-Z0-9_-]{1,64}', value) is not None


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def moment(text):
    if not isinstance(text, str) or len(text) != 20:
        raise ValueError('UTC_SECONDS_REQUIRED')
    try:
        parsed = parse_utc(text)
    except ValueError:
        raise ValueError('UTC_SECONDS_REQUIRED') from None
    if utc_text(parsed) != text:
        raise ValueError('UTC_SECONDS_REQUIRED')
    return parsed


def digest(data):
    raw = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class Channel:
    unit: str
    basis: str
    factors: dict
    domain: str

    def normalize(self, value, unit):
        if unit not in self.factors:
            raise ValueError('INVALID_UNIT')
        factor, zero = self.factors[unit]
        result = (value - zero) * factor
        if self.unit == 'K' and unit != 'K':
            result += 273.15
        if math.isfinite(result) and abs(result) > 1e30:
            raise ValueError('NUMERIC_CAPACITY')
        if (not math.isfinite(result) or (self.domain == 'positive' and result <= 0)
                or (self.domain == 'binary' and result not in (0., 1.))
                or (self.domain == 'nonnegative' and result < 0)
                or (self.domain == 'fraction' and not 0 <= result <= 1)):
            raise ValueError('IMPLAUSIBLE')
        return result


def channel(unit, basis, domain, **conversions):
    factors = {unit: (1., 0.), **conversions}
    return Channel(unit, basis, MappingProxyType(factors), domain)


# No SCFM-to-actual conversion, nitrogen balance, gauge offset or liquid datum inference.
CHANNELS = MappingProxyType({
    'flow': channel('m3/s', 'dry_actual', 'signed', **{'m3/h': (1 / 3600, 0)}),
    'standard_flow': channel('SCFM', 'standard_unconfirmed', 'signed'),
    'blower_state': channel('binary', 'running_feedback', 'binary'),
    'gas_mass_flow': channel('kg/s', 'wet_inlet', 'signed'),
    **{name: channel('fraction', 'dry_mole', 'fraction', **{'%': (.01, 0)})
       for name in ('methane', 'carbon_dioxide', 'oxygen')},
    'pressure': channel('Pa', 'gauge_local', 'signed', kPa=(1000, 0), inH2O_4C=(INH2O_4C_TO_PA, 0)),
    'pressure_drop': channel('Pa', 'friction_drop', 'signed', kPa=(1000, 0)),
    'absolute_pressure': channel('Pa', 'absolute', 'positive', kPa=(1000, 0)),
    'atmosphere': channel('Pa', 'local_station', 'positive', hPa=(100, 0), kPa=(1000, 0)),
    **{name: channel('K', basis, 'positive', degC=(1, 0), degF=(5 / 9, 32))
       for name, basis in [('temperature', 'gas'), ('wall', 'pipe_wall'), ('pool_temperature', 'liquid'),
                           ('weather', 'air'), ('soil', 'burial_depth')]},
    'level': channel('m', 'condensate_invert', 'nonnegative', mm=(.001, 0)),
    'volume': channel('m3', 'condensate', 'nonnegative', L=(.001, 0), USgal=(US_GALLONS_TO_M3, 0)),
    'liquid_mass': channel('kg', 'condensate', 'nonnegative'),
    'ice_mass': channel('kg', 'retained_ice', 'nonnegative'),
    'humidity': channel('fraction', 'relative_air', 'fraction', **{'%': (.01, 0)}),
    'gas_humidity': channel('fraction', 'relative_gas', 'fraction', **{'%': (.01, 0)}),
    'wind': channel('m/s', 'speed', 'nonnegative', **{'km/h': (1 / 3.6, 0)}),
})


@dataclass(frozen=True)
class Calibration:
    reference: str
    valid_from: str
    expires: str
    uncertainty_si: float | None = None

    def __post_init__(self):
        if not identifier(self.reference) or moment(self.valid_from) >= moment(self.expires):
            raise ValueError('invalid calibration interval')
        if self.uncertainty_si is not None and (not number(self.uncertainty_si) or self.uncertainty_si < 0):
            raise ValueError('invalid uncertainty')


@dataclass(frozen=True)
class Sensor:
    id: str
    asset: str
    kind: str
    provider: str
    publisher: str
    provenance: str
    source: str
    calibration: Calibration | None
    freshness_s: int
    policy_ref: str
    low: float | None = None
    high: float | None = None
    envelope: tuple[float, float] | None = None

    def __post_init__(self):
        if not all(map(identifier, (self.id, self.asset, self.provider, self.publisher, self.source, self.policy_ref))):
            raise ValueError('invalid registration reference')
        if self.kind not in CHANNELS or self.provenance not in ('REAL', 'GENERATED', 'SIMULATED'):
            raise ValueError('invalid channel or source class')
        if type(self.freshness_s) is not int or self.freshness_s <= 0:
            raise ValueError('explicit freshness policy required')
        if self.calibration is not None and not isinstance(self.calibration, Calibration):
            raise ValueError('calibration record required')
        if any(x is not None and not number(x) for x in (self.low, self.high)):
            raise ValueError('invalid operating limits')
        if self.low is not None and self.high is not None and self.low >= self.high:
            raise ValueError('empty operating interval')
        if self.envelope is not None:
            if (type(self.envelope) is not tuple or len(self.envelope) != 2
                    or not all(map(number, self.envelope)) or self.envelope[0] >= self.envelope[1]):
                raise ValueError('invalid instrument envelope')


@dataclass(frozen=True)
class Sector:
    id: str
    department: str


@dataclass(frozen=True)
class Policy:
    source: str
    sync_s: int
    drift_s: int
    hold_s: int | None = None
    max_gap_s: int | None = None
    # Explicit multi-channel recovery profile. No default site thresholds.
    recovery: tuple[str, ...] = ()

    def __post_init__(self):
        if not identifier(self.source) or any(type(x) is not int or x < 0 for x in (self.sync_s, self.drift_s)):
            raise ValueError('missing clock policy')
        if self.recovery and (not isinstance(self.recovery, tuple) or len(set(self.recovery)) < 2
                              or not set(self.recovery) <= CHANNELS.keys()
                              or any(type(x) is not int or x <= 0 for x in (self.hold_s, self.max_gap_s))
                              or self.max_gap_s > self.hold_s or self.sync_s > self.max_gap_s):
            raise ValueError('incomplete recovery policy')


@dataclass(frozen=True)
class Facility:
    id: str
    scope: str
    sectors: tuple[Sector, ...]
    members: tuple[str, ...]
    policy: Policy

    def __post_init__(self):
        if not identifier(self.id) or self.scope not in ('FIELD', 'LAB', 'ARCHIVE'):
            raise ValueError('facility identity required')
        if not isinstance(self.sectors, tuple) or len({s.id for s in self.sectors}) != len(self.sectors):
            raise ValueError('unique sectors required')
        if any(not identifier(s.id) or not identifier(s.department) for s in self.sectors):
            raise ValueError('invalid sector')
        if not isinstance(self.members, tuple) or not self.members or not all(map(identifier, self.members)):
            raise ValueError('explicit facility membership required')


@dataclass(frozen=True)
class Validation:
    quality: str
    flags: tuple[str, ...]
    usable: bool


@dataclass(frozen=True)
class Measurement:
    id: str
    facility: str
    sector: str
    asset: str
    sensor: str
    event: str
    stream: str
    kind: str
    observed_at: str
    ingested_at: str
    raw: float | None
    raw_unit: str
    reported_basis: str
    reported_quality: str
    value: float | None
    unit: str
    basis: str
    provider: str
    source: str
    provenance: str
    calibration: Calibration | None
    adapter: str
    validation: Validation
    version: int
    replaces: str | None
    method: str
    payload_sha256: str
    value_provenance: str
    normalized_from: str
    policy_ref: str

    @property
    def time(self) -> datetime:
        return moment(self.observed_at)

    def stale(self, sensor, now):
        return not 0 <= (now - self.time).total_seconds() <= sensor.freshness_s


def derived(name, value, unit, method, inputs):
    if not inputs or not number(value) or not method or not all(x.validation.usable for x in inputs):
        raise ValueError('unusable inputs')
    if len({(x.facility, x.asset, x.stream) for x in inputs}) != 1:
        raise ValueError('mixed evidence scope')
    provenance = 'DERIVED' if all(x.provenance == 'REAL' for x in inputs) else 'SIMULATED'
    return dict(kind=name, value=value, unit=unit, method=method,
                provenance=provenance, inputs=[x.id for x in inputs])
