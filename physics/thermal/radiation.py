"""Diffuse-gray long-wave exchange at a massless outer surface (SI)."""
from dataclasses import dataclass
from math import log, pi
from physics.network.geometry import number

SIGMA = 5.670374419e-8  # W m^-2 K^-4, CODATA


@dataclass(frozen=True)
class RadiationBoundary:
    emissivity: float
    sky_k: float
    surroundings_k: float
    sky_view: float
    insulation_m: float = 0.0
    insulation_k_w_mk: float = 0.04

    def __post_init__(self):
        if not (0 <= number(self.emissivity) <= 1 and 0 <= number(self.sky_view) <= 1):
            raise ValueError('emissivity and sky view must be in [0,1]')
        if min(number(self.sky_k), number(self.surroundings_k), number(self.insulation_k_w_mk)) <= 0:
            raise ValueError('positive radiant temperatures and insulation conductivity required')
        if number(self.insulation_m) < 0:
            raise ValueError('negative insulation thickness')

    def exchange(self, ts, area):
        if number(ts) <= 0 or number(area) < 0:
            raise ValueError('absolute surface temperature and nonnegative area required')
        return self.emissivity * SIGMA * area * (
            self.sky_view * (ts-self.sky_k)*(ts+self.sky_k)*(ts*ts+self.sky_k**2)
            + (1-self.sky_view)*(ts-self.surroundings_k)*(ts+self.surroundings_k)*(ts*ts+self.surroundings_k**2))

    def conductance(self, ts, od, wall_r, length, air, h):
        outer = od + 2*self.insulation_m
        area = pi*outer*length
        resistance = (wall_r + log(outer/od)/(2*pi*self.insulation_k_w_mk))/length
        factor = self.emissivity*SIGMA
        hs = self.sky_view*factor*(ts+self.sky_k)*(ts*ts+self.sky_k**2)
        hg = (1-self.sky_view)*factor*(ts+self.surroundings_k)*(ts*ts+self.surroundings_k**2)
        total = h + hs + hg
        sink = (h*air + hs*self.sky_k + hg*self.surroundings_k)/total
        return 1/(resistance + 1/(area*total)), sink, resistance, area
