// Port of methane_frost_thermal.py / methane_frost_heating.py.
// Screening model for above-ground pipe. NOT validated against measurements.
const R = 8.314, P = 97000, CP_DRY = 35.6, M_DRY = 0.0284, L_VAP = 45000, L_SUB = 51000;
const K_GAS = 0.025, MU = 1.3e-5, PR = 0.75;

const pSat = (t) => (t >= 0 ? 610.94 * Math.exp((17.625 * t) / (t + 243.04)) : 611.21 * Math.exp((22.587 * t) / (t + 273.86)));
const y = (t) => { const ps = pSat(t); return ps / (P - ps); };
export const molFlow = (scfm) => (101325 * scfm * 4.719e-4) / (R * (15 + 273.15));

export function makePipe({ od = 0.2191, ins = 0, wind = 3, kIns = 0.035 } = {}) {
  const wall = od * (0.0129 / 0.2191), kWall = 0.42;
  return { od, wall, kWall, ins, kIns, wind, di: od - 2 * wall };
}

function hInside(n, di) {
  const re = (4 * n * M_DRY) / (Math.PI * di * MU);
  if (re < 2300) return (3.66 * K_GAS) / di;
  const f = (0.79 * Math.log(re) - 1.64) ** -2;
  const nu = ((f / 8) * (re - 1000) * PR) / (1 + 12.7 * (f / 8) ** 0.5 * (PR ** (2 / 3) - 1));
  return (nu * K_GAS) / di;
}

function hWind(d, v) {
  const re = (Math.max(v, 0.1) * d) / 1.2e-5;
  const nu = 0.3 + ((0.62 * re ** 0.5 * 0.72 ** (1 / 3)) / (1 + (0.4 / 0.72) ** (2 / 3)) ** 0.25)
    * (1 + (re / 282000) ** 0.625) ** 0.8;
  return (nu * 0.023) / d;
}

/** Resistances (K m/W) from gas to heater (rIn) and heater to air (rOut). */
export function resistances(p, n) {
  const rWall = Math.log(p.od / p.di) / (2 * Math.PI * p.kWall);
  const dOuter = p.od + 2 * p.ins;
  const rIns = p.ins > 0 ? Math.log(dOuter / p.od) / (2 * Math.PI * p.kIns) : 0;
  const rOut = rIns + 1 / (hWind(dOuter, p.wind) * Math.PI * dOuter);
  return { rIn: 1 / (hInside(n, p.di) * Math.PI * p.di) + rWall, rOut };
}

/** Flowing gas: outlet gas temperature and coldest wall temperature. */
export function flowing(p, scfm, tIn, tAir, length, qh = 0, dx = 0.5) {
  const n = molFlow(scfm), { rIn, rOut } = resistances(p, n);
  const tEq = tAir + qh * rOut;
  let t = tIn, x = 0, wallMin = Infinity;
  while (x < length - 1e-9) {
    const dydt = (y(t + 0.05) - y(t - 0.05)) / 0.1;
    const cp = CP_DRY + (t > 0 ? L_VAP : L_SUB) * dydt;
    t = tEq + (t - tEq) * Math.exp(-dx / ((rIn + rOut) * n * cp));
    const tw = (t * rOut + tAir * rIn + qh * rIn * rOut) / (rIn + rOut);
    wallMin = Math.min(wallMin, tw);
    x += dx;
  }
  return { tOut: t, wallMin };
}

/** Wall temperature and condensing water (g/h per metre) in equal slices along a flowing pipe. */
export function profile(p, scfm, tIn, tAir, length, qh = 0, bins = 24) {
  const n = molFlow(scfm), { rIn, rOut } = resistances(p, n);
  const tEq = tAir + qh * rOut, per = Math.ceil(length / bins), dx = length / (bins * per);
  const wall = [], water = [];
  let t = tIn;
  for (let b = 0; b < bins; b++) {
    let mol = 0;
    for (let k = 0; k < per; k++) {
      const cp = CP_DRY + (t > 0 ? L_VAP : L_SUB) * ((y(t + 0.05) - y(t - 0.05)) / 0.1);
      const next = tEq + (t - tEq) * Math.exp(-dx / ((rIn + rOut) * n * cp));
      mol += n * Math.max(0, y(t) - y(next));
      t = next;
    }
    wall.push((t * rOut + tAir * rIn + qh * rIn * rOut) / (rIn + rOut));
    water.push((mol * 18.015 * 3600) / (per * dx));
  }
  return { wall, water };
}

/** No gas flow: steady wall temperature with only the heater. */
export const stillWall = (p, tAir, qh = 0) => tAir + qh * resistances(p, molFlow(100)).rOut;

/** Minutes until a pipe wall with no flow cools from t0 to 0 C (ignores water's latent heat). */
export function minutesToZero(p, t0, tAir) {
  if (tAir >= 0) return null;
  if (t0 <= 0) return 0;
  const cWall = 950 * 1900 * Math.PI * (p.od - p.wall) * p.wall;
  const tau = cWall * resistances(p, molFlow(100)).rOut;
  return (tau * Math.log((t0 - tAir) / -tAir)) / 60;
}
