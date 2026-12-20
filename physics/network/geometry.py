"""SI geometry for straight reaches between surveyed profile stations."""
from math import asin, sin, fsum, hypot, isfinite, pi, sqrt


def number(x):
    if type(x) not in (float, int) or not isfinite(x):
        raise ValueError("expected finite SI number")
    return x


def absolute_pa(gauge_pa, atmosphere_pa):
    p = number(gauge_pa) + number(atmosphere_pa)
    if atmosphere_pa <= 0 or p <= 0:
        raise ValueError("invalid absolute pressure")
    return number(p)


def liquid_area_m2(diameter_m, depth_m):
    """Horizontal circular segment only. No inferred ice geometry."""
    r = number(diameter_m) / 2
    h = number(depth_m)
    if r <= 0 or not 0 <= h <= diameter_m:
        raise ValueError("invalid diameter or depth")
    if h > r:
        return pi*r*r - liquid_area_m2(diameter_m, diameter_m-h)
    angle = 4*asin(sqrt(h/(2*r)))
    # Avoid loss of significance in angle - sin(angle) near zero.
    if angle < 0.01:
        return r*r*angle**3/12*(1-angle**2/20+angle**4/840)
    return r*r*(angle-sin(angle))/2


def geometry(pipe):
    d = number(pipe['id_m'])
    outer = number(pipe['od_m'])
    if not 0 < d < outer:
        raise ValueError("require 0 < inside diameter < outside diameter")
    pts = pipe['profile_m']
    if not isinstance(pts, list) or len(pts) < 2 or pts[0][0] != 0:
        raise ValueError("profile starts at horizontal station zero")
    runs, grades = [], []
    for (x, z), (xx, zz) in zip(pts, pts[1:]):
        dx = number(xx) - number(x)
        dz = number(zz) - number(z)
        if dx <= 0:
            raise ValueError("horizontal stations must increase")
        runs.append(hypot(dx, dz))
        grades.append(dz/dx)
    length = fsum(runs)
    area = pi*d*d/4
    lows = [pts[i][0] for i in range(1, len(pts)-1)
            if grades[i-1] < 0 < grades[i]]
    return dict(length_m=length, area_m2=area, volume_m3=area*length,
                wall_m=(outer-d)/2, grades=grades, low_stations_m=lows)
