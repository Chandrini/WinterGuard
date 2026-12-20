import {local,Replay} from '../digital-twin/spatial/Lab'
import type {SpatialRun} from '../digital-twin/spatial/model'
import {provider,scales,scenarios,grade,peak,type NetworkProvider,type Scenario,type Mode} from './network'
import {useTimeline} from './clock'
import {Pipeline,Movement} from './Pipeline'
import {Panel} from './Panel'
import { Suspense,useEffect,useLayoutEffect,useMemo,useRef,useState } from 'react'
import {Canvas,useFrame,useThree} from '@react-three/fiber'
import {Environment,Lightformer,OrbitControls} from '@react-three/drei'
import type {OrbitControls as Orbit} from 'three-stdlib'
import * as T from 'three'
import {focus,type Asset,type Point} from './site'
import {Equipment,NeckCollar} from './Vector'
import {RendererContext,rendererFromUrl,useEnhanced,type Renderer} from '../digital-twin/vector/mode'
import {presets,Evidence,type Preset} from '../digital-twin/vector/Novelty'
import {composition} from './layout'
import '../shared/tokens.css'
import {Ground} from './Ground'
import './site.css'

type View='Cutaway'|'Surface'
interface CameraPose { view:View; target?:Asset }
type SavedCamera={position:T.Vector3;target:T.Vector3;ratio:number;pose:CameraPose}
function Camera({pose,zoom,saved,preview}:{pose:CameraPose;zoom:number;saved:{current:SavedCamera|null};preview:boolean}){
  const ref=useRef<Orbit>(null)
  const {camera,size,invalidate}=useThree()
  const base=useRef(1)
  useLayoutEffect(()=>{
    const ctrl=ref.current!
    const top=pose.view==='Surface'
    const p=pose.target?.id==='header'?[7,-1,0]:pose.target?focus(pose.target):top?[0,1,-11]:[0,-.56,0]
    ctrl.target.set(p[0],preview?-2.6:p[1],p[2])
    camera.position.copy(ctrl.target).add(new T.Vector3(pose.target?5:0,preview?5:top&&!pose.target?40:pose.target?.kind==='pump'?2:10,54))
    const width=pose.target?(pose.target.id==='header'?17:pose.target.kind==='line'?10:9):top?41:39.8
    base.current=Math.min(size.width/width,size.height/(preview?20:pose.target?.kind==='line'?5.6:pose.target?10:top?26:23.8))
    const prior=saved.current
    if(!preview&&prior?.pose===pose){
      camera.position.copy(prior.position)
      ctrl.target.copy(prior.target)
      camera.zoom=prior.ratio*base.current
    }else camera.zoom=base.current
    camera.updateProjectionMatrix()
    ctrl.update()
    invalidate()
  },[pose,camera,size.width,size.height,invalidate,preview,saved])
  useLayoutEffect(()=>{
    const ctrl=ref.current!
    return ()=>{
      if(!preview)saved.current={position:camera.position.clone(),target:ctrl.target.clone(),ratio:camera.zoom/base.current,pose}
    }
  },[camera,preview,saved,pose,size.width,size.height])
  const last=useRef(zoom)
  useLayoutEffect(()=>{
    camera.zoom=T.MathUtils.clamp(camera.zoom*1.3**(zoom-last.current),3,400)
    last.current=zoom
    camera.updateProjectionMatrix()
    invalidate()
  },[zoom,camera,invalidate])
  const renderer=useThree(state=>state.gl)
  useFrame(()=>{
    camera.updateMatrixWorld()
    const root=renderer.domElement.closest('.site-stage')
    root?.querySelectorAll<HTMLButtonElement>('[data-anchor]').forEach(el=>{
      const p=new T.Vector3(...labels[el.dataset.anchor!]).project(camera)
      el.style.left=(p.x+1)*50+'%'
      el.style.top=(1-p.y)*50+'%'
    })
  })
  return <OrbitControls ref={ref} makeDefault enableDamping={false} minZoom={3} maxZoom={400}
    maxPolarAngle={Math.PI/2} maxAzimuthAngle={1.47} minAzimuthAngle={-1.47}/>
}
const labels:Record<string,Point>={
  'branch-a':[-3,-1.85,.7],'branch-b':[5.3,-.72,.6],'lt-01':[-14.8,5,-1],'well-a':[-7,1.8,1],'well-b':[10,1.8,1],
  'blower':[15,4,-1],'trap-a':[-3,-5.62,1],'header':[6,-4.38,1],
  'lp-01':[-14.4,-7.95,1],'ls-01':[-8.6,-7.9,1],'ld-01':[4,-7.7,1]
}

