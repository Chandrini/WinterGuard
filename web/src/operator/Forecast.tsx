// Extreme-weather workflow on the dashboard (user decision, 20 Dec):
// forecast warning -> duty supervisor declaration -> backend physics forecast -> intervention
// comparison -> fresh readings -> human verification. The warning is advisory only. The declaration
// reuses the backend's existing /v1/weather route and audit trail. Ending it never closes incidents.
// Normal monitoring and the exploratory twin never need a declaration.
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { CloudSnow, FlaskConical, RefreshCw } from 'lucide-react';
import { ApiError, createClient, type Client, type Comparison, type ComponentState, type Interventions, type RunSummary } from '../api/client';
import { backendAsset, LAB_LABEL } from '../api/assets';
import type { SeriesPoint } from './ForecastChart';

const ForecastChart = lazy(() => import('./ForecastChart'));

const FREEZING_C = 0; // Water's freezing point. Used only to raise an advisory warning, never as a site threshold.
const HORIZON = {steps: 10, dt_s: 60} as const;
const INPUTS = ['wall', 'liquid_mass', 'ice_mass', 'pool_temperature']; // backend/phase3/forecast.py POOL_INPUTS

export type Declaration = {eventId: string; at: string};
export type WeatherState = ReturnType<typeof useWeather>;

const utcNow = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
const message = (e: unknown) => e instanceof ApiError
  ? `${e.message}${e.code ? ' (' + e.code + ')' : ''}`
  : 'Backend not reachable. Monitoring replay and the exploratory twin still work.';

// The backend keeps the active declaration (persisted LAB store) but has no read route for it, and a
// second declare with a new id is refused (WEATHER_ALREADY_ACTIVE). Remember the id this browser declared
// (not a secret: an event label) so a reload or a new login can resume the same episode instead of being stuck.
const LAST_DECLARATION = 'wg-weather-event';
function rememberedDeclaration(): Declaration | undefined {
  try {
    const v = JSON.parse(localStorage.getItem(LAST_DECLARATION) || 'null');
    return v && typeof v.eventId === 'string' && typeof v.at === 'string' ? {eventId: v.eventId, at: v.at} : undefined;
  } catch { return undefined; }
}
function rememberDeclaration(d?: Declaration) {
  try { if (d) localStorage.setItem(LAST_DECLARATION, JSON.stringify(d)); else localStorage.removeItem(LAST_DECLARATION); } catch { /* storage off */ }
}

/** Shared declaration state for the weather panel and the incident record. It also owns the LAB sensor
 * feed and the last forecast, so both survive leaving the incident (tabs, embedded twin). */
export function useWeather(isDuty: boolean) {
  const client = useMemo(() => createClient(), []);
  const [declared, setDeclared] = useState<Declaration>();
  const [ended, setEnded] = useState<Declaration & {endedAt: string}>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lab = useLabFeed(client);
  const [forecast, setForecast] = useState<Stored>();
  async function declare() {
    if (!isDuty || busy) return;
    const at = utcNow();
    const eventId = 'cold-' + at.replace(/[-:TZ]/g, '');
    setBusy(true); setError('');
    try {
      const {data} = await client.weather('declare', eventId, at);
      const made = {eventId: data.active_event_id ?? data.event_id ?? eventId, at};
      setDeclared(made); rememberDeclaration(made);
      setEnded(undefined); setForecast(undefined);
    } catch (e) {
      const prior = rememberedDeclaration();
      if (e instanceof ApiError && e.code === 'WEATHER_ALREADY_ACTIVE' && prior) {
        // Same id again: the backend answers ALREADY_DECLARED when it is still the active episode.
        try {
          await client.weather('declare', prior.eventId, utcNow());
          setDeclared(prior); setEnded(undefined); setForecast(undefined);
        } catch (again) { rememberDeclaration(undefined); setError(message(again)); }
      } else if (e instanceof ApiError && e.code === 'WEATHER_ALREADY_ACTIVE') {
        setError('Another extreme-weather episode is already active on the backend (declared from another browser). End it there, or restart the local backend.');
      } else setError(message(e));
    }
    setBusy(false);
  }
  async function end() {
    if (!isDuty || busy || !declared) return;
    const at = utcNow();
    setBusy(true); setError('');
    try {
      await client.weather('clear', declared.eventId, at);
      setEnded({...declared, endedAt: at});
      setDeclared(undefined); setForecast(undefined); rememberDeclaration(undefined);
      await lab.stop('Feed paused because the declaration ended.');
    } catch (e) { setError(message(e)); }
    setBusy(false);
  }
  return {client, isDuty, declared, ended, busy, error, declare, end, lab, forecast, setForecast};
}

