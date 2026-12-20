import type {Network,Scenario} from '../../landfill/network'

export type Evidence='computed'|'replayed'|'illustrative'|'unsupported'
export interface Preset {id:string;title:string;scenario:Scenario;minute:number;asset:string;pin:number}
export const presets:Preset[]=[
  {id:'adaptive',title:'Adaptive automation',scenario:'Cold snap',minute:200,asset:'branch-a',pin:60},
  {id:'fallback',title:'Fault-tolerant conservative heating',scenario:'Missing data',minute:155,asset:'branch-a',pin:60},
  {id:'cascade',title:'Shutdown-induced freeze cascade',scenario:'Stopped',minute:155,asset:'branch-a',pin:60},
  {id:'recovery',title:'False recovery detection',scenario:'Cold snap',minute:240,asset:'branch-a',pin:60},
]
const labels:Record<Evidence,string>={computed:'COMPUTED',replayed:'REPLAYED',illustrative:'ILLUSTRATIVE',unsupported:'NOT DEMONSTRATED'}
const f2=(n:number,d=2)=>Number.isFinite(n)?n.toFixed(d):'Unavailable'
// Display thresholds for the advisory check. Assumed for the demonstration, not calibrated.
export const recoveryThresholds={flowRatio:.95,wallC:.5,iceKg:1e-6,depthM:.001}

/** Four-signal recovery check over the existing simulated frame of one pipe (recovery_rules.json signal set). */
export function recoveryCheck(net:Network,id:string,t:number,station:number){
  const run=net.series[id]?.run
  if(!run)return null
  const f=run.frames[t],v=f.values,base=run.frames[0].flowM3h
  const argmax=(a:Float64Array)=>a.reduce((b,x,i)=>x>a[b]?i:b,0)
  const ice=argmax(v.iceKg),pool=argmax(v.depthM)
  const wallC=v.wallC[station]
  const ratio=f.flowM3h/base
  const signals={
    flow:Number.isFinite(ratio)&&ratio>=recoveryThresholds.flowRatio,
    wall:Number.isFinite(wallC)&&wallC>recoveryThresholds.wallC,
    pressure:v.pressurePa.every(Number.isFinite),
    pool:Number.isFinite(v.depthM[pool])&&v.depthM[pool]<recoveryThresholds.depthM,
  }
  const iceClear=Number.isFinite(v.iceKg[ice])&&v.iceKg[ice]<recoveryThresholds.iceKg
  const known=[ratio,wallC,v.iceKg[ice],v.depthM[pool]].every(Number.isFinite)&&signals.pressure
  const verdict=!known?'Unavailable · signals missing, no verdict':
    signals.flow&&signals.wall&&signals.pool?(iceClear?'All signals clear (simulated) · ready for human review':
      'FALSE RECOVERY · the four signals pass, but simulated ice remains in the pipe'):
    signals.flow?'Apparent recovery NOT verified · flow looks normal but the pipe is not clear':'Not recovered'
  return {ratio,wallC,station:station+1,ice:{kg:v.iceKg[ice],cell:ice+1,at:run.edge.distance[ice]},pool:{mm:v.depthM[pool]*1000,cell:pool+1},signals,iceClear,verdict}
}

function Line({kind,children}:{kind:Evidence;children:React.ReactNode}){
  return <li><span className={'vx-badge '+kind}>{labels[kind]}</span>{children}</li>
}
/** Evidence card. States only what the current frame and implementation support. */
export function Evidence({preset,net,t}:{preset:Preset;net:Network;t:number}){
  const a=net.series['branch-a'],run=a?.run
  if(!run)return null
  const f=run.frames[t],c=run.config,start=Math.round(c.heaterStartS/c.snapshotS)
  const v=f.values,h=run.frames[start]?.values,i=preset.pin
  let body:React.ReactNode=null
  if(preset.id==='adaptive')body=<ul>
    <Line kind="computed">Scheduled heating from {c.heaterStartS/60} min with drainage, solved by the existing reduced-order model. Now: heater {f2(f.heaterWh,0)} Wh, drained {f2(f.drainedKg)} kg, cell {i+1} ice {f2(v.iceKg[i],3)} kg (was {f2(h?.iceKg[i]??NaN,3)} kg at heater start), flow {f2(f.flowM3h,1)} m³/h.</Line>
    <Line kind="unsupported">Adaptive re-selection when an intervention fails is not implemented in the twin. The heater start is a fixed configuration, not a feedback decision.</Line></ul>
  if(preset.id==='fallback')body=<ul>
    <Line kind="illustrative">Synthetic override withholds every reading. The twin shows each as Unavailable and substitutes nothing (flow {f2(f.flowM3h)}, wall {f2(v.wallC[i])} °C).</Line>
    <Line kind="unsupported">A conservative heating decision under sensor loss is not computed in the twin. Backend sensor diagnostics are merged in this build but not yet wired into the twin.</Line></ul>
  if(preset.id==='cascade')body=<ul>
    <Line kind="illustrative">Flow set to zero by synthetic override: {Object.entries(net.series).map(([id,s])=>id+' '+f2(s.run.frames[t].flowM3h,0)+' m³/h').join(' · ')}. Thermal and phase state are copied from Cold snap, not re-simulated.</Line>
    <Line kind="unsupported">Shutdown-induced cooling and its spread across the network are not demonstrated here.</Line></ul>
  if(preset.id==='recovery'){
    const r=recoveryCheck(net,'branch-a',t,i)!
    const tick=(ok:boolean)=>ok?'✓':'✗'
    body=<ul>
      <Line kind="computed">Advisory four-signal check on the simulated Branch A frame. No automatic closure.
        <br/>{tick(r.signals.flow)} Flow {f2(r.ratio*100,1)} % of pre-event · {tick(r.signals.wall)} wall at cell {r.station} (low point) {f2(r.wallC)} °C · {tick(r.signals.pressure)} pressure available · {tick(r.signals.pool)} deepest pool {f2(r.pool.mm,1)} mm (cell {r.pool.cell})
        <br/>{tick(r.iceClear)} Twin inventory: largest remaining ice {f2(r.ice.kg,3)} kg at cell {r.ice.cell} ({f2(r.ice.at)} m). Model state, not a measured signal.
        <br/><b data-testid="recovery-verdict">{r.verdict}</b></Line>
      <Line kind="unsupported">Gas-composition verification (CH₄) is not available in the twin.</Line></ul>
  }
  return <section className="vx-evidence" data-testid="novelty-evidence" aria-live="polite">
    <h3>{preset.title} · {preset.scenario} · {f.elapsedS/60} min</h3>
    {body}
    <small>Synthetic LAB network · teaching scenario · not Hansville data · thresholds are display assumptions</small>
  </section>
}
