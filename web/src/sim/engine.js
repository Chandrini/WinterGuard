// The dummy landfill: four branch pipes (A-D) feeding a header that runs to the flare.
import { makePipe, flowing, profile, stillWall, minutesToZero } from "./physics.js";

export const SAFE_C = 2;
export const HEAT_STEPS = [0, 5, 10, 15, 20, 25, 30, 40, 50, 60, 80, 100, 120, 160, 200, 240]; // heater W per metre
const BRANCHES = ["A", "B", "C", "D"];

export const DEFAULTS = {
  site: "Demo landfill", place: "", tAir: -20, wind: 3, diameterIn: 8, insMm: 25,
  branchLen: 100, headerLen: 100, flow: 200, tGas: 30,
};

const OD = { 4: 0.1143, 6: 0.1683, 8: 0.2191, 10: 0.273, 12: 0.3239 };

function pipes(i) {
  const common = { ins: i.insMm / 1000, wind: i.wind };
  return {
    branch: makePipe({ od: OD[i.diameterIn], ...common }),
    header: makePipe({ od: Math.max(0.3239, OD[i.diameterIn]), ...common }),
  };
}

function solveSection(pipe, i, scfm, tIn, length, heat) {
  if (scfm <= 0) return { wall: stillWall(pipe, i.tAir, heat), tOut: i.tAir };
  const r = flowing(pipe, scfm, tIn, i.tAir, length, heat, 1);
  return { wall: r.wallMin, tOut: r.tOut };
}

/** Smallest heater step that keeps the coldest wall at or above SAFE_C. */
function chooseHeat(pipe, i, scfm, tIn, length) {
  for (const q of HEAT_STEPS) if (solveSection(pipe, i, scfm, tIn, length, q).wall >= SAFE_C) return q;
  return HEAT_STEPS.at(-1);
}

/**
 * Solve the whole network.
 * auto: heaters chosen by the system. o.flow / o.heat override a section. o.blocked stops gas in H2.
 */
export function solve(i, { auto = false, flow = {}, heat = {} , blocked = false } = {}) {
  const P = pipes(i), out = {};
  const each = i.flow / 4;
  const add = (id, kind, scfm, tIn, length) => {
    const pipe = P[kind];
    const q = heat[id] ?? (auto ? chooseHeat(pipe, i, scfm, tIn, length) : 0);
    out[id] = { id, kind, pipe, flow: scfm, tIn, length, heat: q, ...solveSection(pipe, i, scfm, tIn, length, q) };
    return out[id];
  };
  BRANCHES.forEach((id, k) => {
    const stopped = blocked && k < 2; // A and B sit behind the blockage
    add(id, "branch", stopped ? 0 : flow[id] ?? each, i.tGas, i.branchLen);
  });
  let q = 0, t = i.tGas;
  BRANCHES.forEach((id, k) => {
    const b = out[id];
    const inFlow = blocked && k < 2 ? 0 : q + b.flow;
    const inT = inFlow > 0 ? ((q > 0 ? q * t : 0) + b.flow * b.tOut) / inFlow : i.tAir;
    const h = add(`H${k + 1}`, "header", inFlow, inT, i.headerLen);
    q = h.flow; t = h.tOut;
  });
  return out;
}

export const heatingKw = (net) => Object.values(net).reduce((s, x) => s + (x.heat * x.length) / 1000, 0);

const rng = (seed) => () => {
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};

/** Sensor lost: sample the uncertain inputs and report the spread of wall temperature. */
function uncertain(i, heat, n = 200) {
  const r = rng(7), u = (a, b) => a + (b - a) * r(), walls = [];
  for (let k = 0; k < n; k++) {
    const pipe = makePipe({ od: OD[i.diameterIn], ins: i.insMm / 1000, wind: i.wind * u(0.7, 1.5), kIns: 0.035 * u(1, 1.6) });
    walls.push(flowing(pipe, (i.flow / 4) * u(0.7, 1.2), i.tGas + u(-5, 5), i.tAir + u(-2, 2), i.branchLen, heat, 2).wallMin);
  }
  walls.sort((a, b) => a - b);
  return { low: walls[Math.floor(n * 0.05)], high: walls[Math.floor(n * 0.95)], cold: walls.filter((w) => w < SAFE_C).length / n };
}

