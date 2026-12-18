import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { Analytics } from './Analytics';
import { checkpoints, clock, conditions, displayNumber, frameAt,
  type PipeAsset, type ScenarioId, type ScenarioProvider } from './scenario';
import type { FrameStats, Overlay, SectionView } from './PipeScene';
import './inspector.css';

const PipeScene = lazy(() => import('./PipeScene').then(({ PipeScene }) => ({ default: PipeScene })));

const views: Record<SectionView, string> = {
  cutaway: 'Longitudinal cutaway', transparent: 'Transparent', 'cross-section': 'Cross-section',
};
const overlays: Record<Overlay, string> = {
  flow: 'Flow', temperature: 'Temperature', pressure: 'Pressure', ice: 'Ice',
};

export interface PipeInspectorProps {
  asset: PipeAsset;
  provider: ScenarioProvider;
  onRenderReady?: (stats: FrameStats) => void;
  onRenderFrame?: () => void;
}

export function PipeInspector({ asset, provider, onRenderReady, onRenderFrame }: PipeInspectorProps) {
  // Reset the local playback when a future host swaps the selected asset.
  return <Inspector key={asset.id} asset={asset} provider={provider} onRenderReady={onRenderReady} onRenderFrame={onRenderFrame} />;
}

function Inspector({ asset, provider, onRenderReady, onRenderFrame }: PipeInspectorProps) {
  const [scenario, setScenario] = useState<ScenarioId>('cold-snap');
  const [time, setTime] = useState(60);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [view, setView] = useState<SectionView>('cutaway');
  const [overlay, setOverlay] = useState<Overlay>('flow');
  const [cameraReset, setCameraReset] = useState(0);
  const [stats, setStats] = useState<FrameStats | null>(null);
  const run = useMemo(() => provider.load(asset.id, scenario), [asset.id, provider, scenario]);
  const end = run.frames.at(-1)!.elapsedS;
  const frame = frameAt(run.frames, time);
  const { condition, observation } = frame;

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    const id = window.setInterval(() => {
      const now = performance.now();
      const delta = (now - last) * speed / 1000;
      last = now;
      setTime((value) => Math.min(value + delta, end));
    }, 33);
    return () => window.clearInterval(id);
  }, [end, playing, speed]);

  useEffect(() => {
    if (time >= end && playing) setPlaying(false);
  }, [end, playing, time]);

  const onReady = useCallback((details: FrameStats) => {
    setStats(details);
    onRenderReady?.(details);
  }, [onRenderReady]);

  function seek(value: number) {
    setPlaying(false);
    setTime(value);
  }

  function togglePlayback() {
    if (!playing && time >= end) setTime(0);
    setPlaying(!playing);
  }

  const measurements: [string, number | null, string, number?][] = [
    ['Gas flow', observation.dry_flow_actual_m3h, 'm³/h'],
    ['Inlet pressure', observation.pressure_gauge_pa, 'Pa(g)'],
    ['Outlet pressure', frame.outletGaugePa, 'Pa(g)'],
    ['Pipe wall', observation.wall_c, '°C', 1],
    ['Condensate at low point', observation.pool_depth_m === null ? null : observation.pool_depth_m * 1000, 'mm'],
    ['Ice mass', frame.iceMassKg, 'kg', 2],
  ];

  return <section className="wg-inspector" aria-label="Pipeline inspection">
    <div className="wg-heading">
      <div>
        <p className="wg-breadcrumb">Landfill <span>/</span> Gas extraction <span>/</span> Branch A</p>
        <h1>Pipeline inspection</h1>
      </div>
      <div className="wg-run-label"><strong>{run.label}</strong><span>{run.source}</span></div>
    </div>

    <div className="wg-workspace">
      <section className="wg-visual" aria-label="Interactive pipe model">
        <div className="wg-view-bar">
          <div className="wg-segments" aria-label="Engineering overlays">
            {Object.entries(overlays).map(([id, label]) =>
              <button type="button" key={id} aria-pressed={overlay === id} onClick={() => setOverlay(id as Overlay)}>{label}</button>)}
          </div>
          <div className="wg-view-actions">
            <select aria-label="Inspection view" value={view}
              onChange={(event) => setView(event.target.value as SectionView)}>
              {Object.entries(views).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
            <button type="button" className="wg-quiet" onClick={() => setCameraReset((count) => count + 1)}>Reset view</button>
          </div>
        </div>

        <div className="wg-stage" data-testid="pipe-stage" data-renderer={stats?.renderer}
          data-draw-calls={stats?.drawCalls} data-triangles={stats?.triangles}>
          <div className="wg-stage-canvas">
            <Suspense fallback={<p className="wg-render-message" role="status">Loading pipe model…</p>}>
              <PipeScene key={cameraReset} asset={asset} frame={frame} time={time} view={view} overlay={overlay} playing={playing} onReady={onReady} onRenderFrame={onRenderFrame} />
            </Suspense>
          </div>
          <div className="wg-stage-meta"><b>Station {asset.inspectionStationM.toFixed(2)} m</b>
            <span>{view === 'cross-section' ? 'Bore section' : 'Straightened inspection view'}</span>
          </div>
          <div className="wg-spec"><b>HDPE</b><span>Ø{asset.innerDiameterM * 1000} mm bore</span>
            <span>Ø{asset.outerDiameterM * 1000} mm outside</span></div>
          <div className="wg-stage-legend">
            {overlay === 'flow' && <span><i /> {view === 'cross-section' ? 'Flow overlay in longitudinal views' : 'Illustrative gas tracers'}</span>}
            {overlay === 'temperature' && <span>Asset reading · {displayNumber(observation.wall_c, 1)} {observation.wall_c !== null && '°C'}</span>}
            {overlay === 'pressure' && <span>Inlet gauge · {displayNumber(observation.pressure_gauge_pa)} {observation.pressure_gauge_pa !== null && 'Pa(g)'}</span>}
            {overlay === 'ice' && <span>Illustrative ice distribution · {displayNumber(frame.iceMassKg, 2)} {frame.iceMassKg !== null && 'kg'}</span>}
          </div>
        </div>

        <div className="wg-condition-bar" aria-label="Scenario checkpoints">
          {checkpoints.map(({ time: checkpoint, condition: state }) =>
            <button key={state} type="button" aria-pressed={condition === state} onClick={() => seek(checkpoint)}>
              <span>{clock(checkpoint)}</span>{conditions[state]}
            </button>)}
        </div>
      </section>

      <aside className="wg-detail" aria-label="Asset readings and scenario">
        <p className="wg-asset-id">{asset.id}</p>
        <h2>{asset.name}</h2>
        <div className={`wg-condition wg-condition--${condition}`} data-testid="pipe-condition"><i />{conditions[condition]}</div>
        <dl className="wg-readings">
          {measurements.map(([label, value, unit, digits]) =>
            <div key={label}><dt>{label}</dt><dd>{displayNumber(value, digits)}
              {value !== null && <span> {unit}</span>}
            </dd></div>)}
        </dl>
        <label className="wg-field">Scenario
          <select aria-label="Scenario" value={scenario} onChange={(event) => { setScenario(event.target.value as ScenarioId); seek(60); }}>
            <option value="cold-snap">Cold snap &amp; recovery</option>
            <option value="sensor-dropout">Sensor dropout</option>
          </select>
        </label>
        <p className="wg-detail-note">Ice shape is illustrative. Obstruction and failure risk are unavailable.</p>
      </aside>
    </div>

    <div className="wg-playback">
      <button type="button" className="wg-play" onClick={togglePlayback}
        aria-label={playing ? 'Pause playback' : 'Play scenario'}><span aria-hidden="true" className={playing ? 'wg-pause-icon' : 'wg-play-icon'} /></button>
      <output className="wg-time" data-testid="clock">{clock(time)} <span>/ {clock(end)}</span></output>
      <input aria-label="Playback position" type="range" min={0} max={end} step={1} value={Math.floor(time)}
        onChange={(event) => seek(Number(event.target.value))} />
      <select aria-label="Playback speed" value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>
        <option value={1}>1×</option><option value={2}>2×</option><option value={4}>4×</option>
      </select>
    </div>
    <Analytics frames={run.frames} time={frame.elapsedS} />
  </section>;
}
