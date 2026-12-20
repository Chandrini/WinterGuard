import type { Scenario } from '../landfill/network';

// Local host interface only. Sharan must supply the authenticated site and run mapping.
export const replayFacility = 'demo-landfill';
export type TwinContext = Readonly<{
  facilityId: string;
  assetId: string;
  incidentId?: string;
  scenarioId?: string;
  simulationTimestampS?: number; // elapsed seconds, never an incident UTC timestamp
}>;

type CaseReference = {
  id: string;
  asset: string;
  scenarioId?: string;
  simulationTimestampS?: number;
};

export function contextFor(facilityId: string, assetId: string, incident?: CaseReference): TwinContext {
  if (!facilityId || !assetId || (incident && incident.asset !== assetId)) {
    throw new Error('Incident and asset mapping must agree');
  }
  const seconds = incident?.simulationTimestampS;
  return {
    facilityId, assetId,
    ...(incident && {incidentId:incident.id}),
    ...(incident?.scenarioId && {scenarioId:incident.scenarioId}),
    ...(seconds != null && Number.isFinite(seconds) && seconds >= 0 && {simulationTimestampS:seconds})
  };
}

// Only accept exact names supported by the synthetic twin. Backend IDs need an approved map.
const scenarios: readonly Scenario[] = ['Cold snap', 'Reverse', 'Stopped', 'Sealed', 'Missing data'];
export function selectionProps(context: TwinContext) {
  const scenario = scenarios.find(name => name === context.scenarioId);
  const timestampS = context.simulationTimestampS;
  return {
    selectedAssetId:context.assetId,
    selectedIncidentId:context.incidentId,
    ...(scenario && {scenario}),
    ...(timestampS != null && (!context.scenarioId || scenario) && {
      playback:{timestampS, playing:false, speed:240}
    })
  };
}

export type EmbeddedProps = ReturnType<typeof selectionProps> & {
  onAssetSelect:(id:string) => void;
  onNavigate:(destination:'incident'|'monitor', id?:string) => void;
};

export function labLink(context: TwinContext) {
  const path = context.assetId === 'branch-a' && !context.incidentId ? '/simulation-lab' : '/simulation-lab/landfill';
  const query = new URLSearchParams({facility:context.facilityId, asset:context.assetId});
  if (context.incidentId) query.set('incident', context.incidentId);
  if (context.scenarioId) query.set('scenario', context.scenarioId);
  if (context.simulationTimestampS != null) query.set('timestampS', String(context.simulationTimestampS));
  return `${path}?${query}`;
}