const lighting=<>
        <color attach="background" args={['#202f3d']}/>
        <fog attach="fog" args={['#c0d0dc',64,115]}/>
        <hemisphereLight args={['#e5f1ff','#dec1a8',1.01]}/>
        <directionalLight position={[-19,30,23]} intensity={1.86} color="#fff1db" castShadow
          shadow-mapSize={[2048,2048]} shadow-normalBias={.025} shadow-bias={-.00016}
          shadow-camera-left={-26} shadow-camera-right={26} shadow-camera-top={25} shadow-camera-bottom={-25} shadow-camera-far={100}/>
        <Environment resolution={64}>
          <Lightformer position={[0,5,0]} rotation={[Math.PI/2,0,0]} scale={[18,18,1]} intensity={2}/>
          <Lightformer position={[-4,1,6]} scale={[3,12,1]} intensity={4}/>
          <Lightformer position={[6,0,4]} scale={[2,8,1]} intensity={3}/>
        </Environment>
</>
const source=provider(local)
export interface Playback {timestampS:number;playing:boolean;speed:number}
export interface DigitalTwinProps {
  provider?:NetworkProvider
  selectedAssetId?:string
  selectedIncidentId?:string
  resolveIncident?:(id:string)=>string|undefined
  scenario?:Scenario
  playback?:Playback
  onAssetSelect?:(id:string)=>void
  onScenarioChange?:(scenario:Scenario)=>void
  onPlaybackChange?:(state:Playback)=>void
  onNavigate?:(destination:'incident'|'monitor',id?:string)=>void
  /** Host override for the renderer. Defaults to the `?twin=` URL switch. */
  renderer?:Renderer
}
export default function DigitalTwin(props:DigitalTwinProps){
  const adapter=props.provider??source
  const [loaded,setBase]=useState<{run:SpatialRun;adapter:NetworkProvider}>()
  const [error,setError]=useState('')
  useEffect(()=>{
    setError('')
    const ctrl=new AbortController()
    adapter.load(ctrl.signal).then(run=>{if(!ctrl.signal.aborted)setBase({run,adapter})})
      .catch(err=>{if(!ctrl.signal.aborted)setError(String(err))})
    return ()=>ctrl.abort()
  },[adapter])
  if(error)return <p role="alert">{error}</p>
  const incident=props.selectedIncidentId
  const requested=props.selectedAssetId??(incident?props.resolveIncident?.(incident):undefined)
  if(incident&&!requested)return <p role="alert">Incident mapping unavailable</p>
  return <RendererContext.Provider value={props.renderer??rendererFromUrl()}>
    {loaded?.adapter===adapter?<Workspace base={loaded.run} adapter={adapter} host={props} requested={requested}/>:<p role="status">Preparing synthetic network…</p>}
  </RendererContext.Provider>
}
function Workspace({base,adapter,host,requested}:{base:SpatialRun;adapter:NetworkProvider;host:DigitalTwinProps;requested?:string}){
  const enhanced=useEnhanced()
  const [preset,setPreset]=useState<Preset>()
  const [scenario,setScenario]=useState<Scenario>(host.scenario??'Cold snap')
  useEffect(()=>{if(host.scenario)setScenario(host.scenario)},[host.scenario])
  const [preview,setPreview]=useState(false)
  const [concept,setConcept]=useState<Asset>()
  const [layoutPose,frame]=useState<CameraPose>({view:'Cutaway'})
  const saved=useRef<SavedCamera|null>(null)
  const layout=useMemo(()=>composition(),[])
  const net=useMemo(()=>adapter.scenario(base,scenario),[base,scenario,adapter])
  const [mode,setMode]=useState<Mode>('flow')
  const [pin,setPin]=useState(Math.floor(base.config.cells/2))
  const [detail,setDetail]=useState(false)
  const [dim,setDim]=useState(false)
  const [software,setSoftware]=useState(false)
  const end=base.frames.length-1
  const time=useTimeline(end,base.config.snapshotS,Math.floor(end*.75),preview,host.playback)
  const {step,playing,speed}=time
  const report=useRef(host.onPlaybackChange)
  report.current=host.onPlaybackChange
  useEffect(()=>{
    if(!preview)report.current?.({timestampS:step*base.config.snapshotS,playing,speed})
  },[step,playing,speed,base,preview])
  const t=time.step
  const [name,unit,min,max,lo,mid,hi]=scales[mode]
  const [pose,setPose]=useState<CameraPose>({view:'Cutaway'})
  const [selectedId,chooseId]=useState(requested??base.edge.id)
  useEffect(()=>{
    if(requested===selectedId)return
    chooseId(requested??base.edge.id)
    setDetail(false)
    setPose({view:'Cutaway'})
  },[requested,host.selectedIncidentId,base])
  const selected=net.geometry.find(a=>a.id===selectedId)??net.geometry[0]
  const select=(a:Asset)=>{chooseId(a.id);host.onAssetSelect?.(a.id)}
  const [zoom,change]=useState(0)
  const [tag,toggle]=useState(true)
  const top=!preview&&pose.view==='Surface'
  const list=preview?layout:net.geometry.filter(a=>!top||!a.buried||a.id==="lr-01"||a.id==="header")
  function show(view:View){
    setPose({view})
    if(view==='Surface'&&selected.buried)select(net.geometry.find(a=>!a.buried)!)
  }
  const current=net.series[selected.id]
  const open=pose.target&&current?selected.id:undefined
  function pick(a:Asset,u?:number){
    select(a)
    const series=net.series[a.id]
    if(series){
      setPin(u===undefined?(a===selected?pin:Math.floor(series.run.config.cells/2)):Math.round(u*(series.run.config.cells-1)))
      setPose({view:'Cutaway',target:a})
    }else if(pose.target)setPose({view:a.buried?"Cutaway":pose.view,target:a})
  }
  function story(p:Preset){
    const a=net.geometry.find(g=>g.id===p.asset)
    setPreset(p)
    setScenario(p.scenario);host.onScenarioChange?.(p.scenario)
    time.seek(Math.round(p.minute*60/base.config.snapshotS))
    if(a){select(a);setPin(p.pin);setPose({view:'Cutaway',target:a})}
  }
  if(requested&&!net.geometry.some(a=>a.id===requested))return <p role="alert">Asset mapping unavailable</p>
  if(detail&&current)return <section className="wg-inspector spatial">
    <div className="sp-row">
      <button onClick={()=>setDetail(false)}>← Back to network</button>
      <b>{selected.name} · {selected.id}</b>
      <span>{scenario} · {current.run.source} · {net.intervention[t]} · {grade(current.severity[t][pin],net.limits)} risk</span>
    </div>
    <Replay run={current.run} shared={time} pin={pin} onPin={setPin}/>
    {enhanced&&preset&&<Evidence preset={preset} net={net} t={t}/>}
  </section>
  return <section className={preview?'site concept':'site'}>
    <div className="site-tools">
      {preview?<><h1>Four-well concept</h1>
        <button onClick={()=>setPreview(false)}>Return to two wells</button>
        <strong>Synthetic layout only · Playback paused · No readings</strong>
      </>:<>
      <h1>Landfill <span>/ Cell 01</span></h1>
      {(['Surface','Cutaway'] as const).map(view=><button key={view} aria-pressed={pose.view===view} onClick={()=>show(view)}>{view}</button>)}
      <button aria-pressed={tag} onClick={()=>toggle(!tag)}>Labels</button>
      <button className="dim" aria-pressed={dim} onClick={()=>setDim(!dim)}>Pipe focus</button>
      <button className="preview-toggle" onClick={()=>{setPreview(true);frame({view:'Cutaway'});setConcept(undefined)}}>Four-well preview</button>
      {host.onNavigate&&<button className="host-return" onClick={()=>host.onNavigate?.(host.selectedIncidentId?'incident':'monitor',host.selectedIncidentId)}>Return to {host.selectedIncidentId?'incident':'monitor'}</button>}
      <small>Synthetic · no operational forecast</small></>}
    </div>
    {preview?<div className="net-modes">
      {layout.filter(a=>a.kind==='well').map(a=><button key={a.id} aria-pressed={concept===a} onClick={()=>setConcept(a)}>{a.name}</button>)}
    </div>:<div className="net-modes">
      {(Object.keys(scales) as Mode[]).map(m=><button key={m} aria-pressed={m===mode} onClick={()=>setMode(m)}>{scales[m][0]}</button>)}
    </div>}
    <div className={'net-layout'+(!preview&&current?' has-panel':'')}>
    <div className="site-stage"  data-testid="landfill">
      <Canvas orthographic shadows frameloop="demand" dpr={!preview&&software&&time.playing?.78:[1,1.75]} gl={{antialias:true}}
        onCreated={({gl,scene})=>{
          // Count the main scene after drawing. Environment-map passes reset gl.info.
          if(location.search.includes('benchmark'))scene.onAfterRender=()=>{
            performance.mark('site-frame')
            const info=gl.info
            gl.domElement.dataset.stats=JSON.stringify({calls:info.render.calls,triangles:info.render.triangles,...info.memory})
          }
          if(location.search.includes('verify=1'))scene.onAfterRender=()=>{
            const roots:string[]=[]
            scene.traverse(node=>{
              if(node.userData.origin)roots.push(node.name+'='+node.userData.origin)
              if(node instanceof T.Mesh&&node.material.map?.name)roots.push(node.material.map.name)
            })
            gl.domElement.dataset.roots=roots.join(',')
          }
          const ctx=gl.getContext(),ext=ctx.getExtension('WEBGL_debug_renderer_info')
          setSoftware(!!ext&&/swiftshader|llvmpipe|software/i.test(ctx.getParameter(ext.UNMASKED_RENDERER_WEBGL)))
        }}
        camera={{near:.1,far:180,position:[0,8,54],zoom:28}}
        fallback={<p>WebGL 2 required for the site. Use the asset list below.</p>}>
        {lighting}
        <Camera key={String(preview)} pose={preview?layoutPose:pose} zoom={zoom} preview={preview} saved={saved}/>
        <Suspense fallback={null}>
          <Ground surface={top} dim={!preview&&(dim||!!open)}/>
          {!preview&&!top&&<Movement clock={time} net={net} open={open} mode={mode}/>}
          {!preview&&list.filter(a=>net.series[a.id]).map(a=><Pipeline key={a.id} asset={a} net={net} mode={mode}
            t={t} pin={pin} open={open===a.id} select={u=>pick(a,u)}/>)}
          <pointLight position={[15,3.03,-.2]} intensity={5} distance={5} color="#ffe1aa"/>
          {list.map(a=><Equipment key={a.id} asset={a} concept={preview} active={a===(preview?concept:selected)} close={enhanced&&open===a.id} choose={()=>preview?setConcept(a):pick(a)}/>)}
          {enhanced&&!preview&&!top&&(open==='branch-a'||pose.target?.id==='trap-a')&&<NeckCollar trap={net.geometry.find(g=>g.id==='trap-a')!}/>}
        </Suspense>
      </Canvas>
      {!preview&&<><svg className="site-flow" aria-hidden="true"><path fill="none" stroke="#8cfbff" strokeWidth="2.25" strokeLinecap="round" strokeLinejoin="round"/></svg>
      <div className="net-legend">{open&&<button onClick={()=>show('Cutaway')}>← Overview</button>}{name} · {unit} {mode==='risk'?<span><i style={{background:'linear-gradient(90deg,#455562,#ffbd36,#ff7920,#ff2820)'}}/> Warning ≥{net.limits.warning} · Elevated ≥{net.limits.elevated} · Critical ≥{net.limits.critical}</span>:
        <span>{min} <i style={{background:'linear-gradient(90deg,'+[lo,mid,hi]+')'}}/> {max}{mode==='flow'&&' · amber to red shows mock risk'}</span>}</div>
      <div className="site-tags">
        {/* Render nothing when Labels is off: a host stylesheet must not be able to re-show hidden tags. */}
        {tag&&!pose.target&&list.filter(a=>labels[a.id]&&(!top||!a.buried)).map(a=><button key={a.id} data-anchor={a.id}
          className="site-tag" aria-pressed={a===selected}
          onClick={()=>pick(a)}>{a.name}{net.series[a.id]&&' · '+grade(net.series[a.id].severity[t][peak(net.series[a.id],t)],net.limits)}</button>)}
      </div>
      </>}
      <div className="site-camera">
        <button aria-label="Zoom in" onClick={()=>change(zoom+1)}>+</button>
        <button aria-label="Zoom out" onClick={()=>change(zoom-1)}>−</button>
        <button onClick={()=>preview?frame({view:'Cutaway'}):show(pose.view)}>Reset view</button>
      </div>
    </div>
    {!preview&&current&&<Panel net={net} asset={selected} t={t} pin={pin} setPin={setPin} mode={mode} inspect={()=>setDetail(true)}/>}
    </div>
    {preview?<div className="site-readout">
      <strong>{concept?concept.name+' · '+concept.position.join(' / ')+' m':'Select equipment to inspect placement'}</strong>
      <span>West and Central await topology approval · Gas in blue-black · Leachate in amber</span>
    </div>:<>
    <div className="net-time">
      <button onClick={()=>{if(t===end)time.seek(0);time.play(!time.playing)}}>{time.playing?'Pause':'Play'}</button>
      <output>{base.frames[t].elapsedS/60} / {base.config.durationS/60} min</output>
      <input aria-label="Network time" type="range" min={0} max={end} value={t} onChange={e=>time.seek(+e.target.value)}/>
      <button aria-label="Cycle playback speed" onClick={()=>time.setSpeed(time.speed===240?480:time.speed===480?60:240)}>{time.speed}×</button>
      <span>{net.intervention[t]}</span>
    </div>
    {enhanced&&<div className="vx-novelty" role="group" aria-label="Novelty storyline">
      <b>Storyline</b>{presets.map(p=><button key={p.id} aria-pressed={preset===p} onClick={()=>story(p)}>{p.title}</button>)}
      {preset&&<button onClick={()=>setPreset(undefined)}>Clear</button>}
    </div>}
    {enhanced&&preset&&<Evidence preset={preset} net={net} t={t}/>}
    <div className="net-cases">{scenarios.map(s=><button key={s} aria-pressed={scenario===s} onClick={()=>{setScenario(s);setPreset(undefined);host.onScenarioChange?.(s)}}>{s}</button>)}
      <small>Mock network · ambient {base.config.ambientC} °C · heating starts at {base.config.heaterStartS/60} min</small>
    </div>
    {!current&&<Panel net={net} asset={selected} t={t} pin={pin} setPin={setPin} mode={mode} inspect={()=>{}}/>}
    <section className="site-readout">
      <div>
        <label>Selected asset
          <select value={selected.id} onChange={e=>pick(list.find(a=>a.id===e.target.value)!)}>
            {list.map(a=><option value={a.id} key={a.id}>{a.name}</option>)}
          </select>
        </label>
        <button onClick={()=>setPose({view:selected.buried?"Cutaway":pose.view,target:selected})}>Focus asset</button>
      </div>
      <div><small>System</small><strong className={selected.system==='Leachate'?'water':''}>{selected.system}</strong></div>
      <div><small>Scene ID</small>{selected.id}</div>
      <div><small>Fixture mapping</small>{selected.backendId??'Unmapped'}</div>
      <div><small>Origin · X / Y / Z (m)</small>{selected.position.join(' / ')}</div>
      <div><small>{selected.route?'Displayed Ø':'Nominal dimensions'} (m)</small>{selected.route?(selected.size[0]*(current?1.44:1)).toFixed(3):selected.size.join(' × ')}</div>
    </section>
    </>}
    <footer>Drag to orbit · Right-drag to pan · Scroll or pinch to zoom <span>Illustrative section · Pipe sizes and routes adjusted for visibility</span></footer>
  </section>
}
