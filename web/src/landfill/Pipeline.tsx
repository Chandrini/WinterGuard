import {useLayoutEffect,useMemo,useRef,useEffect} from 'react'
import {useFrame,useThree} from '@react-three/fiber'
import * as T from 'three'
import {pipePath} from './equipment'
import type {Asset} from './site'
import {grade,scales,transfer,value,type Mode,type Network} from './network'
import type {Timeline} from './clock'

export function tint(mode:Mode,n:number,net:Network){
  if(!Number.isFinite(n))return new T.Color('#838992')
  if(mode==='risk'){
    const {warning,elevated,critical}=net.limits
    const base=new T.Color('#455562')
    if(n<warning)return base
    if(n<elevated)return new T.Color('#ffbd36').lerp(new T.Color('#ff7920'),(n-warning)/(elevated-warning))
    return new T.Color('#ff7920').lerp(new T.Color('#ff2820'),Math.min(1,(n-elevated)/(critical-elevated)))
  }
  const [,,lo,hi,a,b,c]=scales[mode]
  const t=T.MathUtils.clamp((n-lo)/(hi-lo),0,1)*2
  return t<1?new T.Color(a).lerp(new T.Color(b),t):new T.Color(b).lerp(new T.Color(c),t-1)
}

const radial=24
export function Pipeline({asset,open,mode,net,t,select,pin}:{pin:number;asset:Asset;open:boolean;mode:Mode;net:Network;t:number;select:(u:number)=>void}){
  const series=net.series[asset.id]
  const cells=series.run.config.cells
  const radius=asset.size[0]*.72
  const shape=useMemo(()=>{
    const path=pipePath(asset)
    const tube=new T.TubeGeometry(path,cells-1,radius,radial)
    const color=new T.BufferAttribute(new Float32Array(tube.attributes.position.count*3),3)
    tube.setAttribute('color',color)
    const indices=tube.index!.array
    if(open){
      const keep=[]
      for(let k=0;k<indices.length;k+=3){
        if(tube.attributes.normal.getZ(indices[k])<.24)keep.push(indices[k],indices[k+1],indices[k+2])
      }
      tube.setIndex(keep)
    }
    const centers=Array.from({length:cells},(_,i)=>path.getPoint(i/(cells-1)))
    const angles=centers.map((_,i)=>new T.Quaternion().setFromUnitVectors(new T.Vector3(0,0,1),path.getTangent(i/(cells-1))))
    const ice=new T.PlaneGeometry(1,1,radial,cells-1)
    const pool=ice.clone()
    return {tube,ice,pool,color,centers,angles}
  },[asset,cells,radius,open])
  useEffect(()=>()=>{shape.tube.dispose();shape.ice.dispose();shape.pool.dispose()},[shape])
  const invalidate=useThree(s=>s.invalidate)
  useLayoutEffect(()=>{
    const v=series.run.frames[t].values
    const scale=radius*2/series.run.config.diameterM
    for(let i=0;i<cells;i++){
      const risk=series.severity[t][i]
      const field=mode==='flow'&&Number.isFinite(risk)&&grade(risk,net.limits)!=='Normal'?'risk':mode
      const c=tint(field,value(series,t,i,field),net)
      const center=shape.centers[i]
      const floor=Number.isFinite(v.iceHeight[i])?v.iceHeight[i]*scale:0
      const liquid=Number.isFinite(v.depthM[i])?v.depthM[i]*scale:0
      for(let j=0;j<=radial;j++){
        const k=i*(radial+1)+j
        shape.color.setXYZ(k,c.r,c.g,c.b)
        if(!open)continue
        for(const geo of [shape.ice,shape.pool]){
          const base=geo===shape.ice?0:floor
          const height=geo===shape.ice?floor:liquid
          const y=base-radius+height*j/radial
          const z=Math.sqrt(Math.max(0,radius**2-y*y))
          geo.attributes.position.setXYZ(k,center.x,center.y+y,center.z+z*.92)
        }
      }
    }
    shape.color.needsUpdate=true
    if(open)for(const g of [shape.ice,shape.pool]){
      g.attributes.position.needsUpdate=true
      g.computeVertexNormals()
      g.computeBoundingSphere()
    }
    invalidate()
  },[t,net,mode,shape,cells,open,radius,series,invalidate])
  return <group position={asset.position} onClick={e=>{
    e.stopPropagation()
    if(e.delta<5){
      const p=e.point.clone().sub(new T.Vector3(...asset.position))
      const i=shape.centers.reduce((b,v,k)=>v.distanceToSquared(p)<shape.centers[b].distanceToSquared(p)?k:b,0)
      select(i/(cells-1))
    }
  }}>
    <mesh geometry={shape.tube}>
      <meshStandardMaterial vertexColors side={T.DoubleSide} roughness={.34} metalness={.24}/>
    </mesh>
    {open&&<>
      <mesh position={shape.centers[pin]} quaternion={shape.angles[pin]}>
        <torusGeometry args={[radius*1.12,.009,8,40]}/><meshBasicMaterial color="#fff0a9"/>
      </mesh>
      <mesh geometry={shape.ice}><meshStandardMaterial side={T.DoubleSide} color="#d2ecff" roughness={.26}/></mesh>
      <mesh geometry={shape.pool}><meshStandardMaterial side={T.DoubleSide} color="#237dec" roughness={.18}/></mesh>
    </>}
  </group>
}

