// Extreme-weather workflow on the dashboard (user decision, 20 Dec):
// forecast warning -> duty supervisor declaration -> backend physics forecast -> intervention
// comparison -> fresh readings -> human verification. The warning is advisory only. The declaration
// reuses the backend's existing /v1/weather route and audit trail. Ending it never closes incidents.
// Normal monitoring and the exploratory twin never need a declaration.
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { CloudSnow, FlaskConical, RefreshCw } from 'lucide-react';
import { ApiError, createClient, type Comparison, type ComponentState, type Interventions, type RunSummary } from '../api/client';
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

/** Shared declaration state for the weather panel and the incident record. */
export function useWeather(isDuty: boolean) {
  const client = useMemo(() => createClient(), []);
  const [declared, setDeclared] = useState<Declaration>();
  const [ended, setEnded] = useState<Declaration & {endedAt: string}>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function declare() {
    if (!isDuty || busy) return;
    const at = utcNow();
    const eventId = 'cold-' + at.replace(/[-:TZ]/g, '');
    setBusy(true); setError('');
    try {
      const {data} = await client.weather('declare', eventId, at);
      setDeclared({eventId: data.active_event_id ?? data.event_id ?? eventId, at});
      setEnded(undefined);
    } catch (e) { setError(message(e)); }
    setBusy(false);
  }
  async function end() {
    if (!isDuty || busy || !declared) return;
    const at = utcNow();
    setBusy(true); setError('');
    try {
      await client.weather('clear', declared.eventId, at);
      setEnded({...declared, endedAt: at});
      setDeclared(undefined);
    } catch (e) { setError(message(e)); }
    setBusy(false);
  }
  return {client, isDuty, declared, ended, busy, error, declare, end};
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

/** Incident record: backend physics forecast and the interventions the solver actually evaluated. */
export function ForecastPanel({weather, assetId, assetName}: {weather: WeatherState; assetId: string; assetName: string}) {
  const {client, declared, isDuty} = weather;
  const [supported, setSupported] = useState<Map<string, string>>();
  const [result, setResult] = useState<Result>();
  const [refused, setRefused] = useState<Refused>();
  const [fresh, setFresh] = useState('');
  const [feeding, setFeeding] = useState<string>();
  const feedingRef = useRef<string | undefined>(undefined);
  const pulseRef = useRef<(id: string) => Promise<void>>(async () => {});
  const [health, setHealth] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const incidentAsset = backendAsset(assetId);
  useEffect(() => {
    if (!declared || !isDuty || supported) return;
    client.parameters().then(({data}) => setSupported(new Map(data.sets.map(s => [s.asset, s.version]))))
      .catch(e => setError(message(e)));
  }, [declared, isDuty, client, supported]);
  useEffect(() => { setResult(undefined); setRefused(undefined); setError(''); }, [assetId, declared?.eventId]);

  const target = incidentAsset && supported?.has(incidentAsset) ? incidentAsset : undefined;
  const fallback = supported && !target ? [...supported.keys()][0] : undefined;

  async function run(asset: string) {
    if (!declared || busy) return;
    const version = supported?.get(asset);
    if (!version) return;
    setBusy(true); setError(''); setResult(undefined); setRefused(undefined);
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
          setRefused({asset, state: record.state, missing: record.result?.missing ?? []});
          setBusy(false);
          return;
        }
        // The cold run's series carries both the forced trial and the unforced baseline per step.
        if (id === cold.id) series = record.result?.series ?? [];
      }
      const [compare, plan] = await Promise.all([client.compare(base.id, cold.id), client.interventions(cold.id)]);
      setResult({asset, baseline, cold: trial, compare: compare.data, plan: plan.data, series});
    } catch (e) { setError(message(e)); }
    setBusy(false);
  }

  // Fresh readings: the LAB virtual stream publishes one synthetic sample per channel each 60 s.
  // The backend holds a sensor SUSPECT until enough consecutive fresh samples arrive (its own
  // recovery rule), so a forecast becomes possible only after real elapsed time. Nothing is faked.
  async function feed(on: boolean) {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const stream = (await client.streams()).data.items.find(s => s.state === 'PAUSED' || s.state === 'RUNNING');
      if (!stream) throw new Error('none');
      if (on && stream.state === 'PAUSED') await client.streamAction(stream.id, 'resume', stream.version);
      if (!on && stream.state === 'RUNNING') await client.streamAction(stream.id, 'pause', stream.version);
      setFeeding(on ? stream.id : undefined);
      if (on) await pulse(stream.id);
    } catch (e) {
      setError(e instanceof ApiError ? message(e) : 'No paused or running LAB virtual stream to read from.');
    }
    setBusy(false);
  }
  async function pulse(id: string) {
    try {
      await client.tick(id);
      const asset = refused?.asset ?? target ?? fallback;
      if (asset) {
        const state = (await client.twin(asset)).data as {diagnostics?: Record<string, {status: string; reasons?: string[]}>};
        setHealth(Object.entries(state.diagnostics ?? {}).filter(([k]) => INPUTS.includes(k))
          .map(([k, d]) => `${k} ${d.status}${d.reasons?.length ? ' (' + d.reasons.join(', ') + ')' : ''}`));
      }
      setFresh(`Last LAB frame request ${utcNow().slice(11, 19)} UTC`);
    } catch (e) { setError(message(e)); }
  }
  pulseRef.current = pulse;
  useEffect(() => {
    if (!feeding) return;
    const timer = setInterval(() => { void pulseRef.current(feeding); }, 15000);
    return () => clearInterval(timer);
  }, [feeding]);
  useEffect(() => () => {
    // Leaving the panel pauses the LAB feed it started.
    if (feedingRef.current) void client.streams().then(({data}) => {
      const s = data.items.find(x => x.id === feedingRef.current && x.state === 'RUNNING');
      if (s) void client.streamAction(s.id, 'pause', s.version);
    }).catch(() => {});
  }, [client]);
  feedingRef.current = feeding;

  if (!declared) return <section className="forecast" aria-label="Physics forecast">
    <h3><FlaskConical size={16}/> Physics forecast and interventions</h3>
    <p>Needs an active extreme-weather declaration by the duty supervisor (Overview · Weather & exposure).
      Monitoring and the exploratory twin do not need one.</p>
  </section>;
  if (!isDuty) return <section className="forecast" aria-label="Physics forecast">
    <h3><FlaskConical size={16}/> Physics forecast and interventions</h3>
    <p>Declared. Only the duty supervisor can run backend forecast simulations.</p>
  </section>;

  const before = result?.compare.baseline as ComponentState | undefined;
  const after = result?.compare.trial as ComponentState | undefined;
  const options = (result?.plan.options ?? []) as unknown as Option[];
  const expired = result?.plan.invalidation_reasons ?? [];
  return <section className="forecast" aria-label="Physics forecast">
    <h3><FlaskConical size={16}/> Physics forecast and interventions</h3>
    <small className="provenance">Backend component simulation · {LAB_LABEL} · model phase2-enthalpy-component-v1 ·
      {' '}{HORIZON.steps * HORIZON.dt_s / 60} min horizon · declaration {declared.eventId}. Not monitoring readings.</small>
    {!supported && !error && <p role="status">Checking which assets have a LAB parameter set…</p>}
    {supported && target && <button className="primary" disabled={busy} onClick={() => run(target)}>
      {busy ? 'Running…' : result ? <><RefreshCw size={15}/> Replan with current inputs</> : `Run physics forecast for ${assetName}`}</button>}
    {supported && !target && <>
      <p>No LAB parameter set for {assetName}{incidentAsset ? ` (${incidentAsset})` : ''}. The backend refuses a component
        forecast without one, and none is invented here.</p>
      {fallback && <button disabled={busy} onClick={() => run(fallback)}>
        {busy ? 'Running…' : `Run for ${fallback} instead (a different asset)`}</button>}
    </>}
    {refused && <div role="alert">
      <p className="amber">The backend solver returned {refused.state} for {refused.asset}. Missing or stale inputs:
        {' '}{refused.missing.length ? refused.missing.join(', ') : 'not listed'}. No values were filled in.</p>
    </div>}
    <div className="feed">
      <button disabled={busy} onClick={() => feed(!feeding)}>{feeding ? 'Pause LAB sensor feed' : 'Collect fresh LAB readings'}</button>
      <small>Synthetic virtual sensors (SIMULATED), one sample per channel per minute. The backend needs about
        two minutes of consecutive fresh samples before it trusts a sensor again.</small>
      {fresh && <small role="status">{fresh}{health.length ? ' · ' + health.join(' · ') : ''}</small>}
    </div>
    {result && before && after && <>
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
      <p>Effect of cold forcing: <b>{result.compare.effect.replaceAll('_', ' ')}</b> ({result.compare.delta_ice_kg >= 0 ? '+' : ''}{result.compare.delta_ice_kg.toFixed(3)} kg ice)</p>
      <h4>Interventions evaluated by the solver · approval {String(result.plan.approval).replaceAll('_', ' ')}</h4>
      {expired.length ? <p role="alert" className="amber">Expired: {expired.join('; ')}. Refresh inputs and replan.</p> : null}
      <ul className="options">{options.map((o, i) => <li key={i}>
        <b>{o.option.action.replaceAll('_', ' ')}{o.option.removal_kg ? ` ${o.option.removal_kg} kg` : ''}</b>
        {' · '}{(o.priority ?? 'WITHHELD').replaceAll('_', ' ')}
        {' · '}{o.ice_reduction_proxy_kg == null ? 'no numeric benefit computed' : `ice reduction proxy ${kg(o.ice_reduction_proxy_kg)}`}
        <small>{o.reason}</small>
      </li>)}</ul>
      <p>Heating: {String(result.plan.heating.status ?? 'UNAVAILABLE').replaceAll('_', ' ')}{result.plan.heating.reason ? ` · ${String(result.plan.heating.reason)}` : ''}</p>
      <small className="provenance">{String(result.plan.uncertainty ?? '')} {Array.isArray(result.plan.limitations) ? result.plan.limitations.join('; ') : ''}.
        Next: fresh readings and human verification in the Recovery monitor. This forecast is not closure evidence.</small>
    </>}
    {error && <p role="alert" className="amber">{error}</p>}
  </section>;
}
