import {grade,peak,scales,value,type Mode,type Network} from './network'
import type {Asset} from './site'
import {useEnhanced} from '../digital-twin/vector/mode'
import {PhaseSection} from '../digital-twin/vector/PhaseSection'
import {Rail} from '../digital-twin/vector/Rail'

const num=(v:number)=>Number.isFinite(v)?v.toFixed(2):'Unavailable'
export function Panel({net,asset,t,pin,setPin,inspect,mode}:{net:Network;asset:Asset;t:number;pin:number;setPin:(i:number)=>void;inspect:()=>void;mode:Mode}){
  const s=net.series[asset.id]
  const enhanced=useEnhanced()
  const reading=net.observations[asset.id]?.[t]
  const connection=asset.ends??net.geometry.filter(p=>p.ends?.includes(asset.id)||asset.id==='trap-a'&&p.id==='branch-a').map(a=>a.name)
  if(!s)return <div className="net-extra">{asset.name} · {connection.join(' / ')} · State {reading?.state??'unavailable'} · Fault {reading?.fault??'unavailable'} · Level {reading?.levelM==null?'unavailable':reading.levelM+' m'}</div>
  const f=s.run.frames[t]
  const worst=peak(s,t)
  const level=grade(s.severity[t][worst],net.limits)
  const connected=connection.join(' → ')
  const status=!Number.isFinite(f.flowM3h)?'Unavailable':f.flowM3h===0?'No flow':f.flowM3h>0?'Forward':'Reverse'
  return <aside className={'net-panel'+(enhanced?' vx-scroll':'')}>
    <div className="net-title"><b>{asset.name}</b><span>{status} · {f.elapsedS/60} min</span></div>
    <small>{connected} · {s.run.source}</small>
    <button className="net-peak" data-level={level} onClick={()=>setPin(worst)}>
      {level==='Normal'||level==='Unavailable'?'Risk '+level:level+' · '+num(s.run.edge.distance[worst])+' m · peak '+num(s.severity[t][worst])+'%'}
    </button>
    <label>Station · {num(s.run.edge.distance[pin])} m<input aria-label="Network station" type="range" min={0} max={s.run.config.cells-1} value={pin} onChange={e=>setPin(+e.target.value)}/></label>
    <dl>
      {(Object.keys(scales) as Mode[]).map(key=>{
        const n=value(s,t,pin,key)
        return <div key={key} className={mode===key?'current':''}><dt>{scales[key][0]}</dt><dd>{num(n)} {Number.isFinite(n)&&scales[key][1]}</dd></div>
      })}
      <div><dt>Occupied bore</dt><dd>{num(f.values.fraction[pin]*100)} %</dd></div>
    </dl>
    {enhanced&&<><PhaseSection run={s.run} frame={f} index={pin} label={asset.name}/><Rail frame={f} index={pin}/></>}
    <button className="net-open" onClick={inspect}>Open Detailed Inspection</button>
    <details><summary>Forecast &amp; interventions</summary>
      <p>Restriction · {reading?.forecast??'Unavailable'}<br/>Time to critical · {reading?.timeToCriticalS==null?'Unavailable':reading.timeToCriticalS+' s'}<br/>
      Proposal · {reading?.proposal??'Unavailable'}<br/>Projected recovery · {reading?.recovery??'Unavailable'}<br/>Comparison · {reading?.comparison??'Unavailable'}</p>
      <button disabled>What-if unavailable</button>
    </details>
  </aside>
}