const c = (v) => `${v.toFixed(1)} °C`;

export const BINS = 24;
/** Where water collects in each section, as a fraction of its length (demo layout choice). */
export const LOW_POINT = { branch: 0.65, header: 0.85 };

const CASES = (() => {
  const r = rng(11), u = (a, b) => a + (b - a) * r();
  return Array.from({ length: 40 }, () => ({ wind: u(0.7, 1.5), kIns: u(1, 1.6), flow: u(0.7, 1.2), gas: u(-5, 5), air: u(-2, 2) }));
})();

/**
 * Adds what the 3D view draws along each pipe: wall temperature, condensing water,
 * and the share of 40 sampled weather and flow cases in which each slice is at or below 0 °C.
 */
function mapCondensate(i, net) {
  for (const s of Object.values(net)) {
    const low = Math.floor(LOW_POINT[s.kind] * BINS);
    if (s.flow <= 0) {
      s.temps = Array(BINS).fill(s.wall);
      s.water = Array(BINS).fill(0);
      s.freeze = Array(BINS).fill(s.wall <= 0 ? 1 : 0);
      s.pool = 0;
      continue;
    }
    const { wall, water } = profile(s.pipe, s.flow, s.tIn, i.tAir, s.length, s.heat, BINS);
    const frozen = Array(BINS).fill(0);
    for (const c of CASES) {
      const pipe = makePipe({ od: s.pipe.od, ins: s.pipe.ins, wind: s.pipe.wind * c.wind, kIns: 0.035 * c.kIns });
      profile(pipe, s.flow * c.flow, s.tIn + c.gas, i.tAir + c.air, s.length, s.heat, BINS)
        .wall.forEach((t, b) => { if (t <= 0) frozen[b]++; });
    }
    s.temps = wall;
    s.water = water;
    s.freeze = frozen.map((n) => n / CASES.length);
    s.pool = water.slice(0, low + 1).reduce((a, w) => a + (w * s.length) / BINS, 0);
  }
}

/** Everything the screen needs. step: "problem" or "response". The pipes stay empty until pumpOn. */
export function scenario(i, feature, step, pumpOn = true) {
  if (!pumpOn) {
    const net = solve(i, { flow: { A: 0, B: 0, C: 0, D: 0 } });
    mapCondensate(i, net);
    const text = feature
      ? "Turn on the pump to run this feature."
      : "The pipes are empty. Turn on the pump to start the gas and leachate flow.";
    return { net, marks: {}, text, warning: "" };
  }
  const result = respond(i, feature, step);
  mapCondensate(i, result.net);
  return result;
}

