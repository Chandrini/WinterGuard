"""Local isothermal dry-air column. Datum elevations must share the profile coordinate system."""
from math import exp, isclose
from physics.network.geometry import number
from physics.data import UnavailableResult


def local_air_pressure(z_m, *, reference_z_m, reference_pa, air_temp_k, measured_pa=None):
    """Return station pressure (never altimeter/sea-level-reduced pressure), or missing evidence.

    A contemporaneous measurement at the node takes precedence. A specified column
    is a local estimate only; reject differences > 1 km or air outside 200..330 K.
    """
    if measured_pa is not None:
        if number(measured_pa) <= 0:
            raise ValueError('nonpositive station pressure')
        return float(measured_pa)
    if any(x is None for x in (z_m, reference_z_m, reference_pa, air_temp_k)):
        return UnavailableResult(subject='local atmospheric reference', reason='missing node/datum elevation, pressure or column temperature')
    dz = number(z_m) - number(reference_z_m)
    if abs(dz) > 1000 or not 200 <= number(air_temp_k) <= 330 or number(reference_pa) <= 0:
        raise ValueError('outside supported local isothermal air column')
    return reference_pa * exp(-9.80665 * dz / (287.05 * air_temp_k))


def node_atmospheres(facility, air_temp_k, datum_pa, *, datum_node='blower', station_pressures=None):
    """Use actual fixture profile endpoints, not hard-coded well elevations."""
    elevations = {}
    for p in facility.raw_facility['pipes']:
        for node, point in ((p['start'], p['profile_m'][0]), (p['end'], p['profile_m'][-1])):
            z = number(point[1])
            if node in elevations and not isclose(z, elevations[node], abs_tol=1e-8, rel_tol=0.):
                raise ValueError(f'inconsistent profile elevations at {node}')
            elevations[node] = z
    readings = station_pressures or {}
    anch = readings.get(datum_node, datum_pa)
    return {n['id']: local_air_pressure(elevations.get(n['id']), reference_z_m=elevations.get(datum_node),
            reference_pa=anch, air_temp_k=air_temp_k, measured_pa=readings.get(n['id']))
            for n in facility.raw_facility['nodes']}
