import { Component, lazy, Suspense, useState, type ReactNode, type ComponentType } from 'react';
import { Activity, Bell, BriefcaseBusiness, Box, ChevronRight, CircleAlert, ExternalLink,
  History, LayoutDashboard, LogOut, Menu, Snowflake, X } from 'lucide-react';
import { assets } from '../landfill/site';
import replay from './replay.json';
import CloudHeader, { type CloudEvent } from './CloudHeader';

const Metrics = lazy(() => import('./Metrics'));
import { contextFor, labLink, replayFacility, selectionProps, type EmbeddedProps, type TwinContext } from './twinContext';
import type { Asset } from '../landfill/site';
import { ForecastPanel, useWeather, WeatherControl } from './Forecast';

type Launch = {cloud?:CloudEvent; context:TwinContext; originTab:number; originalAsset:string; filter:string};
type HostProps = {
  active:boolean;
  context:TwinContext; selected:Asset; onPick:(id:string)=>void; intro:boolean;
  onReady:()=>void; onReturn:()=>void; incident:boolean;
};

// CHANDRINI / NEXT AGENT: 2.3C exports DigitalTwin from the barrel. The older
// dashboard bundle lacks this export; keep its read-only preview until integration.
const TwinModule = lazy(async () => {
  const module = await import('../digital-twin');
  const Twin: ComponentType<EmbeddedProps> | undefined = Reflect.get(module, 'DigitalTwin');
  if (Twin) {
    return {default: function Integrated({active, context, selected, onPick, onReturn}:HostProps) {
      if (!active) return null;
      const props = selectionProps(context);
      if (context.facilityId !== replayFacility || !selected.backendId) {
        return <p role="status">No approved twin mapping for this facility or asset.</p>;
      }
      if (context.scenarioId && !props.scenario) return <p role="status">Scenario mapping unavailable.</p>;
      return <div className="embedded-twin">
        <Twin {...props} selectedAssetId={selected.id} onAssetSelect={onPick}
          onNavigate={(_, id) => { if (!id || id === context.incidentId) onReturn(); }} />
      </div>;
    }};
  }
  const {default: Viewport} = await import('./FacilityViewport');
  return {default: function Preview({active, selected, onPick, intro, onReady, incident}:HostProps) {
    return <section hidden={!active} className={active ? 'scene' : 'parked-preview'} aria-label="3D facility">
      <Viewport selected={selected} onPick={onPick} intro={intro} onReady={onReady} incident={incident}/>
    </section>;
  }};
});
const tabs = ['Overview', 'My workstation', 'Alerts', 'Active incidents', 'Recovery monitor', 'Incident history'];
const icons = [LayoutDashboard, BriefcaseBusiness, Bell, CircleAlert, Activity, History];
const example = replay.reviewExample;
const titles: Record<string,string> = {
  'header-pressure_gauge_pa': 'Header pressure change',
  'branch-b-wall_c': 'Missing wall temperature',
  'trap-a-pump_running': 'Trap pump alarm'
};
const fields = [
  ['pressure_gauge_pa', 'Gauge pressure', 'Pa'],
  ['wall_c', 'Pipe wall', '°C'],
  ['dry_flow_actual_m3h', 'Dry flow · actual', 'm³/h'],
  ['methane_dry_fraction', 'Dry methane', '%'],
  ['pool_depth_m', 'Pool depth', 'm']
] as const;
const nameOf = (id: string) => assets.find(item => item.id === id)?.name || id;
const time = (s: string) => s.slice(11, 16);
const display = (value: number | null | undefined, unit: string) => value == null ? 'Unavailable' :
  `${unit === '%' ? +(value * 100).toFixed(3) : value} ${unit}`;

class SceneBoundary extends Component<{children: ReactNode}, {failed: boolean}> {
  state = {failed:false};
  static getDerivedStateFromError() { return {failed:true}; }
  render() {
    return this.state.failed ? <div className="fallback" role="status">
      <Box size={36}/><b>3D view unavailable</b>Open the monitoring replay below to choose an asset. Monitoring still works.
    </div> : this.props.children;
  }
}