type Health = {key: string; status: string; reasons: string[]};
/** Kept in the dashboard: the last forecast, tied to the incident asset and declaration it was run under. */
type Stored = {assetId: string; eventId: string; result?: Result; refused?: Refused};

/** Fresh LAB readings: the virtual stream publishes one synthetic sample per channel each 60 s. The backend
 * keeps a sensor SUSPECT until enough consecutive fresh samples arrive (its own recovery rule), so a forecast
 * becomes possible only after real elapsed time. Nothing is faked. The feed keeps running while the operator
 * looks at the twin or another tab; it pauses on Pause, when the declaration ends, or when the dashboard closes. */
function useLabFeed(client: Client) {
  const [stream, setStream] = useState<string>();
  const [fresh, setFresh] = useState('');
  const [health, setHealth] = useState<Health[]>([]);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const asset = useRef<string | undefined>(undefined);
  const streamRef = useRef<string | undefined>(undefined);
  streamRef.current = stream;
  async function pulse(id: string) {
    // Polled every 15 s, but a sample is due only each 60 s. The backend answers an early request with
    // 409 NOT_DUE: that is normal waiting, not a conflict, so it is a quiet note, never an error.
    try {
      await client.tick(id);
      setFresh(`Fresh sample requested ${clock()}`);
    } catch (e) {
      if (e instanceof ApiError && e.code === 'NOT_DUE') setFresh(`Next sample not due yet · checked ${clock()}`);
      else { setError(message(e)); return; }
    }
    try {
      if (asset.current) {
        const state = (await client.twin(asset.current)).data as {diagnostics?: Record<string, {status: string; reasons?: string[]}>};
        setHealth(INPUTS.filter(k => state.diagnostics?.[k])
          .map(k => ({key: k, status: state.diagnostics![k].status, reasons: state.diagnostics![k].reasons ?? []})));
      }
    } catch (e) { setError(message(e)); }
  }
  const pulseRef = useRef(pulse);
  pulseRef.current = pulse;
  async function set(on: boolean, forAsset?: string, why = '') {
    if (busy) return;
    if (forAsset) asset.current = forAsset;
    setBusy(true); setError('');
    try {
      const s = (await client.streams()).data.items.find(x => x.state === 'PAUSED' || x.state === 'RUNNING');
      if (!s) throw new Error('none');
      if (on && s.state === 'PAUSED') await client.streamAction(s.id, 'resume', s.version);
      if (!on && s.state === 'RUNNING') await client.streamAction(s.id, 'pause', s.version);
      setStream(on ? s.id : undefined);
      setNote(on ? '' : why || `Feed paused ${clock()}.`);
      if (on) await pulse(s.id);
    } catch (e) {
      setError(e instanceof ApiError ? message(e) : 'No paused or running LAB virtual stream to read from.');
    }
    setBusy(false);
  }
  useEffect(() => {
    if (!stream) return;
    const timer = setInterval(() => { void pulseRef.current(stream); }, 15000);
    return () => clearInterval(timer);
  }, [stream]);
  useEffect(() => () => {
    // Closing the dashboard (sign-out) pauses the LAB feed it started.
    if (streamRef.current) void client.streams().then(({data}) => {
      const s = data.items.find(x => x.id === streamRef.current && x.state === 'RUNNING');
      if (s) void client.streamAction(s.id, 'pause', s.version);
    }).catch(() => {});
  }, [client]);
  const stop = async (why: string) => { if (streamRef.current) await set(false, undefined, why); };
  return {running: Boolean(stream), fresh, health, note, busy, error, set, stop};
}

