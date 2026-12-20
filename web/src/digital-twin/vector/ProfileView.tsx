// WinterGuard 2.3C.2 · physical-profile detailed inspection (opt-in, see mode.ts).
// True Branch A geometry: authored [horizontal, ordinate] profile, physical ID 200 mm / OD 220 mm,
// developed stations, half-section cut facing +Z, phase solids from the shared snapshot, gas marks
// bounded by the same phase partition, 2.3C.1 service flanges at the mapped 2.3B seats only.
import {useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react'
import {Canvas,useFrame,useThree,type ThreeEvent} from '@react-three/fiber'
import {OrbitControls} from '@react-three/drei'
import type {OrbitControls as Orbit} from 'three-stdlib'
import * as T from 'three'
import type {SpatialRun,Snapshot} from '../spatial/model'
import {quantities,scaleValue,type Field} from '../spatial/passage'
import {assets} from '../../landfill/site'
import {displayRoute} from '../../landfill/layout'
import {flangeSeats} from '../../landfill/equipment'
import {useHardware} from '../../landfill/Vector'
import {route as makeRoute,cutShell,cells,phaseMesh,gasBounds,marks,ribbons,flowState,field as ramp,seatStations,
  type Route,type CellView,type FlowState} from './profile'
import './vector.css'

export interface ProfileProps {
  run:SpatialRun; frame:Snapshot; index:number; onPin:(i:number)=>void
  field:Field|'flow'; range:number[]; clock:{current:number}; playing:boolean; onRenderFrame?:()=>void
}
// Manifest Stage 2 material guide (sRGB endpoints, roughness). Shading only.
const hdpe={outer:'#2b3946',inner:'#475765',cut:'#7d8b97'} // graphite HDPE, lifted for the dark stage
const palette=[[13,17,120],[4,158,156],[255,199,79]] // same three-stop ramp as the 2.3B interior shader, sRGB 0-255
const iceTone=['#5d8fb0','#9fcbe2','#c8e3ef','#f2f9ff'] // bottom ice, wall frost, ice surface, frost surface
const waterTone=['#025279','#025279','#3098b7']
const gasFields:readonly string[]=['pressurePa','gasC','velocity']
const zAxis=new T.Vector3(0,0,1),xAxis=new T.Vector3(1,0,0)

function rgb(value:number,lo:number,hi:number){
  const c=ramp(value,lo,hi,palette)
  return c?new T.Color().setRGB(c[0]/255,c[1]/255,c[2]/255,T.SRGBColorSpace):null
}
function useRoute(run:SpatialRun){
  return useMemo(()=>makeRoute(run.config.profile,run.edge.distance),[run])
}
/** Render rings at every numerical cell edge plus every knot (render rings only; cells untouched). */
function rings(r:Route,run:SpatialRun){
  const L=r.map.length,stations=new Set<number>()
  for(let k=0;k<=run.config.cells;k++)stations.add(Math.min(L,k*run.dx))
  r.map.knots.forEach(k=>stations.add(k))
  const sorted=[...stations].sort((a,b)=>a-b)
  // Coarsen render rings that would intersect a knot miter; never numerical cells.
  const R=run.config.outerM/2
  return sorted.filter(s=>r.map.knots.includes(s)||r.map.knots.every(k=>Math.abs(k-s)>.62*R||k===0||k===L))
    .map(s=>[r.map.at(s)!.x,r.map.at(s)!.y] as [number,number])
}

function Shell({run,r,frame,field,range,onPin}:{run:SpatialRun;r:Route;frame:Snapshot;field:Field|'flow';range:number[];onPin:(i:number)=>void}){
  const c=run.config
  const {geometry,cell,kind}=useMemo(()=>{
    const geometry=cutShell(rings(r,run),c.diameterM/2,c.outerM/2,32,180)
    const p=geometry.attributes.position,count=p.count
    const cell=new Int16Array(count),kind=geometry.attributes.surfaceKind.array as Uint8Array
    for(let i=0;i<count;i++){
      const s=r.station(p.getX(i),p.getY(i))
      cell[i]=s===null?-1:Math.min(c.cells-1,Math.max(0,Math.floor(s/run.dx)))
    }
    geometry.setAttribute('color',new T.Float32BufferAttribute(new Float32Array(count*3),3))
    return {geometry,cell,kind}
  },[r,run,c])
  useEffect(()=>()=>geometry.dispose(),[geometry])
  const material=useMemo(()=>new T.MeshStandardMaterial({vertexColors:true,roughness:.45,metalness:0,side:T.DoubleSide}),[])
  useEffect(()=>()=>material.dispose(),[material])
  const invalidate=useThree(s=>s.invalidate)
  useLayoutEffect(()=>{
    const color=geometry.attributes.color as T.BufferAttribute,base=[hdpe.outer,hdpe.inner,hdpe.cut].map(h=>new T.Color(h))
    const wall=field==='wallC'
    for(let i=0;i<color.count;i++){
      let tone=base[kind[i]]
      if(wall&&kind[i]!==2&&cell[i]>=0){
        const v=frame.values.wallC[cell[i]]
        tone=(Number.isFinite(v)?rgb(v,range[0],range[1]):null)??new T.Color('#4a4f55')
      }
      color.setXYZ(i,tone.r,tone.g,tone.b)
    }
    color.needsUpdate=true
    invalidate()
  },[geometry,cell,kind,frame,field,range,invalidate])
  return <mesh name="profile:shell" geometry={geometry} material={material} onClick={(e:ThreeEvent<MouseEvent>)=>{
    e.stopPropagation()
    if(e.delta>5)return
    const s=r.station(e.point.x,e.point.y)
    if(s!==null)onPin(Math.min(c.cells-1,Math.max(0,Math.floor(s/run.dx))))
  }}/>
}

function attribute(geometry:T.BufferGeometry,name:string,data:Float32Array,size:number){
  geometry.setAttribute(name,new T.BufferAttribute(data,size))
}
function Phases({run,r,views,frame,field,range}:{run:SpatialRun;r:Route;views:CellView[];frame:Snapshot;field:Field|'flow';range:number[]}){
  const R=run.config.diameterM/2
  const mesh=useMemo(()=>phaseMesh(r,views,R),[r,views,R])
  const geo=useMemo(()=>{
    const ice=new T.BufferGeometry(),liquid=new T.BufferGeometry(),gas=new T.BufferGeometry(),
      sealed=new T.BufferGeometry(),conflict=new T.BufferGeometry(),unknown=new T.BufferGeometry()
    attribute(ice,'position',mesh.ice,3);attribute(ice,'normal',mesh.iceNormal,3)
    attribute(ice,'color',colorize(mesh.iceKind,iceTone),3)
    attribute(liquid,'position',mesh.liquid,3);attribute(liquid,'normal',mesh.liquidNormal,3)
    attribute(liquid,'color',colorize(mesh.liquidKind,waterTone),3)
    attribute(gas,'position',mesh.gas,3);attribute(gas,'color',new Float32Array(mesh.gas.length),3)
    attribute(sealed,'position',mesh.sealed,3);attribute(conflict,'position',mesh.conflict,3);attribute(unknown,'position',mesh.unknown,3)
    return {ice,liquid,gas,sealed,conflict,unknown}
  },[mesh])
  useEffect(()=>()=>Object.values(geo).forEach(g=>g.dispose()),[geo])
  const gasOn=gasFields.includes(field)
  useLayoutEffect(()=>{
    if(!gasOn)return
    const color=geo.gas.attributes.color as T.BufferAttribute
    for(let i=0;i<mesh.gasCell.length;i++){
      const v=frame.values[field as 'pressurePa'][mesh.gasCell[i]]
      const c=Number.isFinite(v)?rgb(scaleValue(field as Field,v),range[0],range[1]):null
      if(c)color.setXYZ(i,c.r,c.g,c.b);else color.setXYZ(i,.25,.27,.3)
    }
    color.needsUpdate=true
  },[geo,mesh,frame,field,range,gasOn])
  const mats=useMemo(()=>({
    ice:new T.MeshStandardMaterial({vertexColors:true,roughness:.62,metalness:0,side:T.DoubleSide}),
    liquid:new T.MeshStandardMaterial({vertexColors:true,roughness:.16,metalness:0,side:T.DoubleSide}),
    gas:new T.MeshBasicMaterial({vertexColors:true,transparent:true,opacity:.55,depthWrite:false,side:T.DoubleSide,toneMapped:false}),
    sealed:new T.MeshBasicMaterial({color:'#6b3440',side:T.DoubleSide}),
    conflict:new T.MeshBasicMaterial({color:'#ff5a4e',transparent:true,opacity:.42,depthWrite:false,side:T.DoubleSide}),
    unknown:new T.MeshBasicMaterial({color:'#7b8590',transparent:true,opacity:.28,depthWrite:false,side:T.DoubleSide}),
  }),[])
  useEffect(()=>()=>Object.values(mats).forEach(m=>m.dispose()),[mats])
  const invalidate=useThree(s=>s.invalidate)
  useLayoutEffect(()=>{invalidate()})
  const none=()=>{}
  return <group name="profile:phases">
    <mesh name="profile:ice" geometry={geo.ice} material={mats.ice} raycast={none}/>
    <mesh name="profile:liquid" geometry={geo.liquid} material={mats.liquid} raycast={none}/>
    {gasOn&&<mesh name="profile:gas" geometry={geo.gas} material={mats.gas} raycast={none} position={[0,0,.0004]} renderOrder={2}/>}
    <mesh name="profile:sealed" geometry={geo.sealed} material={mats.sealed} raycast={none} position={[0,0,.0006]}/>
    <mesh name="profile:conflict" geometry={geo.conflict} material={mats.conflict} raycast={none} position={[0,0,.0006]} renderOrder={3}/>
    <mesh name="profile:unknown" geometry={geo.unknown} material={mats.unknown} raycast={none} position={[0,0,.0006]} renderOrder={3}/>
  </group>
}
function colorize(kind:Float32Array,tones:string[]){
  const cs=tones.map(t=>new T.Color(t)),out=new Float32Array(kind.length*3)
  for(let i=0;i<kind.length;i++){const c=cs[kind[i]]??cs[0];out.set([c.r,c.g,c.b],i*3)}
  return out
}

function Marks({run,r,views,frame,clock,state,onCount}:{run:SpatialRun;r:Route;views:CellView[];frame:Snapshot;clock:{current:number};state:FlowState;onCount:(n:number)=>void}){
  const R=run.config.diameterM/2
  const batch=useMemo(()=>ribbons(24,{lengthScale:2,hz:24,z:.002}),[])
  useEffect(()=>()=>batch.dispose(),[batch])
  const bounds=useMemo(()=>gasBounds(r,views,R),[r,views,R])
  const last=useRef({frame:null as Snapshot|null,visual:NaN,count:-1})
  useFrame(()=>{
    const visual=clock.current
    const changed=last.current.frame!==frame
    if(!changed&&visual===last.current.visual)return
    if(!batch.due(performance.now(),changed))return
    const q=frame.flowM3h
    const list=state==='missing'||state==='stopped'?[]:marks(r,run,frame,views,24,visual)
    const count=batch.update(list,bounds,Number.isFinite(q)?Math.sign(q):NaN)
    if(count!==last.current.count)onCount(count)
    last.current={frame,visual,count}
  })
  return <primitive object={batch.mesh} name="profile:marks" renderOrder={4}/>
}

function Pin({r,run,index}:{r:Route;run:SpatialRun;index:number}){
  const s=run.edge.distance[index],[x,y]=r.offset(s,0),p=r.map.at(s)!
  const [u,v]=r.tangents[Math.min(p.reach,r.tangents.length-1)]
  const q=new T.Quaternion().setFromUnitVectors(zAxis,new T.Vector3(u,v,0))
  return <group name="profile:pin" position={[x,y,0]} quaternion={q}>
    <mesh raycast={()=>{}}><torusGeometry args={[run.config.outerM/2+.012,.0035,8,48]}/><meshBasicMaterial color="#ffbf75" toneMapped={false}/></mesh>
  </group>
}

/** 2.3C.1 service flange, identity scale (physical model, 222 mm opening), half-sectioned with the cut plane. */
function Flanges({r,stations,onPlaced}:{r:Route;stations:number[];onPlaced:(p:number[][])=>void}){
  const source=useHardware('service-flange.glb')
  const gl=useThree(s=>s.gl),invalidate=useThree(s=>s.invalidate)
  const object=useMemo(()=>{
    if(!source)return null
    gl.localClippingEnabled=true
    const plane=new T.Plane(new T.Vector3(0,0,-1),0)
    const group=new T.Group()
    group.name='branch-a:service-flange:profile'
    group.userData.origin='hardware-2.3c.1'
    const owned:T.Material[]=[]
    for(const s of stations){
      const p=r.map.at(s)!,[u,v]=r.tangents[Math.min(p.reach,r.tangents.length-1)]
      const sleeve=source.clone()
      sleeve.position.set(p.x,p.y,0)
      sleeve.quaternion.setFromUnitVectors(xAxis,new T.Vector3(u,v,0))
      sleeve.traverse(node=>{
        if(!(node instanceof T.Mesh))return
        node.userData.shared=true
        node.raycast=()=>{}
        node.material=[node.material].flat().map(m=>{const c=m.clone();c.clippingPlanes=[plane];c.side=T.DoubleSide;owned.push(c);return c})
        if(node.material.length===1)node.material=node.material[0]
      })
      group.add(sleeve)
    }
    group.userData.owned=owned
    return group
  },[source,r,stations,gl])
  useEffect(()=>{
    if(!object)return
    onPlaced(object.children.map(c=>[c.position.x,c.position.y,c.position.z]))
    invalidate()
    return ()=>{for(const m of object.userData.owned as T.Material[])m.dispose()}
  },[object,onPlaced,invalidate])
  return object?<primitive object={object} dispose={null}/>:null
}

function Rig({r,run,index,whole}:{r:Route;run:SpatialRun;index:number;whole:number}){
  const ref=useRef<Orbit>(null)
  const {camera,invalidate}=useThree()
  const offset=useRef(new T.Vector3(.38,.42,1.55))
  const s=run.edge.distance[index]
  const [x,y]=r.offset(s,0)
  useLayoutEffect(()=>{
    const ctrl=ref.current!
    camera.up.set(0,1,0) // gravity-up camera, never a flattened reach
    ctrl.target.set(x,y,0)
    camera.position.copy(ctrl.target).add(offset.current)
    ctrl.update()
    invalidate()
  },[x,y,camera,invalidate])
  useLayoutEffect(()=>{
    if(!whole)return
    const ctrl=ref.current!,xs=r.profile.map(p=>p[0]),ys=r.profile.map(p=>p[1])
    const cx=(Math.min(...xs)+Math.max(...xs))/2,cy=(Math.min(...ys)+Math.max(...ys))/2
    ctrl.target.set(cx,cy,0)
    camera.position.set(cx,cy+.6,(Math.max(...xs)-Math.min(...xs))*.78)
    ctrl.update()
    invalidate()
  },[whole,r,camera,invalidate])
  return <OrbitControls ref={ref} makeDefault enableDamping dampingFactor={.12} minDistance={.35} maxDistance={14}
    onEnd={()=>{const ctrl=ref.current;if(ctrl)offset.current.copy(camera.position).sub(ctrl.target)}}/>
}
function Stats({onRenderFrame,publish}:{onRenderFrame?:()=>void;publish:(s:{calls:number;triangles:number})=>void}){
  const gl=useThree(s=>s.gl),tick=useRef(0)
  useFrame(()=>{
    onRenderFrame?.()
    // Read before this frame's render: gl.info still holds the previous frame's main-pass counts.
    if(++tick.current%10===2)publish({calls:gl.info.render.calls,triangles:gl.info.render.triangles})
  })
  return null
}

const stateLabel:Record<FlowState,string>={forward:'→ Forward gas flow',reverse:'← Reverse gas flow',stopped:'Stopped · known zero flow, no marks',
  missing:'Flow missing · no marks, nothing inferred',blocked:'Passage interrupted · marks only in open, connected runs'}

export function ProfileView(props:ProfileProps){
  const {run,frame,index,onPin,field,range,clock,playing}=props
  const c=run.config
  const r=useRoute(run)
  const views=useMemo(()=>cells(run,frame),[run,frame])
  const state=flowState(frame,views)
  const [count,setCount]=useState(0)
  const [whole,setWhole]=useState(0)
  const [placed,setPlaced]=useState<number[][]>([])
  const [stats,setStats]=useState({calls:0,triangles:0})
  const stations=useMemo(()=>{
    const site=assets.find(a=>a.id===c.assetId)
    if(!site?.route)return []
    const pts=displayRoute(site).map(p=>[p[0]-site.position[0],p[1]-site.position[1],p[2]-site.position[2]] as [number,number,number])
    return seatStations(pts,flangeSeats(site),r.map)
  },[c.assetId,r])
  const flagged={conflict:views.flatMap((v,i)=>v.state==='conflict'?[i+1]:[]),sealed:views.flatMap((v,i)=>v.state==='sealed'?[i+1]:[]),
    unknown:views.filter(v=>v.state==='unknown').length}
  const s=run.edge.distance[index],p=r.map.at(s)!
  const legend=field==='flow'||!quantities[field as Field]?null:field==='wallC'?'Wall temperature on pipe wall':gasFields.includes(field)?quantities[field as Field][0]+' in open gas only':null
  return <div className="vx-profile" data-testid="profile-stage" data-step={Math.round(frame.elapsedS/c.snapshotS)} data-cell={index+1}
    data-flow-state={state} data-marks={count} data-flanges={placed.length} data-flange-positions={JSON.stringify(placed)}
    data-seat-stations={JSON.stringify(stations.map(x=>+x.toFixed(4)))} data-conflict={flagged.conflict.join(',')}
    data-sealed={flagged.sealed.join(',')} data-unknown={flagged.unknown} data-calls={stats.calls} data-triangles={stats.triangles}>
    <Canvas camera={{position:[4.4,.9,2],fov:32,near:.02,far:60}} frameloop={playing?'always':'demand'} dpr={[1,1.5]}
      gl={{antialias:true,toneMapping:T.ACESFilmicToneMapping}}>
      <color attach="background" args={['#0b1620']}/>
      <ambientLight intensity={.85}/>
      <directionalLight position={[.25,.45,.9]} color="#e8edf6" intensity={2.2}/>
      <directionalLight position={[-.35,-.25,1]} color="#83b9ec" intensity={.65}/>
      <Shell run={run} r={r} frame={frame} field={field} range={range} onPin={onPin}/>
      <Phases run={run} r={r} views={views} frame={frame} field={field} range={range}/>
      <Marks run={run} r={r} views={views} frame={frame} clock={clock} state={state} onCount={setCount}/>
      <Pin r={r} run={run} index={index}/>
      <Flanges r={r} stations={stations} onPlaced={setPlaced}/>
      <Rig r={r} run={run} index={index} whole={whole}/>
      <Stats onRenderFrame={props.onRenderFrame} publish={setStats}/>
    </Canvas>
    <div className="vx-profile-meta">
      <b>Physical profile · {c.assetId} · cell {index+1} / {c.cells}</b>
      <span>x {p.x.toFixed(3)} m · y {p.y.toFixed(3)} m · s {s.toFixed(3)} / {r.map.length.toFixed(3)} m developed · true scale, ID {(c.diameterM*1000).toFixed(0)} mm · OD {(c.outerM*1000).toFixed(0)} mm</span>
      <span>{stateLabel[state]}{state!=='missing'&&state!=='stopped'?` · ${count} marks`:''} · SIMULATED</span>
      {flagged.conflict.length>0&&<span className="vx-warn" data-testid="profile-conflict">⚠ Inventory conflict at cell {flagged.conflict.join(', ')}: geometry and passage not drawn (solver unchanged)</span>}
      {flagged.sealed.length>0&&<span className="vx-warn">Sealed override at cells {flagged.sealed[0]}–{flagged.sealed.at(-1)} · closure only, inventory unknown</span>}
      {flagged.unknown>0&&<span className="vx-warn muted">{flagged.unknown} cells unavailable · hatched grey, nothing substituted</span>}
      {legend&&<span>{legend} · {range[0]?.toFixed?.(2)} – {range[1]?.toFixed?.(2)} {quantities[field as Field][1]}</span>}
      <span className="muted">Service flanges at {stations.length} mapped 2.3B seats · illustrative, not surveyed joints</span>
    </div>
    <div className="vx-profile-tools">
      <button onClick={()=>setWhole(whole+1)}>Whole profile</button>
      <button onClick={()=>onPin(index)}>Focus pin</button>
    </div>
    <Locator run={run} r={r} views={views} index={index} onPin={onPin}/>
  </div>
}

/** Full-profile locator: horizontal x, ordinate y (vertical ×2 here only), developed s, pin and flagged cells. */
function Locator({run,r,views,index,onPin}:{run:SpatialRun;r:Route;views:CellView[];index:number;onPin:(i:number)=>void}){
  const xs=r.profile.map(p=>p[0]),ys=r.profile.map(p=>p[1])
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys)
  const W=320,H=64,sx=(W-20)/(x1-x0),ex=2,sy=sx*ex
  const X=(x:number)=>10+(x-x0)*sx,Y=(y:number)=>H-14-(y-y0)*sy
  const pin=r.map.at(run.edge.distance[index])!
  return <svg className="vx-locator" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Profile locator"
    onClick={e=>{
      const rect=e.currentTarget.getBoundingClientRect(),x=x0+((e.clientX-rect.left)/rect.width*W-10)/sx
      const k=r.map.knots,profile=r.profile
      for(let i=0;i<profile.length-1;i++)if(x>=profile[i][0]&&x<=profile[i+1][0]){
        const t=(x-profile[i][0])/(profile[i+1][0]-profile[i][0])
        onPin(Math.min(run.config.cells-1,Math.max(0,Math.floor((k[i]+t*(k[i+1]-k[i]))/run.dx))))
      }
    }}>
    <polyline points={r.profile.map(p=>X(p[0])+','+Y(p[1])).join(' ')} className="vx-loc-line"/>
    {views.map((v,i)=>v.state==='consistent'||v.state==='closed'?null:
      <circle key={i} cx={X(r.map.at(run.edge.distance[i])!.x)} cy={Y(r.map.at(run.edge.distance[i])!.y)} r={2.2}
        className={'vx-loc-'+v.state}/>)}
    <circle cx={X(pin.x)} cy={Y(pin.y)} r={4} className="vx-loc-pin"/>
    <text x={10} y={H-2}>x {x0} m</text><text x={W-10} y={H-2} textAnchor="end">{x1} m</text>
    <text x={W/2} y={10} textAnchor="middle">vertical ×{ex} in locator only</text>
  </svg>
}