// Project the same smoothed 3D paths into a lightweight overlay. This lets
// chevrons animate without redrawing the static terrain on every display tick.
export function Movement({net,clock,open,mode}:{net:Network;clock:Timeline;open?:string;mode:Mode}){
  const {camera,gl,size}=useThree()
  const paths=useMemo(()=>Object.fromEntries(net.geometry.filter(a=>net.series[a.id]).map(a=>{
    const curve=pipePath(a)
    const world=Array.from({length:257},(_,i)=>curve.getPoint(i/256).add(new T.Vector3(...a.position)))
    return [a.id,{world,length:curve.getLength()}]
  })),[net])
  const draw=useRef(()=>{})
  useFrame(()=>draw.current())
  const {step,visual,playing}=clock
  useLayoutEffect(()=>{
    const pathEl=gl.domElement.closest('.site-stage')!.querySelector<SVGPathElement>('.site-flow path')!
    const project=(p:T.Vector3)=>{
      p.project(camera)
      return [(p.x+1)*size.width/2,(1-p.y)*size.height/2]
    }
    const series=Object.values(net.series)
    const header=series.find(s=>series.some(b=>b.run.edge.to===s.run.edge.from))!
    const arms=series.filter(b=>b.run.edge.to===header?.run.edge.from)
    let handle=0
    function paint(){
      let line=''
      if(!header||!arms.length||(mode!=='flow'&&!open))return
      const now=visual.current
      const spacing=open?.045:.62
      const start=Math.floor(now/spacing)
      for(let n=start-25/spacing;n<start+15/spacing;n++){
        const tick=Math.floor(n)
        const b=arms[Math.abs(tick)%arms.length]
        const state=transfer(b,header,step,now,tick*spacing)
        if(!state)continue
        const path=paths[state.id]
        const u=(state.id===header.run.edge.id?0:1)+state.fromJoin/path.length
        if(u<0||u>=1)continue
        const detail=state.id===open
        if(open&&!detail&&tick%13!==0)continue
        const i=Math.floor(256*u)
        const p=path.world[i].clone().lerp(path.world[i+1],256*u-i)
        if(detail){
          const run=net.series[state.id].run,v=run.frames[step].values
          const j=Math.round(u*(run.config.cells-1))
          const filled=(v.iceHeight[j]+v.depthM[j])/run.config.diameterM
          if(!Number.isFinite(filled)||filled>=1)continue
          const lane=.5+.34*Math.sin(17*tick)
          p.y+=.46*(filled+(1-filled)*lane-.5)
        }
        const [x,y]=project(p)
        const [x0,y0]=project(path.world[i].clone()),[x1,y1]=project(path.world[i+1].clone())
        const angle=Math.atan2((y1-y0)*state.sign,(x1-x0)*state.sign)
        const r=Math.max(2,Math.min(6,camera.zoom*.139))
        const dx=Math.cos(angle)*r,dy=Math.sin(angle)*r
        if(detail)line+='M'+(x-dx*.26)+' '+(y-dy*.26)+'l'+dx*.56+' '+dy*.56
        else for(const offset of [-.6,.6]){
          const a=x+dx*offset,b=y+dy*offset
          line+='M'+(a-dx*.52+dy*.84)+' '+(b-dy*.52-dx*.84)+'L'+(a+dx*.44)+' '+(b+dy*.44)+'L'+(a-dx*.52-dy*.84)+' '+(b-dy*.52+dx*.84)
        }
      }
      pathEl.setAttribute('d',line)
    }
    draw.current=paint
    function animate(){paint();if(playing)handle=requestAnimationFrame(animate)}
    animate()
    return ()=>{cancelAnimationFrame(handle);draw.current=()=>{};pathEl.setAttribute('d','')}
  },[gl,paths,size,mode,net,camera,step,visual,playing,open])
  return null
}