type Props = {
  inputs: {site: string; place: string; wind: number; tAir: number; insMm: number; diameterIn: number};
  operator: string;
  exit: () => void;
};

export default function Dashboard({ inputs, operator, exit }: Props) {
  const [tab, setTab] = useState(0);
  const [menu, setMenu] = useState(false);
  const [launch, setLaunch] = useState<Launch>();
  const simulation = !!launch;
  const [visitedTwin, setVisitedTwin] = useState(false);
  const [caseId, setCaseId] = useState<string>();
  const [drafts, setDrafts] = useState<Record<string,string>>({});
  const [intro, setIntro] = useState(() => !matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [assetId, pick] = useState('header');
  const [acked, setAcked] = useState<string[]>([]);
  const [notes, setNotes] = useState<Record<string, string[]>>({});
  const [filter, setFilter] = useState('All');
  const [review, setReview] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const selected = assets.find(a => a.id === assetId)!;
  const role = replay.assignments.find(r => r.subject === operator)!;
  const weather = useWeather(role.department === 'supervision');
  const registry = replay.registry[assetId as keyof typeof replay.registry];
  const incident = replay.alerts.find(item => item.asset === assetId && item.id === caseId)
    ?? replay.alerts.find(item => item.asset === assetId);
  const currentContext = contextFor(replayFacility, assetId, incident);
  function selectAsset(id:string) {
    if (!assets.some(asset => asset.id === id)) return;
    setCaseId(undefined);
    pick(id);
  }
  const unread = replay.alerts.filter(item => !acked.includes(item.id)).length;
  const samples = replay.history.filter(s => s.asset === assetId);
  const isExample = assetId === 'header' && review;
  const readings = isExample ? example.samples : samples;
  const observation = assetId === replay.observation.asset_id ? replay.observation : null;
  const observed = observation?.observed_at || readings.at(-1)?.at;
  const state = (id:string) => review && id === example.id ? example.case.state : acked.includes(id) ? 'ACKNOWLEDGED' : 'OPEN';
  const assigned = (id:string) => replay.alerts.find(item => item.id === id)?.owner === operator;
  const scoped = replay.alerts.filter(item => {
    if (tab === 1) return item.owner === operator;
    if (filter === 'My sector') return role.sector === '*' || item.sectors.includes(role.sector);
    if (filter === 'Shared') return item.sectors.length > 1;
    if (filter === 'Unacknowledged') return !acked.includes(item.id);
    return true;
  });
  const go = (index:number) => {
    setMenu(false);
    setFilter('All');
    setTab(index);
    setLaunch(undefined);
    if (index === 1) {
      const first = replay.alerts.find(item => item.owner === operator);
      if (first) pick(first.asset);
    }
    if (index === 4 && !incident) pick('header');
    window.scrollTo(0, 0);
  };
  function returnFromTwin() {
    if (!launch) return;
    setTab(launch.originTab);
    setFilter(launch.filter);
    if (launch.cloud) {
      pick(launch.originalAsset);
      setCaseId(undefined);
    } else if (launch.originTab !== 0) {
      pick(launch.originalAsset);
      setCaseId(launch.context.incidentId);
    }
    setMenu(false);
    setLaunch(undefined);
    window.scrollTo(0, 0);
  }
  function toggleSimulation() {
    if (launch) return returnFromTwin();
    setVisitedTwin(true);
    setLaunch({context:currentContext, originTab:tab, originalAsset:assetId, filter});
    setTab(0);
    setMenu(false);
    window.scrollTo(0, 0);
  }
  const simulationToggle = <button className="sim-toggle" aria-pressed={simulation} onClick={toggleSimulation}>
    {simulation ? <LayoutDashboard size={18}/> : <Box size={18}/>}
    {!launch ? 'View Simulation' : launch.originTab === 3 ? 'Back to Incident' :
      launch.originTab === 4 ? 'Back to Recovery' : 'Back to Dashboard'}
  </button>;
  function openCase(id: string) {
    const item = replay.alerts.find(alert => alert.id === id);
    if (!item) return;
    pick(item.asset);
    setCaseId(item.id);
    go(3);
  }
  function inspectCloud(cloud:CloudEvent) {
    const context = contextFor(cloud.facility, cloud.asset, {id:cloud.incident, asset:cloud.asset});
    setVisitedTwin(true);
    setLaunch({cloud, context, originTab:tab, originalAsset:assetId, filter});
    setCaseId(cloud.incident);
    pick(cloud.asset);
    setTab(0);
    setMenu(false);
    window.scrollTo(0, 0);
  }
  const link = labLink(currentContext);
  const queue = <section className="queue">
    <div className="section-head"><div className="head-title"><h2>{tab === 1 ? 'Assigned to me' : tab === 2 ? 'Alert outbox' : tab === 0 ? 'Notifications' : 'Active incidents'}</h2>
      <span className="replay-tag" title="Incidents come from a precomputed local replay, not from the backend case API.">Simulated replay</span></div>
      {tab === 0 ? <button onClick={() => go(3)}>View all <ChevronRight size={15}/></button> : tab !== 1 &&
        <select aria-label="Incident filter" value={filter} onChange={e => setFilter(e.target.value)}>
          {['All','My sector','Shared','Unacknowledged'].map(f => <option key={f}>{f}</option>)}
        </select>}
    </div>
    {!scoped.length && <p>No matching incidents.</p>}
    {scoped.map(item => <button className="case-row" key={item.id} aria-pressed={item.asset === assetId} onClick={() => openCase(item.id)}>
      <CircleAlert size={17}/><span><b>{titles[item.sensor]}</b>
        <small>{item.id} · {item.owner} · {item.sectors.join(' + ')}</small>
        {tab === 2 && <small>Local outbox: {item.recipients.join(', ')}</small>}
      </span><small>{time(item.at)} UTC <br/>{state(item.id).replaceAll('_',' ')}</small>
    </button>)}
  </section>;
  const inspector = <aside className="inspect">
    <div className="eyebrow">Asset inspector</div>
    <select aria-label="Selected asset" value={assetId} onChange={e => selectAsset(e.target.value)}>
      {assets.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
    </select>
    <p className="mono">{assetId} · {selected.system}</p>
    <p className={incident ? 'amber' : ''}>{incident ? titles[incident.sensor] : 'Condition unavailable'}</p>
    {registry ? <p>Lead: {registry.lead} · Sectors: {registry.sectors.join(', ')}</p> : <p>Illustrative only · no backend ID</p>}
    <dl>{fields.map(([key, label, unit]) => {
      const value = observation ? observation[key] : readings.filter(item => item.field === key).at(-1)?.value;
      return <div key={key}><dt>{label}</dt><dd>{display(typeof value === 'number' ? value : null, unit)}</dd></div>;
    })}
      {assetId === 'trap-a' && <div><dt>Pump report</dt><dd>{samples.at(-1)?.value === false ? 'OFF' : 'Unavailable'}</dd></div>}
    </dl>
    <small className="provenance">{observation ? 'Synthetic contract sample · ' + observation.run_id + ' · not a field observation'
      : 'Monitoring replay · precomputed synthetic samples, not live'}<br/>
      {observed ? observed.replace('T', ' ').replace('Z',' UTC') : 'No observation'}
    </small>
    <small className="provenance">Missing readings stay Unavailable; they are never filled from the simulation.
      Historical observations (Hansville archive) are not shown on this dashboard.</small>
    {incident && <button className="primary wide" onClick={() => openCase(incident.id)}>Inspect {incident.id} <ChevronRight size={16}/></button>}
    {selected.backendId && <a href={link} target="_blank" rel="noopener noreferrer">Open in Digital Twin <ExternalLink size={14}/></a>}
    {selected.backendId && <small>Opens the separate synthetic lab focused on {selected.name}{incident ? ' and ' + incident.id : ''}. Component simulation only.</small>}
  </aside>;
  const record = incident && <section className="record">
    <div className="eyebrow">{incident.id} · {state(incident.id).replaceAll('_',' ')} · <span className="replay-tag">Simulated replay</span></div>
    <h2>{titles[incident.sensor]}</h2>
    <p>{nameOf(assetId)} · {incident.owner} · {time(incident.at)} UTC</p>
    <button className="case-simulation" onClick={toggleSimulation}><Box size={16}/>Inspect {assetId} in simulation</button>
    <p>Lead sector {registry.lead}. Affected: {incident.sectors.join(', ')}. Acknowledgement is not resolution.</p>
    {!acked.includes(incident.id) && (assigned(incident.id) ?
      <button className="primary" onClick={() => setAcked([...acked,incident.id])}>Acknowledge locally</button> :
      <p>Only {incident.owner} can acknowledge this demo case.</p>)}
    {notes[incident.id]?.map((note,i) => <p key={i}>{note}</p>)}
    {assigned(incident.id) && acked.includes(incident.id) && <form onSubmit={event => {
      event.preventDefault();
      const note = event.currentTarget.finding.value.trim();
      if (!note) return;
      const line = `${new Date().toISOString()} · ${operator} · ${note}`;
      setNotes({...notes, [incident.id]: [...(notes[incident.id] || []), line]});
      setDrafts({...drafts, [incident.id]:''});
    }} key={incident.id}>
      <label>Local inspection or maintenance note<input name="finding" maxLength={300} required
        value={drafts[incident.id] ?? ''} onChange={e => setDrafts({...drafts,[incident.id]:e.target.value})} /></label>
      <button>Record note</button>
    </form>}
    {tab === 3 && <ForecastPanel weather={weather} assetId={assetId} assetName={nameOf(assetId)}/>}
    {tab !== 4 && <button onClick={() => go(4)}>Review recovery evidence</button>}
    {tab === 4 && <>
      <h3>Recovery evidence</h3>
      {incident.id !== example.id ? <p>No eligible recovery sample. Keep open for investigation.</p> :
        isExample ? <p>Replayed {example.case.review.inspection} · 00:04 UTC. Human verification pending.</p> :
        assigned(incident.id) && acked.includes(incident.id) ? <>
          <p>Load the separate precomputed Phase 1 inspection and synchronized samples. This does not evaluate your notes.</p>
          <button onClick={() => setReview(true)}>Replay synthetic review</button>
        </> : <p>Awaiting lead acknowledgement and inspection evidence.</p>}
      <p>Fresh readings and human confirmation are required. This replay cannot verify freshness or close incidents.</p>
    </>}
  </section>;
  return <div className="monitor" onKeyDown={e => { if (e.key === 'Escape') setMenu(false); }}>
    <header className="mast">
      <button className="mobile-nav" aria-label="Menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X/> : <Menu/>}</button>
      <strong><span className="mark">W</span> WinterGuard</strong>
      <span className="facility">{inputs.site} · {inputs.place}</span>
      <span className="synthetic">Synthetic demo</span>
      <button aria-label="Alerts" onClick={() => go(2)}><Bell size={17}/>{unread}</button>
      <span className="user">{operator}</span>
    </header>
    <nav className={menu ? 'rail opened' : 'rail'} aria-label="Operator">
      <div className="eyebrow">Operations</div>
      {tabs.map((item,index) => {
        const Icon = icons[index];
        return <button key={item} onClick={() => go(index)} aria-current={!simulation && tab === index ? 'page' : undefined}>
          <Icon size={17}/>{item}</button>;
      })}
      <div className="eyebrow">Engineering</div>
      {simulationToggle}
      <a href="/simulation-lab/landfill" target="_blank" rel="noopener noreferrer"><Box size={17}/>Simulation Lab <ExternalLink size={13}/></a>
      <button className="exit" onClick={exit}><LogOut size={17}/>End session</button>
    </nav>
    <main className="control">
      <div className="summary">
        <div><h1>{simulation ? 'Pipeline simulation' : tab === 0 ? 'Facility overview' : tabs[tab]}</h1><small>01 Jan 2026 · UTC replay · {role.department} / {role.sector}</small></div>
        <div><b>{replay.alerts.length}</b> Active incidents</div>
        <div><b>{unread}</b> Unacknowledged</div>
        <span className={weather.declared ? 'declared' : undefined}><Snowflake size={16}/>
          {weather.declared ? 'Extreme weather declared' : 'Normal mode'}</span>
      </div>
      <div className="compact-toggle">{simulationToggle}</div>
      <div className={simulation ? 'workspace engineering' : tab === 0 ? 'workspace overview-grid'
        : inspectorOpen ? 'workspace' : 'workspace inspector-collapsed'}>
        <div className="panels">
          {!launch && [0,2,3].includes(tab) && <CloudHeader operator={operator} inspect={inspectCloud}/>}
          {launch && <div className="twin-context" role="status">
            <b>Component simulation · {launch.context.facilityId}</b>
            <span>{launch.context.incidentId ?? 'Asset inspection'} · {launch.context.assetId}</span>
            {launch.cloud && <span style={{overflowWrap:'anywhere'}}>AWS replay · Run {launch.cloud.run} · Header {launch.cloud.finalPa} Pa gauge · +{launch.cloud.deltaPa} Pa in {launch.cloud.seconds} s</span>}
            <small>Values below are simulated, not monitoring readings. No operational writes. Monitoring replay is hidden while you inspect.</small>
          </div>}
          {/* Keep the on-demand legacy preview stable across visits. A full 2.3C run unmounts on exit. */}
          {visitedTwin && <div hidden={!simulation} className="twin-slot">
            <SceneBoundary><Suspense fallback={<div className="fallback">Loading terrain…</div>}>
              <TwinModule active={simulation} context={launch?.context ?? currentContext}
                selected={selected} onPick={selectAsset} onReturn={returnFromTwin}
                intro={intro && launch?.originTab === 0} onReady={() => setIntro(false)} incident={!!incident}/>
            </Suspense></SceneBoundary>
          </div>}
          {tab === 0 ? <>
            {launch ? null : <Suspense fallback={<p role="status">Loading metrics…</p>}>
              <Metrics review={review} go={go} acked={acked} />
            </Suspense>}
            <div className="below">{queue}<section className="weather"><h2>Weather & exposure</h2>
              <p><Snowflake size={18}/> {inputs.tAir} °C &nbsp;·&nbsp; {inputs.wind} m/s</p>
              <small>Scenario inputs only · {inputs.diameterIn} in / {inputs.insMm} mm insulation</small>
              <WeatherControl weather={weather} tAir={inputs.tAir} wind={inputs.wind}/>
              <small>Replay history: declaration cleared at {time(replay.clear)} UTC. Incidents remain open.</small>
            </section></div>
          </> : tab === 5 ? <section className="record"><h2>Local incident history</h2>
            {replay.alerts.map(item => <div key={item.id}><p>{item.at} · {item.owner} · {titles[item.sensor]} · {state(item.id)}</p>
              {notes[item.id]?.map((note,i) => <p key={i}>{note}</p>)}</div>)}
            <p>{replay.clear} · Weather declaration cleared. No incidents closed.</p>
          </section> : <>{queue}{(tab === 3 || tab === 4) && (record || <p>Select an incident to inspect its evidence.</p>)}</>}
        </div>
        {simulation ? <details key="monitoring" className="inspect-fold monitoring-fold">
          <summary>Monitoring replay · {selected.name} (hidden during engineering inspection)</summary>{inspector}
        </details> : tab === 0 ? <details key="overview" className="inspect-fold">
          <summary>Asset inspector · {selected.name}</summary>{inspector}
        </details> : <details key="side" className="side-fold" open={inspectorOpen}
          onToggle={e => setInspectorOpen(e.currentTarget.open)}>
          <summary aria-label={inspectorOpen ? 'Collapse asset inspector' : 'Expand asset inspector'}>
            {inspectorOpen ? 'Asset inspector' : 'Inspector'}</summary>{inspector}
        </details>}
      </div>
    </main>
  </div>;
}