/** Weather & exposure panel: advisory warning and the supervisor-only declaration. */
export function WeatherControl({weather, tAir, wind}: {weather: WeatherState; tAir: number | string; wind: number | string}) {
  const minimum = typeof tAir === 'number' ? tAir : Number.NaN;
  const warning = Number.isFinite(minimum) && minimum <= FREEZING_C;
  const {declared, ended, isDuty, busy, error} = weather;
  return <div className="weather-flow">
    {warning ? <p className="weather-warning" role="status"><CloudSnow size={16}/>
      Potential extreme-weather warning: forecast minimum {minimum} °C{wind !== '' ? `, wind ${wind} m/s` : ''} is at or below
      water's freezing point. Advisory only, not a declaration.</p>
      : <p>No freezing in the available forecast. No warning raised.</p>}
    <small>Forecast source: the location setup (Open-Meteo 7-day forecast, or values you edited there).</small>
    {declared ? <>
      <p className="weather-declared"><b>Extreme weather declared</b> · {declared.eventId} · {declared.at.replace('T', ' ').replace('Z', ' UTC')}</p>
      <small>Backend forecast and intervention simulations are enabled for the duty supervisor.</small>
      {isDuty && <button onClick={weather.end} disabled={busy}>End declaration</button>}
    </> : <>
      {isDuty ? <button className="primary" onClick={weather.declare} disabled={busy}>Declare extreme weather</button>
        : <small>Only the duty supervisor (demo-duty) can declare an extreme-weather episode.</small>}
    </>}
    {ended && <small>Declaration {ended.eventId} ended {ended.endedAt.replace('T', ' ').replace('Z', ' UTC')}. Incidents stay open; ending a declaration never closes them.</small>}
    {error && <p role="alert" className="amber">{error}</p>}
  </div>;
}

type Option = {option: {action: string; removal_kg?: number | null; permitted?: boolean}; priority: string | null;
  effect: string; ice_reduction_proxy_kg: number | null; reason: string};
type Result = {asset: string; baseline: RunSummary; cold: RunSummary; compare: Comparison; plan: Interventions; series: SeriesPoint[]};
type Refused = {asset: string; state: string; missing: string[]};
type RunRecord = {state: string; result?: {status?: string; missing?: string[]; series?: SeriesPoint[]}};
const celsius = (k: number) => (k - 273.15).toFixed(2) + ' °C';
const kg = (v: number | null | undefined) => v == null ? 'Unavailable' : v.toFixed(3) + ' kg';
const words = (v: unknown) => String(v ?? '').replaceAll('_', ' ');
const sentence = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const clock = () => utcNow().slice(11, 19) + ' UTC';
const INPUT_NAMES: Record<string, string> = {wall: 'Wall temperature', liquid_mass: 'Liquid mass', ice_mass: 'Ice mass',
  pool_temperature: 'Pool temperature'};
// Heating statuses that mean "no verified bounds": shown under Details, not in the main view (user request, 20 Dec).
const HEATING_HIDDEN = ['BOUNDS_UNAVAILABLE', 'UNAVAILABLE'];

