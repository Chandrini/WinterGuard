// Shared, read-only backend client for the operator dashboard and the 3D twin.
// Same-origin only: requests go to /api/... Locally the Vite dev proxy adds the backend session
// server-side. On AWS the operator's Cognito access token goes in X-WG-Auth and the gateway on the
// backend host checks it and adds the backend session there. The backend session never reaches
// the browser, and this file never names a backend port.
import {LAB_FACILITY, LAB_LABEL} from './assets'
import {currentToken} from './auth'

export type Json = null | boolean | number | string | Json[] | {[key: string]: Json}

export class ApiError extends Error {
  constructor(readonly status: number, readonly path: string, message: string) { super(message) }
}

/** Why a request failed, in words an operator can act on. Never suggests bypassing auth. */
export function explain(status: number): string {
  if (status === 401) return 'Not signed in, or the session expired. Sign in again (locally: reissue the development session).'
  if (status === 403) return 'Not permitted for this session (role, sector or weather gate).'
  if (status === 404) return 'Not found, or the backend proxy is not running (dev server only).'
  if (status === 409) return 'Changed by someone else. Reload and try again.'
  return `Backend error ${status}.`
}

const segment = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/
function part(value: string | number): string {
  const text = String(value)
  if (!segment.test(text)) throw new ApiError(0, text, 'Invalid identifier')
  return text
}

export type Fetch = (input: string, init?: RequestInit) => Promise<Response>

export type Labelled<T> = Readonly<{data: T; facility: string; label: string; path: string}>

export function createClient(facility: string = LAB_FACILITY, fetchImpl: Fetch = (i, n) => fetch(i, n)) {
  const base = `/api/v2/${part(facility)}`
  const label = facility === LAB_FACILITY ? LAB_LABEL : 'ARCHIVE'
  async function get<T = Json>(...parts: (string | number)[]): Promise<Labelled<T>> {
    const path = [base, ...parts.map(part)].join('/')
    const token = currentToken()
    const response = await fetchImpl(path, {method:'GET', credentials:'same-origin',
      headers:{Accept:'application/json', ...(token && {'X-WG-Auth': token})}, cache:'no-store', redirect:'error'})
    if (!response.ok) throw new ApiError(response.status, path, explain(response.status))
    return {data: await response.json() as T, facility, label, path}
  }
  return {
    facility, label,
    registry: () => get('registry'),
    topology: () => get('topology'),
    assessment: (asset: string) => get('assessment', asset),
    sector: (sector: string) => get('sector', sector),
    twin: (target: string) => get('twin', target),
    cases: (offset = 0, limit = 20) => get<CasePage>('cases', offset, limit),
    caseById: (id: string) => get<CaseDetail>('cases', id),
    run: (id: string) => get('runs', id),
    interventions: (runId: string) => get<Interventions>('runs', runId, 'interventions'),
    compare: (before: string, after: string) => get<Comparison>('runs', before, 'compare', after),
  }
}
export type Client = ReturnType<typeof createClient>

// Minimal shapes of the fields the UI reads. Everything else is passed through untouched.
export type CaseState = 'OPEN' | 'ACKNOWLEDGED' | 'INSPECTED' | 'READY_FOR_REVIEW' | 'CLOSED'
export type Case = {incident_id: string; asset_id: string; sensor_id: string; state: CaseState | string;
  version: number; owner: string | null; lead_sector: string; sectors: string[]; opened_at: string;
  reason: string; synthetic_fixture?: boolean}
export type CasePage = {items: Case[]; next_offset: number | null}
export type CaseDetail = {incident: Case; actions: Json[]; action_count: number}
export type Interventions = {advisory_status: string; human_approval_required: boolean;
  approval: Json; heating: {status?: string; required_checks?: string[]} & Record<string, Json>;
  options: Json[]; limitations: Json}
export type Comparison = {delta_ice_kg: number; effect: string; provenance: Json; uncertainty: Json}
