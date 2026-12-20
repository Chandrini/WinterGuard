import {useEnhanced,pipeViewFromUrl} from '../vector/mode'
import {PhaseSection} from '../vector/PhaseSection'
import {useTimeline,type Timeline} from '../../landfill/clock'
import {lazy,Suspense,useCallback,useEffect,useMemo,useRef,useState} from 'react'
import {init,use} from 'echarts/core'
import {LineChart} from 'echarts/charts'
import {GridComponent,TooltipComponent,MarkLineComponent} from 'echarts/components'
import {CanvasRenderer} from 'echarts/renderers'
import {branchA,clock as formatTime,mockScenarioProvider} from '../scenario'
import type {SectionView} from '../PipeScene'
import {defaults,longPipe,validate,type Config,type SpatialProvider,type SpatialRun} from './model'
import {quantities,scaleValue,type Field} from './passage'
import './lab.css'
use([LineChart,GridComponent,TooltipComponent,MarkLineComponent,CanvasRenderer])
const Scene=lazy(()=>import('../PipeScene').then(m=>({default:m.PipeScene})))
const Profile=lazy(()=>import('../vector/ProfileView').then(m=>({default:m.ProfileView})))
const reference=mockScenarioProvider.load('branch-a','cold-snap').frames[0]
export const local:SpatialProvider={
  run(config,signal){
    return new Promise((resolve,reject)=>{
      const worker=new Worker(new URL('./worker.ts',import.meta.url),{type:'module'})
      signal.addEventListener('abort',()=>{worker.terminate();reject(Error('Cancelled'))},{once:true})
      worker.onmessage=({data})=>{
        worker.terminate()
        if(data.error) reject(Error(data.error))
        else resolve(data.run)
      }
      worker.onerror=event=>{ worker.terminate();reject(Error(event.message)) }
      worker.postMessage(config)
    })
  }
}
const presets:Record<string,Config>={
  'Freeze & recovery':defaults,
  'Dry operation':{...defaults,ambientC:5,feedKgS:0,heaterW:0},
  'Cooling & pooling':{...defaults,ambientC:2,heaterW:0},
  'Wall frost assumption':{...defaults,wallDeposit:true},
  'Severe restriction':{...defaults,feedKgS:.0026},
  'Heating unavailable':{...defaults,heaterW:0},
  'Multiple sags · 100 ft':longPipe,
}
function num(value:number,digits=2){return Number.isFinite(value)?value.toFixed(digits):'Unavailable'}
function Configuration({draft,change,run}:{draft:string;change:(s:string)=>void;run:()=>void}){
  const [issue,setIssue]=useState('')
  const config=useMemo(()=>{try{const c=JSON.parse(draft);validate(c);return c as Config}catch{return null}},[draft])
  function download(){
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([draft],{type:'application/json'}))
    a.download='winterguard-v1.json'
    a.click()
    URL.revokeObjectURL(a.href)
  }
  return <details className="sp-config"><summary>Advanced configuration · synthetic inputs v1</summary>
    <div className="sp-edit">
      <div><p>SI units · assumed inputs. Valid changes rerun automatically.</p>
      <textarea aria-label="Configuration JSON" spellCheck={false} value={draft} onChange={e=>change(e.target.value)}/></div>
      <div className="sp-fields">
        {([['ambientC','Ambient °C'],['heaterW','Delivered heat W'],['drainKgS','Drain kg/s'],['feedKgS','Condensate kg/s'],
          ['diameterM','Bore m'],['outerM','Outside m'],['cells','Cells'],['bandwidthM','Gaussian σ m']] as const).map(([key,label])=>
          <label key={key}>{label}<input type="number" step="any" defaultValue={config?.[key]}
            key={String(config?.[key])} onBlur={e=>{if(config&&e.target.value!=='')change(JSON.stringify({...config,[key]:Number(e.target.value)},null,2))}}/></label>)}
        <button onClick={()=>change(JSON.stringify(defaults,null,2))}>Reset to Defaults</button>
        <button onClick={run} disabled={!config}>Run Simulation</button>
        <button onClick={download} disabled={!config}>Export JSON</button>
        <label>Import JSON<input type="file" accept=".json" onChange={async e=>{
          const file=e.target.files?.[0]
          if(!file)return
          try{
            if(file.size>65536) throw Error('64 KiB limit')
            const data=JSON.parse(await file.text())
            validate(data)
            change(JSON.stringify(data,null,2));setIssue('')
          }catch(error){setIssue(String(error))}
        }}/></label>{issue&&<span role="alert">{issue}</span>}
      </div>
    </div>
  </details>
}
function Charts({run,step,index,select,seek}:{run:SpatialRun;step:number;index:number;select:(i:number)=>void;seek:(i:number)=>void}){
  const [distance,setDistance]=useState(true)
  const [metric,setMetric]=useState<Field|'flow'>('wallC')
  const ref=useRef<HTMLDivElement>(null)
  const chart=useMemo(()=>({current:null as ReturnType<typeof init>|null}),[])
  useEffect(()=>{
    const instance=init(ref.current!)
    chart.current=instance
    const resize=new ResizeObserver(()=>instance.resize())
    resize.observe(ref.current!)
    const surface=instance.getZr()
    surface.on('click',e=>{
      const x=instance.convertFromPixel({xAxisIndex:0},e.offsetX) as number
      if(!Number.isFinite(x))return
      if(distance) select(Math.round(x/run.dx-.5))
      else seek(Math.round(x*60/run.config.snapshotS))
    })
    return ()=>{resize.disconnect();instance.dispose()}
  },[distance,run,seek,select,chart])
  const dataStep=distance?step:0, pin=distance?0:index
  useEffect(()=>{
    const data=Array.from({length:distance?run.config.cells:run.frames.length},(_,i)=>{
      const f=run.frames[distance?dataStep:i]
      const value=metric==='flow'?f.flowM3h:scaleValue(metric,f.values[metric][distance?i:pin])
      return [distance?run.edge.distance[i]:f.elapsedS/60,Number.isFinite(value)?+value.toFixed(5):null]
    })
    chart.current?.setOption({animation:false,grid:{left:62,right:36,bottom:35,top:15},
      tooltip:{trigger:'axis'},xAxis:{type:'value',name:distance?'m':'min',axisLabel:{color:'#abc3d8'},splitLine:{show:false}},
      yAxis:{type:'value',scale:true,axisLabel:{color:'#abc3d8'},splitLine:{lineStyle:{color:'#314255'}}},
      series:[{type:'line',showSymbol:false,data,color:'#66d9e5',areaStyle:{opacity:.08}}]})
  },[run,distance,dataStep,pin,metric,chart])
  useEffect(()=>{
    chart.current?.setOption({series:[{markLine:{symbol:'none',label:{show:false},lineStyle:{color:'#ffbf75'},data:[{xAxis:distance?run.edge.distance[index]:run.frames[step].elapsedS/60}]}}]})
  },[step,index,run,distance,chart])
  return <section className="sp-chart"><div className="sp-row">
    <button aria-pressed={distance} onClick={()=>setDistance(true)}>Distance · m</button>
    <button aria-pressed={!distance} onClick={()=>setDistance(false)}>History · min</button>
    <select aria-label="Chart quantity" value={metric} onChange={e=>setMetric(e.target.value as Field|'flow')}>
      {Object.entries(quantities).map(([id,[name,unit]])=><option key={id} value={id}>{name} · {unit}</option>)}
      <option value="flow">Flow · m³/h</option>
    </select></div><div ref={ref} style={{height:165}}/></section>
}

