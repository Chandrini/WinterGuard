"""Versioned, opt-in engineering parameters and identifiable local pressure-loss fit."""
from dataclasses import dataclass
from math import fsum, sqrt
from statistics import median

from .model import CHANNELS, identifier, number, digest

GROUPS = ('gas', 'pipe', 'thermal', 'soil', 'insulation', 'environment', 'hydraulic', 'condensate', 'equipment')


@dataclass(frozen=True)
class Parameter:
    group: str
    name: str
    value: float
    unit: str
    source: str
    provenance: str
    lower: float
    upper: float
    uncertainty: float | None
    status: str
    version: str

    def __post_init__(self):
        if (self.group not in GROUPS or not all(map(identifier, (self.name, self.source, self.version)))
                or not self.unit or not all(map(number, (self.lower, self.value, self.upper)))
                or not self.lower <= self.value <= self.upper
                or self.uncertainty is not None and (not number(self.uncertainty) or self.uncertainty < 0)):
            raise ValueError('parameter metadata or validity limits')
        expected = {'MEASURED': ('REAL',), 'ASSUMED': ('SIMULATED', 'GENERATED'),
                    'CALIBRATED': ('DERIVED',), 'REFERENCE': ('REAL', 'DERIVED')}
        if self.provenance not in expected.get(self.status, ()):
            raise ValueError('inconsistent parameter provenance')


@dataclass(frozen=True)
class ParameterSet:
    facility: str
    asset: str
    version: str
    parameters: tuple[Parameter, ...]

    def __post_init__(self):
        if (not all(map(identifier, (self.facility, self.asset, self.version)))
                or type(self.parameters) is not tuple or not 1 <= len(self.parameters) <= 64
                or len({p.name for p in self.parameters}) != len(self.parameters)):
            raise ValueError('unique versioned parameters required')

    def require(self, name, group, unit, scope):
        param = next((p for p in self.parameters if p.name == name), None)
        if (not param or param.group != group or param.unit != unit
                or (scope != 'LAB' and param.status == 'ASSUMED')):
            raise ValueError('parameter unavailable')
        return param.value


def metrics(samples):
    """Signed prediction minus observation in the common canonical unit."""
    if not samples:
        return {'status': 'UNAVAILABLE', 'n': 0, 'reason': 'no aligned pairs'}
    residuals = [p - y for p, y in samples]
    if not all(map(number, residuals)):
        raise ValueError('invalid residual')
    n = len(samples)
    return dict(status='COMPUTED', n=n, mae=fsum(map(abs, residuals)) / n,
                rmse=sqrt(fsum(r * r for r in residuals) / n), bias=fsum(residuals) / n,
                maximum_absolute=max(map(abs, residuals)), median=median(residuals),
                distribution=sorted(residuals))


def aligned(rows, independent, response, tolerance_s, scope):
    """Deterministic nearest unique time alignment, no interpolation or target reuse."""
    if not rows or len(rows) > 512 or scope not in ('LAB', 'FIELD'):
        raise ValueError('bounded study dataset required')
    if len({(r.facility, r.asset, r.stream) for r in rows}) != 1:
        raise ValueError('mixed scope')
    if any((r.provenance == 'REAL') != (scope == 'FIELD') for r in rows):
        raise ValueError('observational provenance mismatch')
    allowed = {independent, response}
    sensors = {k: {r.sensor for r in rows if r.kind == k} for k in allowed}
    if any(len(s) != 1 for s in sensors.values()):
        raise ValueError('one registered channel per variable required')
    selected = [r for r in rows if r.kind in allowed and r.validation.usable and r.calibration
                and (r.unit, r.basis) == (CHANNELS[r.kind].unit, CHANNELS[r.kind].basis)]
    remaining = {r.id: r for r in selected if r.kind == response}
    pairs = []
    for x in sorted((r for r in selected if r.kind == independent), key=lambda r: r.time):
        candidates = sorted((abs((y.time - x.time).total_seconds()), key) for key, y in remaining.items())
        if (not candidates or candidates[0][0] > tolerance_s
                or len(candidates) > 1 and candidates[0][0] == candidates[1][0]):
            continue
        pairs.append((x, remaining.pop(candidates[0][1])))
    unmatched = sorted({r.id for r in rows if r.kind in allowed} - {r.id for pair in pairs for r in pair})
    return pairs, unmatched


def _friction(rows, policy, scope):
    pairs, missing = aligned(rows, 'flow', 'pressure_drop', policy.sync_s, scope)
    if not pairs or any(q.value <= 0 or dp.value < 0 for q, dp in pairs):
        raise ValueError('aligned forward flow and nonnegative friction loss required')
    return pairs, missing


