"""Offline Phase 1 checks. No sensor inference, forecast or commands."""
import argparse
import json
from datetime import datetime
from math import log, pi
from pathlib import Path

from .facility import load, validate
from .geometry import number

# Same specimen throughout. Table 2 gives specific heat at 25 degrees C.
HDPE = {
    "source": "https://pmc.ncbi.nlm.nih.gov/articles/PMC9269369/",
    "locator": "Tables 1 and 2, DR-720 HDPE",
    "class": "literature", "use": "benchmark only", "uncertainty": None,
    "wall_rho_kg_m3": 0.958 * 1000, "wall_cp_j_kgk": 1.76 * 1000,
    "wall_k_w_mk": 0.54, "cp_test_c": 25,
}


def wall_benchmark(pipe):
    """Dry homogeneous cylindrical wall. No films, soil or insulation."""
    di, do = number(pipe['id_m']), number(pipe['od_m'])
    if not 0 < di < do:
        raise ValueError("diameters")
    k = HDPE['wall_k_w_mk']
    rho_cp = HDPE['wall_rho_kg_m3'] * HDPE['wall_cp_j_kgk']
    return dict(diffusivity_m2_s=k/rho_cp,
                radial_resistance_K_m_W=log(do/di)/(2*pi*k),
                heat_capacity_J_mK=pi*(do**2-di**2)*rho_cp/4)


def ground_flux_w_m2(shallow_c, deep_c, shallow_m, deep_m, conductivity):
    """Downward Fourier flux for a uniform layer with a linear temperature profile."""
    if not 0 <= number(shallow_m) < number(deep_m) or number(conductivity) <= 0:
        raise ValueError("layer boundaries or conductivity")
    if shallow_c is None or deep_c is None:
        return None
    if min(number(shallow_c), number(deep_c)) <= -273.15:
        raise ValueError("temperature")
    return conductivity*(shallow_c-deep_c)/(deep_m-shallow_m)


def exposed_loss_w_m2(surface_c, air_c, h_w_m2k):
    """Convective term only. Supply h independently, never infer it from air temperature."""
    if None in (surface_c, air_c, h_w_m2k):
        return None
    if min(number(surface_c), number(air_c)) <= -273.15 or number(h_w_m2k) <= 0:
        raise ValueError("temperature or convection coefficient")
    return h_w_m2k*(surface_c-air_c)


def submerged_m(bottom_m, top_m, level_m):
    """Vertical screen only, three elevations on the same datum."""
    length = number(top_m) - number(bottom_m)
    if length <= 0:
        raise ValueError("screen elevations")
    if level_m is None:
        return None
    return min(length, max(0, number(level_m)-bottom_m))


def storage_kg(initial, arrivals, gravity_out, pump_out, seconds):
    """Integrated constant measured mean rates, kg/s, for a single liquid store."""
    if number(seconds) <= 0:
        raise ValueError("interval")
    values = (initial, arrivals, gravity_out, pump_out)
    if any(number(x) < 0 for x in values if x is not None):
        raise ValueError("negative mass or rate")
    if None in values:
        return None
    final = initial + seconds*(arrivals-gravity_out-pump_out)
    if number(final) < 0:
        raise ValueError("discharge exceeds available mass")
    return final


# A record is one observation. Bounds are physical domain checks, not alerts.
UNITS = dict(air_c='degC', wind_m_s='m/s', pressure_pa='Pa',
             rh_fraction='1', snow_m='m', soil_c='degC',
             moisture_fraction='1', cover_m='m', level_m='m',
             pump_out_kg_s='kg/s', ground_k='W/(m K)', ground_cv='J/(m3 K)')