/** Incident record: backend physics forecast and the interventions the solver actually evaluated. */
export function ForecastPanel({weather, assetId, assetName}: {weather: WeatherState; assetId: string; assetName: string}) {
  const {client, declared, isDuty, lab, forecast, setForecast} = weather;
  const [supported, setSupported] = useState<Map<string, string>>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const incidentAsset = backendAsset(assetId);
  useEffect(() => {
    if (!declared || !isDuty || supported) return;
    client.parameters().then(({data}) => setSupported(new Map(data.sets.map(s => [s.asset, s.version]))))
      .catch(e => setError(message(e)));
  }, [declared, isDuty, client, supported]);
  useEffect(() => { setError(''); }, [assetId, declared?.eventId]);
  // The last forecast is kept in the dashboard and shown again only for the same incident and declaration.
  const mine = forecast && declared && forecast.assetId === assetId && forecast.eventId === declared.eventId ? forecast : undefined;
  const result = mine?.result;
  const refused = mine?.refused;

  const target = incidentAsset && supported?.has(incidentAsset) ? incidentAsset : undefined;
  const fallback = supported && !target ? [...supported.keys()][0] : undefined;
  const runAsset = target ?? fallback;

  async function run(asset: string) {
    if (!declared || busy) return;
    const version = supported?.get(asset);
    if (!version) return;
    const keep = (r: Partial<Stored>) => setForecast({assetId, eventId: declared.eventId, ...r});
    setBusy(true); setError(''); setForecast(undefined);
    try {
      const common = {target: asset, parameter_version: version, weather_id: declared.eventId, ...HORIZON};
      const base = (await client.createRun({...common, initial: 'current', scenario: 'baseline'})).data;
      // Same frozen inputs for both runs, so the comparison is like for like.
      const cold = (await client.createRun({...common, initial: base.snapshot, scenario: 'cold'})).data;
      const baseline = (await client.startRun(base.id, base.version)).data;
      const trial = (await client.startRun(cold.id, cold.version)).data;
      // The solver may decline (stale or missing inputs). Show that; never fill the gap.
      let series: SeriesPoint[] = [];
      for (const id of [base.id, cold.id]) {
        const record = (await client.run(id)).data as unknown as RunRecord;
        if (record.state !== 'COMPLETED') {
          keep({refused: {asset, state: record.state, missing: record.result?.missing ?? []}});
          setBusy(false);
          return;
        }
        // The cold run's series carries both the forced trial and the unforced baseline per step.
        if (id === cold.id) series = record.result?.series ?? [];
      }
      const [compare, plan] = await Promise.all([client.compare(base.id, cold.id), client.interventions(cold.id)]);
      keep({result: {asset, baseline, cold: trial, compare: compare.data, plan: plan.data, series}});
    } catch (e) { setError(message(e)); }
    setBusy(false);
  }

  const head = <header className="fc-head">
    <h3><FlaskConical size={16}/> Physics forecast and interventions</h3>
    <span className="tag">{LAB_LABEL}</span><span className="tag">SIMULATED</span>
  </header>;
  if (!declared) return <section className="forecast" aria-label="Physics forecast">
    {head}
    <p>Needs an active extreme-weather declaration by the duty supervisor (Overview · Weather & exposure).
      Monitoring and the exploratory twin do not need one.</p>
  </section>;
  if (!isDuty) return <section className="forecast" aria-label="Physics forecast">
    {head}
    <p>Declared. Only the duty supervisor can run backend forecast simulations.</p>
  </section>;

  const before = result?.compare.baseline as ComponentState | undefined;
  const after = result?.compare.trial as ComponentState | undefined;
  const options = (result?.plan.options ?? []) as unknown as Option[];
  const expired = result?.plan.invalidation_reasons ?? [];
  // The backend repeats one caveat on every option; show it once when it is the same for all.
  const reasons = [...new Set(options.map(o => o.reason).filter(Boolean))];
  const sharedReason = options.length > 1 && reasons.length === 1 ? reasons[0] : undefined;
  const heating = result ? String(result.plan.heating.status ?? 'UNAVAILABLE') : '';
  const showHeating = result && !HEATING_HIDDEN.includes(heating);
  const limitations = Array.isArray(result?.plan.limitations) ? result.plan.limitations.map(String) : [];
  const residual = (pick: (c: ComponentState) => number | undefined) => result?.series.length
    ? Math.max(...result.series.flatMap(s => [pick(s.trial) ?? 0, pick(s.baseline) ?? 0])).toExponential(1) : undefined;
  const {health, fresh} = lab;
  const suspect = health.filter(h => h.reasons.length);
  return <section className="forecast" aria-label="Physics forecast">
    {head}
    <p className="fc-sub">Backend solver simulation, not monitoring readings.</p>

    {!supported && !error && <p role="status">Checking which assets have a LAB parameter set…</p>}
    {supported && !target && <p className="fc-note">
      <span title={incidentAsset ? `Backend asset id: ${incidentAsset}` : undefined}>No LAB parameter set for {assetName}.</span>
      {' '}The backend cannot forecast it, and nothing is invented here.
      {fallback && <> You can run <b>{fallback}</b> instead. It is a different asset.</>}</p>}

    <div className="fc-actions">
      {runAsset && <button className="primary" disabled={busy} onClick={() => run(runAsset)}>
        {busy ? 'Running…' : result ? <><RefreshCw size={15}/> Replan with current inputs</>
          : target ? `Run physics forecast for ${assetName}` : `Run for ${fallback} instead`}</button>}
      <button disabled={busy || lab.busy} onClick={() => lab.set(!lab.running, refused?.asset ?? runAsset)}>{lab.running ? 'Pause LAB sensor feed' : 'Collect fresh LAB readings'}</button>
    </div>

    {lab.note && !lab.running && <p className="fc-sub" role="status">{lab.note} Last sensor states are shown below.</p>}
    {(lab.running || health.length > 0) && <div className="fc-sensors">
      <div className="fc-label">LAB sensors <span className="tag">SIMULATED</span>
        {lab.running ? <small role="status">{fresh || 'Feed running'}</small> : <small>Paused</small>}</div>
      {health.length > 0 && <ul className="fc-chips">{health.map(h =>
        <li key={h.key} className={h.status === 'HEALTHY' ? 'ok' : 'warn'} title={h.reasons.join(', ') || undefined}>
          <span>{INPUT_NAMES[h.key] ?? h.key}</span><b>{h.status}</b></li>)}</ul>}
      {suspect.length > 0 && <details className="fine"><summary>Why not healthy</summary>
        {suspect.map(h => <div key={h.key}>{INPUT_NAMES[h.key] ?? h.key}: {h.reasons.map(words).join(', ')}</div>)}</details>}
      <small className="muted">One synthetic sample per minute. The backend trusts a sensor again after about 2 minutes of fresh samples.</small>
    </div>}

    {refused && <p role="alert" className="amber">The backend solver returned {refused.state} for {refused.asset}.
      Missing or stale inputs: {refused.missing.length ? refused.missing.join(', ') : 'not listed'}. No values were filled in.</p>}

    {result && before && after && <>
      <p className="fc-effect">Cold forcing on {result.asset}: <b>{words(result.compare.effect)}</b>
        {' '}<span className="mono">({result.compare.delta_ice_kg >= 0 ? '+' : ''}{result.compare.delta_ice_kg.toFixed(3)} kg ice)</span></p>
      <table className="forecast-table">
        <thead><tr><th>{result.asset}</th><th>Wall</th><th>End ice</th><th>Liquid</th></tr></thead>
        <tbody>
          <tr><td>Current inputs</td><td>{celsius(before.wall_k)}</td><td>{kg(before.ice_kg)}</td><td>{kg(before.liquid_kg)}</td></tr>
          <tr><td>Cold forcing</td><td>{celsius(after.wall_k)}</td><td>{kg(after.ice_kg)}</td><td>{kg(after.liquid_kg)}</td></tr>
        </tbody>
      </table>
      {result.series.length ? <Suspense fallback={<p role="status">Loading chart…</p>}>
        <ForecastChart series={result.series}/></Suspense>
        : <p>The backend returned no per-step series for this run, so no chart is drawn.</p>}

      <div className="fc-label fc-int">Interventions evaluated by the solver
        <span className="tag warn">Human approval {words(result.plan.approval)}</span></div>
      {expired.length ? <p role="alert" className="amber">Expired: {expired.join('; ')}. Refresh inputs and replan.</p> : null}
      <table className="fc-options">
        <thead><tr><th>Option</th><th>Priority</th><th>Ice reduction (proxy)</th></tr></thead>
        <tbody>{options.map((o, i) => <tr key={i}>
          <td>{sentence(words(o.option.action))}{o.option.removal_kg ? ` ${o.option.removal_kg} kg` : ''}
            {!sharedReason && o.reason && <small>{o.reason}</small>}</td>
          <td>{words(o.priority ?? 'WITHHELD')}</td>
          <td className="mono">{o.ice_reduction_proxy_kg == null ? 'not computed' : kg(o.ice_reduction_proxy_kg)}</td>
        </tr>)}</tbody>
      </table>
      {sharedReason && <small className="muted">{sharedReason}</small>}
      {showHeating && <p>Heating: {words(heating)}{result.plan.heating.reason ? ` · ${String(result.plan.heating.reason)}` : ''}</p>}
      <p className="fc-foot">Simulation only. Not a validated forecast and not closure evidence. Verify recovery in the Recovery monitor.</p>
    </>}

    <details className="fine fc-details"><summary>{result ? 'Details and limitations' : 'Details'}</summary>
      <dl>
        <dt>Model</dt><dd>phase2-enthalpy-component-v1 (backend component simulation)</dd>
        <dt>Horizon</dt><dd>{HORIZON.steps * HORIZON.dt_s / 60} min, {HORIZON.steps} steps of {HORIZON.dt_s} s</dd>
        <dt>Declaration</dt><dd className="mono">{declared.eventId}</dd>
        {result && <>
          {result.plan.uncertainty ? <><dt>Uncertainty</dt><dd>{String(result.plan.uncertainty)}</dd></> : null}
          {limitations.length > 0 && <><dt>Limitations</dt><dd><ul>{limitations.map(l => <li key={l}>{l}</li>)}</ul></dd></>}
          {!showHeating && <><dt>Heating</dt><dd>{words(heating)}{result.plan.heating.reason ? ` · ${String(result.plan.heating.reason)}` : ''}</dd></>}
          {residual(c => c.max_mass_residual_kg) && <><dt>Conservation check</dt>
            <dd className="mono">max mass residual {residual(c => c.max_mass_residual_kg)} kg · max energy residual {residual(c => c.max_energy_residual_j)} J</dd></>}
        </>}
      </dl>
    </details>
    {(error || lab.error) && <p role="alert" className="amber">{error || lab.error}</p>}
  </section>;
}
