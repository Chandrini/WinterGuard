"""Separate analyzer observations, identified dry composition and independent test mixtures."""
from math import isclose
from physics.data import DataClass, MeasurementStatus, TrackedQuantity, UnavailableResult
from physics.network.partial import VerificationClaim as Claim, verify_matrix_evidence_binding
from .properties import GasComposition, validate_hansville_composition_evidence

FIELDS = {'CH4': 'ch4_fraction', 'CO2': 'co2_fraction', 'O2': 'o2_fraction', 'unidentified_balance': 'balance_gas_fraction'}


def raw_percentages(row):
    """The loader keeps the original percent text and its citation on the SI conversion."""
    result = {}
    for species, name in FIELDS.items():
        qty = getattr(row, name)
        if qty.status != MeasurementStatus.AVAILABLE or qty.raw_value is None:
            result[species] = UnavailableResult(subject=name, reason='Analyzer observation absent')
            continue
        result[species] = TrackedQuantity(value=float(qty.raw_value), unit=qty.raw_unit,
            raw_value=qty.raw_value, raw_unit=qty.raw_unit, citation=qty.citation,
            quality_flags=qty.quality_flags, data_class=DataClass.REAL)
    return result


def identified_dry_mix(facility, matrix, row):
    claims = (Claim.BALANCE_GAS_SPECIATION, Claim.DRY_WET_MOISTURE_BASIS, Claim.MOLECULAR_WEIGHT_BASIS)
    bound, error = verify_matrix_evidence_binding(matrix, facility, 'gas_mixture_thermophysical_properties', claims)
    if error is not None:
        return error
    if row not in facility.dataset.blowers or sum(b.port == row.port and b.quarter == row.quarter for b in facility.dataset.blowers) != 1:
        raise ValueError('blower record not bound to this dataset')
    if bound[Claim.DRY_WET_MOISTURE_BASIS].verified_basis['gas_basis'] != 'dry':
        return UnavailableResult(subject='blower gas composition', reason='Wet conversion needs a measured moisture fraction')
    measurements = raw_percentages(row)
    if any(isinstance(value, UnavailableResult) for value in measurements.values()):
        return UnavailableResult(subject='blower gas composition', reason='Incomplete analyzer record')
    frac = {s: q.value/100. for s, q in measurements.items()}
    for species, field in FIELDS.items():
        converted = getattr(row, field)
        if converted.raw_unit != '% vol' or not isclose(frac[species], converted.value, abs_tol=1e-12, rel_tol=0.):
            raise ValueError('Raw analyzer percent inconsistent with converted record')
    if any(not 0 <= x <= 1 for x in frac.values()) or not isclose(sum(frac.values()), 1., rel_tol=0., abs_tol=1e-10):
        raise ValueError('Analyzer percentages contradict percentage closure; no silent normalization')
    balance = frac.pop('unidentified_balance')
    spec = bound[Claim.BALANCE_GAS_SPECIATION].verified_basis['species']
    if isinstance(spec, tuple):
        if len(spec) != 1:
            return UnavailableResult(subject='blower gas composition', reason='Missing quantitative balance split')
        split = {spec[0]: 1.}
    else:
        split = dict(spec)
    if any(s in frac or s == 'H2O_trace' for s in split) or not isclose(sum(split.values()), 1., abs_tol=1e-10, rel_tol=0.):
        raise ValueError('Balance overlaps measured channels or lacks dry quantitative closure')
    for species, share in split.items():
        frac[species] = balance * share
    return validate_hansville_composition_evidence(facility, bound, frac, quarter=row.quarter, asset_id=row.port)


def independent_test_mix(fractions):
    """No analyzer substitution or automatic N2 remainder on this path."""
    comp = GasComposition(fractions, basis_label='dry', data_class=DataClass.SIMULATED)
    if not isclose(sum(comp.fractions.values()), 1., abs_tol=1e-10, rel_tol=0.):
        raise ValueError('All hypothetical components must be specified and sum to unity')
    return comp
