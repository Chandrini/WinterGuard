"""One mixed liquid-film cell per monotone reach; ice is immobile until melted.

Synthetic closures only. The drainage law is the laminar, no-slip, free-surface
plane-film solution for a strip on a slope. No wind shear, waves, slugs or salt.
"""
from dataclasses import dataclass
from math import hypot, pi
from physics.network.geometry import number
from physics.network.rejections import PhysicalStateRejected
from physics.thermal.model import (solve_pool_enthalpy_implicit, FREEZING_POINT_K as TF,
    FUSION_LATENT_J_KG as LF, LIQUID_WATER_CP_J_KG_K as CP, SOLID_ICE_CP_J_KG_K as CI)


@dataclass(frozen=True)
class FilmBoundary:
    # Explicit hypothetical wetted strip, effective contact h and thermal time.
    width_m: float
    contact_h_w_m2k: float
    relaxation_s: float
    viscosity_pa_s: float = 0.00179

    def __post_init__(self):
        for v in vars(self).values():
            if number(v) <= 0:
                raise ValueError('positive film closure inputs required')


# Regression fixture only; never used to complete a PartialFacility or field survey.
SYNTHETIC_FILM = FilmBoundary(0.05, 15., 180.)


@dataclass(frozen=True)
class FilmStep:
    mobile_kg: float
    attached_ice_kg: float
    drained_kg: float
    temperature_k: float
    stored_j: float
    initial_j: float
    incoming_j: float
    discharged_j: float
    wall_heat_w: float
    contact_ua_w_k: float
    undrained_mass_kg: float
    residence_s: float | None
    flow_area_m2: float
    hydraulic_diameter_m: float
    length_m: float


def advance_film(pipe, boundary, *, liquid, ice, initial_j, condensate, arrival_k, wall_k, dt):
    pts = pipe['profile_m']
    if len(pts) < 2:
        raise PhysicalStateRejected('MISSING_FILM_PROFILE', 'Need an inclined profile')
    rises = [b[1]-a[1] for a, b in zip(pts, pts[1:])]
    if not (all(z > 0 for z in rises) or all(z < 0 for z in rises)):
        raise PhysicalStateRejected('NO_GRAVITY_FILM_ROUTE', 'Horizontal or reversing profile needs a separate routing model')
    length = sum(hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(pts, pts[1:]))
    slope = abs(pts[-1][1]-pts[0][1])/length
    width = boundary.width_m
    d = pipe['id_m']
    if width > pi*d or min(number(v) for v in (liquid, ice, condensate)) < 0 or number(dt) <= 0:
        raise ValueError('invalid wetted strip or film inventory')
    if number(arrival_k) < TF or number(wall_k) <= 0:
        raise ValueError('entering film must be liquid; positive wall temperature required')
    mass = liquid + ice + condensate
    hin = condensate * (LF + CP*(arrival_k-TF))
    ua = min(boundary.contact_h_w_m2k * width * length, mass * CP / boundary.relaxation_s)
    temp, _, liquid_star, ice_end, q = solve_pool_enthalpy_implicit(mass, initial_j+hin, wall_k, ua, dt)
    # Q = rho*b*g*sin(theta)*delta^3/(3*mu) in m^3/s. Backward Euler:
    # M_liq + dt*K*M_liq^3 = liquid_star; exporting at the common end T
    # makes this also an implicit enthalpy balance, including fusion heat.
    rho = 1000.0
    k = 9.80665 * slope / (3 * boundary.viscosity_pa_s * rho * width**2 * length**3)
    lo, hi = 0.0, liquid_star
    for _ in range(55):
        mid = (lo+hi)/2
        if mid + dt*k*mid**3 < liquid_star:
            lo = mid
        else:
            hi = mid
    mobile = (lo+hi)/2
    drain = liquid_star-mobile
    if 4*(drain/dt)/(width*boundary.viscosity_pa_s) > 1000:
        raise PhysicalStateRejected('FILM_REGIME_UNSUPPORTED', 'Film Reynolds number exceeds synthetic laminar envelope')
    liquid_h = LF + CP*max(0.,temp-TF)
    h_out = drain*liquid_h
    h_end = mobile*liquid_h + ice_end*CI*min(0.,temp-TF)
    occupied = (mobile/rho + ice_end/917.)/length
    area = pi*d*d/4 - occupied
    if area <= 0 or occupied/width > d/10:
        raise PhysicalStateRejected('THIN_FILM_LIMIT', 'Inventory exceeds thin-strip geometry envelope')
    # Equivalent full-length area loss, unchanged leading-order wetted perimeter.
    return FilmStep(mobile, ice_end, drain, temp, h_end, initial_j, hin, h_out, q, ua, mass,
                    1/(k*mobile**2) if mobile > 0 else None, area, 4*area/(pi*d), length)