export function Replay({run,onRenderFrame,shared,pin,onPin}:{run:SpatialRun;onRenderFrame?:()=>void;shared?:Timeline;pin?:number;onPin?:(i:number)=>void}){
  const c=run.config
  const enhanced=useEnhanced()
  const [station,setIndex]=useState(()=>run.horizontal.reduce((best,_,i)=>
    run.edge.xyz[3*i+1]<run.edge.xyz[3*best+1]?i:best,0))
  const index=pin??station
  const internal=useTimeline(run.frames.length-1,c.snapshotS,Math.floor((run.frames.length-1)*.75))
  const {step,playing,play,speed,setSpeed,visual,seek}=shared??internal
  const [view,setView]=useState<SectionView|'profile'>(()=>enhanced&&pipeViewFromUrl()==='profile'?'profile':'cutaway')
  const [field,setField]=useState<Field|'flow'>('flow')
  const [quality,setQuality]=useState(1)
  const [particles,setParticles]=useState(true)
  const [reset,setReset]=useState(0)
  const [feet,setFeet]=useState(false)
  const frame=run.frames[step],v=frame.values
  const end=run.frames.length-1
  const select=useCallback((i:number)=>(onPin??setIndex)(Math.min(c.cells-1,Math.max(0,i))),[c,onPin])
  const range=useMemo(()=>{
    if(field==='flow')return [0,1]
    const valid=Array.from(v[field]).filter(Number.isFinite)
    if(!valid.length)return [NaN,NaN]
    return [scaleValue(field,Math.min(...valid)),scaleValue(field,Math.max(...valid))]
  },[v,field])
  const asset={...branchA,id:c.assetId,innerDiameterM:c.diameterM,outerDiameterM:c.outerM,profileM:c.profile}
  const at=run.edge.distance[index]
  const peak=Math.max(0,v.fraction.indexOf(Math.max(...v.fraction)))
  const warning=v.fraction[peak]>=c.warningFraction
  const status=!Number.isFinite(frame.flowM3h)?'Unavailable':frame.elapsedS>=c.heaterStartS && frame.heaterWh>0?(warning?'Heating':'Heat applied'):
    v.iceKg[index]>0?'Freezing':v.waterKg[index]>0?'Condensate':'Dry'
  const meters=(x:number)=>num(x*(feet?3.280839895:1))+(feet?' ft':' m')
  const profile=enhanced&&view==='profile'
  const truncated=!profile&&(view==='cross-section'||quality===0 && field!=='flow')
  return <>
    <div className="wg-workspace">
      <div className="wg-visual">
        <div className="sp-row">
          <select aria-label="Spatial field" value={field} onChange={e=>setField(e.target.value as Field|'flow')}>
            <option value="flow">Gas particles</option>
            {Object.entries(quantities).map(([key,[label]])=><option key={key} value={key}>{label}</option>)}
          </select>
          <select aria-label="Spatial view" value={view} onChange={e=>setView(e.target.value as SectionView|'profile')}>
            <option value="cutaway">Cutaway</option><option value="transparent">Transparent</option>
            <option value="cross-section">Cross-section</option>
            {enhanced&&<option value="profile">Physical profile · 2.3C.2 preview</option>}
          </select>
          <select aria-label="Quality" value={quality} onChange={e=>setQuality(+e.target.value)}>
            <option value="0">Low · slices</option><option value="1">Medium</option><option value="2">High</option>
          </select>
          <button aria-pressed={particles} onClick={()=>setParticles(!particles)}>Particles</button>
          <button onClick={()=>setReset(reset+1)}>Reset view</button>
        </div>
        <div className="wg-stage" data-testid="spatial-stage" data-view={profile?'profile':'window'}>
          {profile?<div className="wg-stage-canvas"><Suspense fallback="Loading…"><Profile key={reset} run={run} frame={frame}
              index={index} onPin={select} field={field} range={range} clock={visual} playing={playing} onRenderFrame={onRenderFrame}/></Suspense></div>:<>
          <div className="wg-stage-canvas">
            <Suspense fallback="Loading…"><Scene key={reset} asset={asset} frame={reference}
              playing={playing} overlay="flow" time={frame.elapsedS} view={truncated?'cross-section':view as SectionView}
              onRenderFrame={onRenderFrame}
              spatial={{run,frame,index,field,quality,range,clock:visual,showParticles:particles,slice:truncated}}/></Suspense>
          </div>
          <div className="wg-stage-meta"><b>{c.assetId} · {meters(at)} along pipe</b>
            <span>{truncated?'Section':'Straightened local window'} · Ø{num(c.diameterM*1000,0)} mm</span></div>
          <div className="wg-stage-legend">{field==='flow'? 'Illustrative tracers · '+(!Number.isFinite(frame.flowM3h)?'Unavailable':frame.flowM3h===0?'Stopped':frame.flowM3h>0?'→ Forward':'← Reverse'):
            <>{quantities[field][0]} · {quantities[field][1]} <span className="sp-ramp"/> {num(range[0])} – {num(range[1])} · pinned {num(scaleValue(field,v[field][index]),4)}</>}</div>
          </>}
        </div>
        <div className="sp-row">
          <button aria-label="Previous cell" onClick={()=>select(index-1)}>‹</button>
          <input aria-label="Station" type="range" min={0} max={c.cells-1} value={index}
            onChange={e=>select(+e.target.value)} onPointerMove={e=>{
              const rect=e.currentTarget.getBoundingClientRect()
              e.currentTarget.title=meters((e.clientX-rect.left)/rect.width*c.cells*run.dx)
            }}/>
          <button aria-label="Next cell" onClick={()=>select(index+1)}>›</button>
          <button onClick={()=>setFeet(!feet)}>{meters(at)} / {meters(c.cells*run.dx)}</button>
        </div>
        <div className="sp-profile" aria-label="Elevation profile">
          {Array.from(v.fraction,(f,i)=><button key={i} aria-label={'Pin cell '+(i+1)}
            title={meters(run.edge.distance[i])+' · '+num(f*100)+'% occupied'}
            onClick={()=>select(i)} style={{height:12+25*(run.edge.xyz[3*i+1]-Math.min(...c.profile.map(p=>p[1])))/
            (Math.max(...c.profile.map(p=>p[1]))-Math.min(...c.profile.map(p=>p[1]))||1),
            background:i===index?'white':f>=c.criticalFraction?'#fb7463':f>=c.warningFraction?'#efb760':'#42759a'}}/>)}
        </div>
      </div>
      <aside className="wg-detail">
        <p className="wg-asset-id">CELL {index+1} / {c.cells} · {formatTime(frame.elapsedS)} min:s</p>
        <h2>{status} · {num(v.fraction[index]*100,1)}% filled</h2>
        {warning&&<button className="sp-alert" onClick={()=>select(peak)}>⚠ Peak occupancy {num(v.fraction[peak]*100,1)}% · {meters(run.edge.distance[peak])}</button>}
        <dl className="wg-readings">
          {Object.entries(quantities).map(([key,[name,unit]])=>{
            const id=key as Field
            return <div key={key}><dt>{name}</dt><dd>{num(scaleValue(id,v[id][index]),id==='areaM2'||id==='depthM'?4:2)} <span>{unit}</span></dd></div>
          })}
          <div><dt>Simulated flow</dt><dd>{num(frame.flowM3h)} m³/h</dd></div>
          <div><dt>Elevation</dt><dd>{meters(run.edge.xyz[3*index+1])}</dd></div>
          <div><dt>Horizontal station</dt><dd>{meters(run.horizontal[index])}</dd></div>
          <div><dt>Delivered heat</dt><dd>{num(frame.heaterWh,1)} Wh</dd></div>
        </dl>
        {enhanced&&<PhaseSection run={run} frame={frame} index={index}/>}
        <p className="wg-detail-note">Simulated · assumed {c.wallDeposit?'wall':'bottom'} ice distribution. Gaussian display of axial data. Uncertainty and operational risk unavailable.</p>
      </aside>
    </div>
    <div className="sp-row">
      <button onClick={()=>seek(0)}>Reset</button>
      <button aria-label="Step back" onClick={()=>seek(step-1)}>−</button>
      <button onClick={()=>{if(step===end)seek(0);play(!playing)}}>{playing?'Pause':'Play'}</button>
      <button aria-label="Step forward" onClick={()=>seek(step+1)}>+</button>
      <output>{formatTime(frame.elapsedS)} / {formatTime(c.durationS)} min:s</output>
      <input aria-label="Physical time" type="range" min={0} max={end} value={step} onChange={e=>seek(+e.target.value)}/>
      <select aria-label="Time compression" value={speed} onChange={e=>setSpeed(+e.target.value)}>
        {[1,60,240,480].map(x=><option key={x} value={x}>{x}×</option>)}
      </select>
    </div>
    <Charts run={run} step={step} index={index} select={select} seek={seek}/>
  </>
}
export function SpatialLab({provider=local,onRenderFrame}:{provider?:SpatialProvider;onRenderFrame?:()=>void}){
  const [draft,change]=useState(JSON.stringify(defaults,null,2))
  const [version,rerun]=useState(0)
  const [solution,setResult]=useState<{data:SpatialRun;draft:string;version:number}|null>(null)
  const result=solution?.draft===draft&&solution.version===version?solution.data:null
  const [error,setError]=useState('')
  useEffect(()=>{
    const abort=new AbortController()
    setResult(null);setError('')
    const id=setTimeout(async()=>{
      try{
        const config=JSON.parse(draft)
        validate(config)
        const data=await provider.run(config,abort.signal)
        if(data.version!==1||!data.frames.length||data.edge.id!==config.assetId) throw Error('Invalid spatial result')
        if(!abort.signal.aborted)setResult({data,draft,version})
      }catch(e){if(!abort.signal.aborted)setError(String(e))}
    },200)
    return ()=>{clearTimeout(id);abort.abort()}
  },[draft,version,provider])
  return <section className="wg-inspector spatial" data-solved={!!result}>
    <div className="wg-heading"><div><p className="wg-breadcrumb">Simulation Lab / Synthetic · reduced-order model</p><h1>Spatial inspection</h1></div>
      <select aria-label="Spatial scenario" value={Object.keys(presets).find(k=>JSON.stringify(presets[k],null,2)===draft)??''}
        onChange={e=>change(JSON.stringify(presets[e.target.value],null,2))}>
        <option disabled value="">Custom inputs</option>
        {Object.keys(presets).map(name=><option key={name}>{name}</option>)}
      </select></div>
    <Configuration draft={draft} change={change} run={()=>rerun(version+1)}/>
    {error?<p role="alert">{error}</p>:result?<Replay run={result} onRenderFrame={onRenderFrame}/>:<p role="status">Solving spatial balance…</p>}
  </section>
}
