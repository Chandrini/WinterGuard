// Facility and asset mapping between the operator dashboard, the 3D twin and the backend.
// Source: backend handover asset-mapping.json (scope synthetic-regression-v1).
// Approved 19 Dec 2026: dashboard 'demo-landfill' -> backend LAB 'synthetic-regression-v1',
// always labelled SYNTHETIC LAB. Hansville is ARCHIVE only and is never mapped to the 3D network.

export const LAB_FACILITY = 'synthetic-regression-v1'
export const ARCHIVE_FACILITY = 'hansville-landfill'
export const LAB_LABEL = 'SYNTHETIC LAB'

const facilities: Readonly<Record<string, string>> = {'demo-landfill': LAB_FACILITY}

/** Backend facility for a dashboard facility, or undefined when no approved mapping exists. */
export function backendFacility(dashboardFacility: string): string | undefined {
  return Object.hasOwn(facilities, dashboardFacility) ? facilities[dashboardFacility] : undefined
}

export type AssetLink = Readonly<{backendId: string; frontendId: string | null; kind: string; sector: string;
  status: 'EXACT_ID' | 'NO_RENDERED_ASSET'}>

export const assetLinks: readonly AssetLink[] = [
  {backendId:'well-a', frontendId:'well-a', kind:'well', sector:'A', status:'EXACT_ID'},
  {backendId:'well-b', frontendId:'well-b', kind:'well', sector:'B', status:'EXACT_ID'},
  {backendId:'join', frontendId:'join', kind:'junction', sector:'A', status:'EXACT_ID'},
  {backendId:'blower', frontendId:'blower', kind:'blower', sector:'A', status:'EXACT_ID'},
  {backendId:'collection', frontendId:null, kind:'liquid_outlet', sector:'A', status:'NO_RENDERED_ASSET'},
  {backendId:'trap-a', frontendId:'trap-a', kind:'trap', sector:'A', status:'EXACT_ID'},
  {backendId:'branch-a', frontendId:'branch-a', kind:'lateral', sector:'A', status:'EXACT_ID'},
  {backendId:'branch-b', frontendId:'branch-b', kind:'lateral', sector:'B', status:'EXACT_ID'},
  {backendId:'header', frontendId:'header', kind:'header', sector:'A', status:'EXACT_ID'},
]

/** 3D twin asset for a backend asset. Returns undefined (never a guess) when unmapped. */
export function twinAsset(backendId: string): string | undefined {
  return assetLinks.find(link => link.backendId === backendId)?.frontendId ?? undefined
}
/** Backend asset for a 3D twin asset. Teaching-only twin IDs (lt-01, ls-01, ...) return undefined. */
export function backendAsset(twinId: string): string | undefined {
  return assetLinks.find(link => link.frontendId === twinId)?.backendId
}
