import facility from '../../../physics/network/facility.synthetic.json' with { type: 'json' };

export interface PipeAsset {
  id: string;
  name: string;
  innerDiameterM: number;
  outerDiameterM: number;
  profileM: readonly (readonly number[])[];
  inspectionStationM: number;
  inspectionLengthM: number;
}

const pipe = facility.pipes.find(({ id }) => id === 'branch-a');
const trap = facility.drains.find(({ pipe }) => pipe === 'branch-a');
if (!pipe || !trap) throw new Error('Branch A inspection geometry is missing.');

export const branchA: PipeAsset = {
  id: pipe.id,
  name: 'Gas extraction branch A',
  innerDiameterM: pipe.id_m,
  outerDiameterM: pipe.od_m,
  profileM: pipe.profile_m,
  inspectionStationM: trap.station_m,
  inspectionLengthM: 1.1,
};

export type Condition = 'normal' | 'pooling' | 'freezing' | 'restricted' | 'recovery' | 'dropout';
export type ScenarioId = 'cold-snap' | 'sensor-dropout';

export interface ObservationV1 {
  version: 1;
  synthetic: true;
  run_id: string;
  variant: 'baseline' | 'candidate';
  asset_id: string;
  step: number;
  observed_at: string;
  wall_c: number | null;
  pressure_gauge_pa: number | null;
  dry_flow_actual_m3h: number | null;
  methane_dry_fraction: number | null;
  pool_depth_m: number | null;
  missing: readonly string[];
}

export interface PipeFrame {
  elapsedS: number;
  observation: ObservationV1;
  condition: Condition;
  iceMassKg: number | null;
  outletGaugePa: number | null;
}

export interface ScenarioRun {
  id: ScenarioId;
  label: string;
  source: 'Synthetic scenario fixture';
  frames: readonly PipeFrame[];
}

export interface ScenarioProvider {
  load(assetId: string, scenario: ScenarioId): ScenarioRun;
}

export const conditions: Record<Condition, string> = {
  normal: 'Normal flow', pooling: 'Condensation', freezing: 'Partial freeze',
  restricted: 'Restricted flow', recovery: 'Recovery', dropout: 'Signal unavailable',
};

export const checkpoints = [
  { time: 0, condition: 'normal' },
  { time: 30, condition: 'pooling' },
  { time: 60, condition: 'freezing' },
  { time: 90, condition: 'restricted' },
  { time: 120, condition: 'recovery' },
] as const;

// Authored demonstration snapshots. Ice mass and outlet pressure are separate from v1.
const coldSnap = [
  { time: 0, flow: 78, inlet: -300, outlet: -354, wall: 3.4, depth: .001, ice: 0 },
  { time: 15, flow: 75, inlet: -298, outlet: -360, wall: 1.3, depth: .008, ice: 0 },
  { time: 30, flow: 68, inlet: -284, outlet: -373, wall: .4, depth: .018, ice: 0 },
  { time: 45, flow: 61, inlet: -263, outlet: -388, wall: -.6, depth: .027, ice: .18 },
  { time: 60, flow: 47, inlet: -224, outlet: -426, wall: -2.1, depth: .027, ice: .72 },
  { time: 75, flow: 24, inlet: -180, outlet: -472, wall: -3.7, depth: .03, ice: 1.25 },
  { time: 90, flow: 0, inlet: -133, outlet: -509, wall: -4.8, depth: .024, ice: 1.63 },
  { time: 105, flow: 31, inlet: -202, outlet: -437, wall: -.2, depth: .028, ice: .94 },
  { time: 120, flow: 67, inlet: -282, outlet: -370, wall: 1.7, depth: .009, ice: .13 },
] as const;

function makeRun(scenario: ScenarioId): ScenarioRun {
  const frames = coldSnap.map((sample, step): PipeFrame => {
    const { time } = sample;
    const dropped = scenario === 'sensor-dropout' && time >= 45 && time <= 90;
    const condition = time >= 105 ? 'recovery' : time >= 75 ? 'restricted' :
      time >= 45 ? 'freezing' : time >= 15 ? 'pooling' : 'normal';

    return {
      elapsedS: time,
      condition: dropped ? 'dropout' : condition,
      iceMassKg: dropped ? null : sample.ice,
      outletGaugePa: dropped ? null : sample.outlet,
      observation: {
        version: 1, synthetic: true, run_id: scenario, variant: 'baseline',
        asset_id: branchA.id, step,
        observed_at: new Date(Date.UTC(2026, 11, 17, 12) + time * 1000).toISOString().replace('.000', ''),
        wall_c: dropped ? null : sample.wall,
        pressure_gauge_pa: dropped ? null : sample.inlet,
        dry_flow_actual_m3h: dropped ? null : sample.flow,
        methane_dry_fraction: null,
        pool_depth_m: dropped ? null : sample.depth,
        missing: dropped
          ? ['wall_c', 'pressure_gauge_pa', 'dry_flow_actual_m3h', 'methane_dry_fraction', 'pool_depth_m']
          : ['methane_dry_fraction'],
      },
    };
  });
  return { id: scenario, label: scenario === 'cold-snap' ? 'Cold snap & recovery' : 'Sensor dropout',
    source: 'Synthetic scenario fixture', frames };
}

export const mockScenarioProvider: ScenarioProvider = {
  load(assetId, scenario) {
    if (assetId !== branchA.id) throw new Error('No local scenario exists for this asset.');
    return makeRun(scenario);
  },
};

export function frameAt(frames: readonly PipeFrame[], time: number) {
  return frames.findLast((frame) => frame.elapsedS <= time) ?? frames[0];
}

export function displayNumber(value: number | null, digits = 0) {
  if (value === null) return 'Unavailable';
  return value.toFixed(digits).replace('-', '−');
}

export function clock(seconds: number) {
  return `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;
}