function respond(i, feature, step) {
  const marks = {};
  let warning = "";
  const done = (net, text, extra = {}) => ({ net, marks, text, warning, ...extra });
  const fixed = step === "response";

  if (!feature) {
    const net = solve(i);
    const risk = Object.values(net).filter((x) => x.wall < SAFE_C).map((x) => x.id);
    return done(net, risk.length
      ? `Heaters are off. ${risk.length} of 8 sections are below ${SAFE_C} °C. Switch on a feature to see how the system handles trouble.`
      : "Heaters are off and every section is still warm enough. Try a colder day or less insulation.");
  }

  const plan = solve(i, { auto: true });
  const weak = Object.values(plan).filter((x) => x.wall < SAFE_C).map((x) => x.id);
  if (weak.length) warning = `Full heater power cannot keep ${weak.join(", ")} above ${SAFE_C} °C. Add insulation in the setup.`;

  if (feature === "adaptive") {
    const broken = solve(i, { auto: true, heat: { C: 0 } });
    marks.C = { heaterBroken: true };
    if (plan.C.heat === 0) return done(broken, "Pipe C did not need its heater today, so losing it changes nothing. Try a colder day.");
    if (!fixed) return done(broken, `The heater on pipe C has failed. Its coldest point fell from ${c(plan.C.wall)} to ${c(broken.C.wall)}.`);
    for (const boost of [1.5, 2, 3]) {
      const net = solve(i, { auto: true, heat: { C: 0 }, flow: { C: (i.flow / 4) * boost } });
      if (net.C.wall >= SAFE_C) {
        marks.C.boost = true;
        return done(net, `Plan B: open valve C to pull ${boost}× more warm gas. The coldest point is now ${c(net.C.wall)}. On a real site, check oxygen levels after doing this.`);
      }
    }
    marks.C.crew = true;
    return done(broken, "More gas flow is not enough to save pipe C. The system sends a crew to repair the heater.");
  }

  if (feature === "sensor") {
    marks.C = { sensorDead: true };
    if (!fixed) {
      marks.C.reading = "no reading";
      return done(plan, "The temperature sensor on pipe C has stopped reporting. The system cannot see whether it is freezing.");
    }
    let q = plan.C.heat, u = uncertain(i, q);
    for (const s of HEAT_STEPS.filter((s) => s > plan.C.heat)) {
      if (u.cold <= 0.05) break;
      q = s; u = uncertain(i, q);
    }
    const net = solve(i, { auto: true, heat: { C: q } });
    marks.C.reading = `est. ${u.low.toFixed(0)} to ${u.high.toFixed(0)} °C`;
    return done(net, `Physics estimates pipe C between ${c(u.low)} and ${c(u.high)}. It sets ${q} W/m (${plan.C.heat} W/m with a working sensor), leaving a ${Math.round(u.cold * 100)}% chance of going below ${SAFE_C} °C.${u.cold > 0.05 ? " That is too high, so it also raises an alert." : ""}`);
  }

  if (feature === "cascade") {
    const still = solve(i, { auto: false, blocked: true, heat: { C: plan.C.heat, D: plan.D.heat, H3: plan.H3.heat, H4: plan.H4.heat } });
    const stopped = ["A", "B", "H1", "H2"];
    const order = stopped
      .map((id) => ({ id, min: minutesToZero(plan[id].pipe, plan[id].wall, i.tAir) }))
      .filter((x) => x.min !== null)
      .sort((a, b) => a.min - b.min);
    stopped.forEach((id) => { marks[id] = { noFlow: true }; });
    marks.H2.plug = true;
    if (!order.length) return done(still, "Ice cannot form at this air temperature, so the blockage does not spread. Try a colder day.");
    if (!fixed) {
      order.forEach((x, k) => { marks[x.id].badge = `${k + 1}: ${Math.max(1, Math.round(x.min))} min`; });
      return done(still, `One ice plug in the header stops gas in four sections. Pipe ${order[0].id} is at risk first. The numbers show the order and the time until each wall reaches 0 °C.`);
    }
    const heat = { C: plan.C.heat, D: plan.D.heat, H3: plan.H3.heat, H4: plan.H4.heat };
    stopped.forEach((id) => {
      heat[id] = HEAT_STEPS.find((q) => stillWall(plan[id].pipe, i.tAir, q) >= SAFE_C) ?? HEAT_STEPS.at(-1);
    });
    const net = solve(i, { blocked: true, heat });
    marks.H2.crew = true;
    const safe = stopped.every((id) => net[id].wall >= SAFE_C);
    return done(net, safe
      ? "The system heats all four stopped sections before they freeze and sends a crew to clear the plug."
      : "Even full heater power cannot hold every stopped section. The system raises an urgent alert.");
  }

  // false recovery
  const low = solve(i, { auto: true, flow: { D: (i.flow / 4) * 0.45 } });
  if (!fixed) {
    marks.D = { plugPartial: true };
    return done(low, "Pipe D was frozen and has been heated. Its temperature looks fine, but the other readings say ice or water is still inside.", {
      signals: [["Temperature", low.D.wall >= SAFE_C, c(low.D.wall)], ["Gas flow", false, "45% of normal"],
                ["Pressure drop", false, "higher than normal"], ["Water level", false, "above normal"]],
    });
  }
  marks.D = { pump: true };
  return done(plan, "The system kept heating, pumped out the water and checked again. All four readings agree, so pipe D is marked recovered.", {
    signals: [["Temperature", plan.D.wall >= SAFE_C, c(plan.D.wall)], ["Gas flow", true, "normal"],
              ["Pressure drop", true, "normal"], ["Water level", true, "normal"]],
  });
}
