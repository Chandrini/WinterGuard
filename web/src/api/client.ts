// Shared, read-only backend client for the operator dashboard and the 3D twin.
// Same-origin only: requests go to /api/... Locally the Vite dev proxy adds the backend session
// server-side. On AWS the operator's Cognito access token goes in X-WG-Auth and the gateway on the
// backend host checks it and adds the backend session there. The backend session never reaches
// the browser, and this file never names a backend port.
import {LAB_FACILITY, LAB_LABEL} from './assets'
import {currentToken} from './auth'

export type Json = null | boolean | number | string | Json[] | {[key: string]: Json}

export class ApiError extends Error {
  /** `code` is the backend's machine-readable reason (e.g. STALE_VERSION, NOT_ASSIGNED). Key UI on it, not on prose. */
  constructor(readonly status: number, readonly path: string, message: string, readonly code?: string) { super(message) }
}

/** One id per user intent. Reuse it when retrying the same intent after a network failure. */
export function newOperationId(): string {
  return 'op-' + crypto.randomUUID().replace(/-/g, '')
}

export type CaseAction = 'ack' | 'inspect' | 'propose' | 'confirm' | 'escalate' | 'reassign'
export type TaskAction = 'accept' | 'begin' | 'submit' | 'review' | 'approve' | 'return' | 'reassign'
/** Every write: the version the user saw, plus an operation id (generated if omitted). */
export type Write = {expected_version: number; operation_id?: string}
/** Exact bodies the backend accepts (backend/phase3/incidents.py ACTIONS; extra keys are refused). */
export type CaseBody = {
  ack: Write
  inspect: Write & {reference: string; safe: boolean; evidence: string[]}
  propose: Write & {resolution: string}
  confirm: Write & {decision: 'HUMAN_CONFIRM_CLOSURE'; safe: true}
  escalate: Write & {reason_ref: string}
  reassign: Write & {owner: string; reason_ref: string}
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
  async function send<T>(method: 'GET' | 'POST', parts: (string | number)[], body?: object, root = base): Promise<Labelled<T>> {
    const path = [root, ...parts.map(part)].join('/')
    const token = currentToken()
    const response = await fetchImpl(path, {method, credentials:'same-origin', cache:'no-store', redirect:'error',
      headers:{Accept:'application/json', ...(body && {'Content-Type':'application/json'}), ...(token && {'X-WG-Auth': token})},
      ...(body && {body:JSON.stringify(body)})})
    if (!response.ok) {
      const detail = await response.json().catch(() => ({})) as {code?: unknown}
      throw new ApiError(response.status, path, explain(response.status), typeof detail.code === 'string' ? detail.code : undefined)
    }
    return {data: await response.json() as T, facility, label, path}
  }
  const get = <T = Json>(...parts: (string | number)[]) => send<T>('GET', parts)
  const write = <T>(parts: (string | number)[], body: Write & object) =>
    send<T>('POST', parts, {...body, operation_id: body.operation_id ?? newOperationId()})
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
    // Operator workflow (C3/C5). The server is the authority for every state change.
    listCases: (offset = 0, limit = 20) => get<CasePage>('cases', offset, limit),
    getCase: (id: string) => get<CaseDetail>('cases', id),
    act: <A extends CaseAction>(id: string, action: A, body: CaseBody[A]) =>
      write<{incident: Case}>(['cases', id, action], body),
    listTasks: (offset = 0, limit = 20) => get('tasks', offset, limit),
    getTask: (id: string) => get('tasks', id),
    taskAction: (id: string, action: TaskAction, body: Write & Record<string, Json>) => write(['tasks', id, action], body),
    // Extreme-weather declaration: existing v1 route and audit trail (backend/api.py post_weather). Duty only.
    weather: (action: 'declare' | 'clear', eventId: string, at: string) =>
      send<{status: string; active_event_id?: string | null; event_id?: string}>('POST', ['weather'],
        {event_id: part(eventId), action, at}, '/api/v1'),
    parameters: () => get<{sets: {asset: string; version: string}[]}>('parameters'),
    // Simulation runs (backend/phase4/twin.py create/execute). Duty and an active declaration required.
    createRun: (body: RunRequest & {operation_id?: string}) =>
      send<RunSummary>('POST', ['runs'], {...body, operation_id: body.operation_id ?? newOperationId()}),
    startRun: (id: string, expected_version: number) => write<RunSummary>(['runs', id, 'start'], {expected_version}),
    // Fresh synthetic LAB frame from the virtual stream (backend/phase4/streams.py). SIMULATED provenance, never field data.
    streams: () => get<{items: {id: string; state: string; version: number; samples: number; counts: Record<string, number>}[]}>('streams', 0, 20),
    streamAction: (id: string, action: 'resume' | 'pause', expected_version: number) =>
      write<{id: string; state: string; version: number}>(['streams', id, action], {expected_version}),
    tick: (id: string) => send<{id: string; state: string; version: number}>('POST', ['streams', id, 'tick'], {operation_id: newOperationId()}),
    // whoami: no backend route yet (asked of Sharan). Do not derive identity from the login picker.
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
  options: Json[]; limitations: Json; invalidation_reasons?: string[]; uncertainty?: Json;
  baseline?: ComponentState; evaluated_at?: string}
export type Comparison = {delta_ice_kg: number; effect: string; provenance: Json; uncertainty: Json;
  baseline?: ComponentState; trial?: ComponentState}
export type ComponentState = {wall_k: number; end_temp_k: number; liquid_kg: number; ice_kg: number;
  max_mass_residual_kg?: number; max_energy_residual_j?: number}
export type RunRequest = {target: string; initial: string; parameter_version: string;
  scenario: 'baseline' | 'cold' | 'thaw' | 'sensor_loss'; steps: number; dt_s: 30 | 60 | 120; weather_id: string}
export type RunSummary = {id: string; version: number; state: string; snapshot: string; replay_of: string | null}