def _residuals(pairs, coefficient):
    timed = [dict(at=y.observed_at, input_at=q.observed_at, inputs=[q.id, y.id],
                  predicted=coefficient * q.value ** 2, observed=y.value,
                  error=coefficient * q.value ** 2 - y.value) for q, y in pairs]
    return dict(timed=timed, unit='Pa', metrics=metrics([(r['predicted'], r['observed']) for r in timed]))


def fit(rows, policy, scope, version, regime_ref):
    """Fit one empirical k in dp = k Q², never modify Phase 2 constants or a deployed set."""
    if not identifier(version) or not identifier(regime_ref) or not rows or rows[0].stream == 'live':
        raise ValueError('historical study scope and documented regime required')
    pairs, missing = _friction(rows, policy, scope)
    if len(pairs) < 3 or len({x.value for x, _ in pairs}) < 2:
        raise ValueError('insufficient independent excitation')
    denom = fsum(x.value ** 4 for x, _ in pairs)
    k = fsum(x.value ** 2 * y.value for x, y in pairs) / denom
    if not number(k) or k <= 0:
        raise ValueError('unidentifiable loss')
    residuals = _residuals(pairs, k)
    # Conditional regression standard error, not a measurement confidence interval.
    ss = fsum(p['error'] ** 2 for p in residuals['timed'])
    stderr = sqrt(ss / (len(pairs) - 1) / denom)
    q_values = [x.value for x, _ in pairs]
    return dict(method='fixed-regime-friction-v1', version=version, regime_ref=regime_ref,
                provenance='DERIVED' if scope == 'FIELD' else 'SIMULATED',
                facility=rows[0].facility, asset=rows[0].asset, dataset=rows[0].stream,
                coefficient=k, coefficient_unit='Pa/(m3/s)^2', range_m3_s=[min(q_values), max(q_values)],
                input_basis='dry_actual', uncertainty=stderr,
                assumptions='Positive flow; friction-only differential; same gas state, route and valve setting. '
                            'SE conditional on exact flow and independent equal-variance residuals.',
                policy=policy.source, synchronization_s=policy.sync_s,
                training_end=max(r.observed_at for r in rows), input_ids=sorted(r.id for r in rows),
                events=sorted({(r.sensor, r.event) for r in rows}), unmatched=missing,
                coverage='PARTIAL' if missing else 'ALIGNED', **residuals)


def predict(fitted, q, regime_ref, scope):
    if ((q.facility, q.asset, q.kind, q.basis, q.unit, regime_ref) !=
            (fitted['facility'], fitted['asset'], 'flow', 'dry_actual', 'm3/s', fitted['regime_ref'])
            or not q.validation.usable or (q.provenance == 'REAL') != (scope == 'FIELD')
            or fitted['provenance'] != ('DERIVED' if scope == 'FIELD' else 'SIMULATED')
            or not fitted['range_m3_s'][0] <= q.value <= fitted['range_m3_s'][1]):
        raise ValueError('outside supported calibration')
    return fitted['coefficient'] * q.value ** 2


def validate(fitted, rows, policy, scope, regime_ref):
    if (not rows or rows[0].stream in ('live', fitted['dataset'])
            or any(r.observed_at <= fitted['training_end'] for r in rows)
            or set(fitted['input_ids']).intersection(r.id for r in rows)
            or set(map(tuple, fitted['events'])).intersection((r.sensor, r.event) for r in rows)):
        raise ValueError('holdout must be later and disjoint')
    pairs, missing = _friction(rows, policy, scope)
    for x, _ in pairs:
        predict(fitted, x, regime_ref, scope)
    return dict(dataset=rows[0].stream, version=fitted['version'], calibration=digest(fitted),
                method=fitted['method'], asset=rows[0].asset, input_ids=sorted(r.id for r in rows),
                provenance=fitted['provenance'], unmatched=missing, coverage='PARTIAL' if missing else 'ALIGNED',
                independent_field_validation='NOT_VERIFIED',
                limitation='Time-separated holdout; verify source independence and operating regime externally.',
                **_residuals(pairs, fitted['coefficient']))


def compare(first, second):
    if (first['asset'], first['method'], first['input_ids']) != (second['asset'], second['method'], second['input_ids']):
        raise ValueError('same validation inputs and variable required')
    return {k: second['metrics'][k] - first['metrics'][k] for k in ('mae', 'rmse', 'bias', 'maximum_absolute')}