def observations(rows, pipes, wells, traps):
    """Validate provenance and index by asset, signal, depth and UTC time."""
    result = {}
    for row in rows:
        field, asset = row['field'], row['asset']
        if field not in UNITS or row['unit'] != UNITS[field]:
            raise ValueError("field or unit")
        eligible = wells if field == 'level_m' else traps if field == 'pump_out_kg_s' else pipes
        if asset not in eligible:
            raise ValueError("wrong asset")
        if row['class'] not in ('synthetic', 'measured', 'documented'):
            raise ValueError("no normals or estimated inputs")
        if not all(isinstance(row[k], str) and row[k].strip()
                   for k in ('source', 'locator', 'datum')):
            raise ValueError("missing provenance")
        t = datetime.strptime(row['utc'], '%Y-%m-%dT%H:%M:%SZ')
        depth = row.get('depth_m')
        if field in ('soil_c', 'moisture_fraction', 'ground_k', 'ground_cv'):
            if number(depth) < 0:
                raise ValueError("negative depth")
        elif depth is not None:
            raise ValueError("unexpected depth")
        key = asset, field, depth, t
        if key in result:
            raise ValueError("duplicate record")
        value, uncertainty = row['value'], row['uncertainty']
        if uncertainty is not None and number(uncertainty) < 0:
            raise ValueError("negative uncertainty")
        if row['quality'] not in ('valid', 'missing', 'suspect'):
            raise ValueError("quality")
        if (row['quality'] == 'missing') != (value is None):
            raise ValueError("missing values must be explicit")
        if value is not None:
            number(value)
            if field.endswith('_c') and value <= -273.15:
                raise ValueError("temperature")
            if field.endswith('_fraction') and not 0 <= value <= 1:
                raise ValueError("fraction")
            if field in ('cover_m', 'ground_k', 'ground_cv', 'pressure_pa') and value <= 0:
                raise ValueError("positive quantity required")
            if field in ('wind_m_s', 'snow_m', 'pump_out_kg_s') and value < 0:
                raise ValueError("negative magnitude")
        result[key] = row
    return result


def reference(path):
    """Keep dated documentary links out of the physical solver."""
    r = json.loads(Path(path).read_text(encoding='utf-8'))
    if r['use'] != 'private-reference-only':
        raise ValueError("reference scope")
    groups = []
    for g in r['networks']:
        if g['source'] not in r['sources'] or g['medium'] not in ('gas', 'liquid'):
            raise ValueError("unknown network source or medium")
        links = g['links']
        if not links or any(a == b or not a or not b for a, b in links):
            raise ValueError("invalid connection")
        if len({tuple(link) for link in links}) != len(links):
            raise ValueError("duplicate connection")
        groups.append((g['year'], g['medium'], len(links)))
    return groups


def review(f, rows=()):
    base = validate(f)
    pipes = {p['id']: p for p in f['pipes']}
    wells = {n['id'] for n in f['nodes'] if n['kind'] == 'well'}
    traps = {d['id'] for d in f['drains']}
    obs = observations(rows, pipes, wells, traps)
    outlets = f['liquid_outlets']
    if len(set(outlets)) != len(outlets) or set(outlets) & (
            set(pipes) | traps | {n['id'] for n in f['nodes']} | {s['id'] for s in f['sensors']}):
        raise ValueError("outlet ID collision")
    routes = {(d['pipe'], d['station_m']) for d in f['drains']}
    if len(routes) != len(traps):
        raise ValueError("ambiguous trap assignment")
    needs = {k: {'level_m'} for k in wells}
    needs.update({k: {'pump_out_kg_s'} for k in traps})
    for key, pipe in pipes.items():
        needs[key] = {'air_c', 'pressure_pa', 'wind_m_s', 'rh_fraction', 'snow_m'}
        if pipe['exposure'] == 'buried':
            needs[key].update(('soil_c', 'moisture_fraction', 'ground_k', 'ground_cv'))
            if pipe.get('cover_m') is None:
                needs[key].add('cover_m')
    # Inventory only. Presence does not establish freshness or suitability.
    for (asset, field, _, _), row in obs.items():
        if row['quality'] == 'valid':
            needs[asset].discard(field)
    return {
        'scope': 'synthetic facility, no physical forecast',
        'forecast_available': False,
        'missing_static': base['missing_properties'],
        'no_valid_record': {k: sorted(v) for k, v in sorted(needs.items()) if v},
        'unrouted_interior_lows': [(k, x) for k, g in base['geometry'].items()
                                   for x in g['low_stations_m'] if (k, x) not in routes],
        'literature_only': HDPE,
        'wall_benchmark': {k: wall_benchmark(p) for k, p in pipes.items()},
        'remaining': ['survey and grade verification', 'terminal drain survey',
                      'winter material curves', 'gas and thermal boundary histories',
                      'pump curves, sump storage and screen elevations', 'independent validation']
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--reference', type=Path)
    parser.add_argument('--observations', type=Path)
    args = parser.parse_args()
    rows = json.loads(args.observations.read_text(encoding='utf-8-sig')) if args.observations else []
    report = review(load(), rows)
    if args.reference:
        report['separate_document_groups_year_medium_links'] = reference(args.reference)
    print(json.dumps(report, indent=2, allow_nan=False))
