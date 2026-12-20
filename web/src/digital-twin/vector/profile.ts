// WinterGuard 2.3C.2 · physical pipe profile helpers.
// TypeScript port of the reviewed Vector 2.3C.1 helpers `stationMap`, `cutShell`, `ribbons` and
// `field` (docs/assets/vector-2.3c.1/runtime.mjs) plus the geometry builders that bind them to the
// existing numerical snapshots. Presentation only: nothing here feeds or repairs the solver.
import * as T from 'three'
import type {SpatialRun,Snapshot} from '../spatial/model'
import {cellPhase,type CellPhase} from './section'

export type Profile=readonly (readonly number[])[]
export interface StationPoint {x:number;y:number;reach:number;t:number;nearest:number}
export interface StationMap {knots:number[];length:number;at(s:number):StationPoint|null}

function right(a:ArrayLike<number>,s:number){
  let l=0,h=a.length
  while(l<h){const m=(l+h)>>>1;if(a[m]<=s)l=m+1;else h=m}
  return l
}
/** Anchored piecewise-linear developed station ↔ planar [horizontal, ordinate] map. Knots exact. */
export function stationMap(profile:Profile,centres:ArrayLike<number>):StationMap{
  if(!profile||profile.length<2||!centres?.length)throw RangeError('empty grid')
  const knots=[0]
  for(let i=0;i<profile.length;i++){
    const [x,y]=profile[i]
    if(!Number.isFinite(x)||!Number.isFinite(y))throw RangeError('invalid profile')
    if(i===0)continue
    const [a,b]=profile[i-1]
    if(x<=a)throw RangeError('use authored 3D polyline for vertical or folded routes')
    knots.push(knots[i-1]+Math.hypot(x-a,y-b))
  }
  const length=knots[knots.length-1]
  for(let i=0;i<centres.length;i++){
    const s=centres[i]
    if(!Number.isFinite(s)||s<0||s>length||(i>0&&s<=centres[i-1]))throw RangeError('invalid centres')
  }
  function at(s:number):StationPoint|null{
    if(!Number.isFinite(s)||s<0||s>length)return null
    const i=Math.min(knots.length-2,right(knots,s)-1)
    const t=(s-knots[i])/(knots[i+1]-knots[i])
    const [x,y]=profile[i],[X,Y]=profile[i+1]
    const b=Math.min(centres.length-1,right(centres,s))
    const a=Math.max(0,b-1)
    const nearest=(s-centres[a]<=centres[b]-s)?a:b
    return {x:x+(X-x)*t,y:y+(Y-y)*t,reach:i,t,nearest}
  }
  return {knots,length,at}
}

/** Planar route frame: unit tangent per reach and the in-plane normal (projected gravity-up). */
export interface Route {
  map:StationMap; profile:Profile; tangents:[number,number][]
  /** World [x,y] of normal offset n (m) at developed station s. Bisector miter exactly at interior knots. */
  offset(s:number,n:number):[number,number]
  /** Inverse of the same anchored map: nearest developed station to a planar point, or null. */
  station(x:number,y:number):number|null
}
export function route(profile:Profile,centres:ArrayLike<number>):Route{
  const map=stationMap(profile,centres)
  const tangents=profile.slice(1).map((p,i)=>{
    const dx=p[0]-profile[i][0],dy=p[1]-profile[i][1],l=Math.hypot(dx,dy)
    return [dx/l,dy/l] as [number,number]
  })
  function offset(s:number,n:number):[number,number]{
    const p=map.at(s)
    if(!p)return [NaN,NaN]
    const k=map.knots.indexOf(s)
    if(k>0&&k<map.knots.length-1){
      const [u,v]=tangents[k-1],[U,V]=tangents[k],denom=1+u*U+v*V
      return [p.x-(v+V)/denom*n,p.y+(u+U)/denom*n]
    }
    const [u,v]=tangents[Math.min(p.reach,tangents.length-1)]
    return [p.x-v*n,p.y+u*n]
  }
  function station(x:number,y:number){
    if(!Number.isFinite(x)||!Number.isFinite(y))return null
    let best=Infinity,result:number|null=null
    for(let i=0;i<tangents.length;i++){
      const [a,b]=profile[i],[u,v]=tangents[i],len=map.knots[i+1]-map.knots[i]
      const t=Math.max(0,Math.min(len,(x-a)*u+(y-b)*v))
      const d=Math.hypot(a+u*t-x,b+v*t-y)
      if(d<best){best=d;result=map.knots[i]+t}
    }
    return result
  }
  return {map,profile,tangents,offset,station}
}

/** Planar physical shell (runtime.mjs `cutShell`, unchanged algorithm). Points strictly increasing in x, every knot included. */
export function cutShell(points:[number,number][],innerR:number,outerR:number,steps=32,kept=234){
  if(![innerR,outerR,kept].every(Number.isFinite)||!(outerR>innerR&&innerR>0)||
    !Number.isInteger(steps)||steps<3||!(kept>0&&kept<=360)||points.length<2)throw RangeError('shell')
  const pos:number[]=[],indices:number[]=[],kind:number[]=[],hard=new Map<string,number>()
  const keep=kept*Math.PI/180,start=1.5*Math.PI-keep/2,tangent:[number,number][]=[]
  for(let i=0;i<points.length;i++){
    const [x,y]=points[i]
    if(!Number.isFinite(x)||!Number.isFinite(y))throw RangeError('nonfinite point')
    if(!i)continue
    const [a,b]=points[i-1]
    if(x<=a)throw RangeError('use transported frame')
    const length=Math.hypot(x-a,y-b)
    tangent.push([(x-a)/length,(y-b)/length])
  }
  const quad=(a:number,b:number,c:number,d:number)=>{indices.push(a,b,d,b,c,d)}
  function cap(key:number,...ids:number[]){
    const mapped=ids.map(id=>{
      const ref=key+':'+id
      if(!hard.has(ref)){
        hard.set(ref,pos.length/3)
        pos.push(pos[id*3],pos[id*3+1],pos[id*3+2])
        kind.push(2)
      }
      return hard.get(ref)!
    }) as [number,number,number,number]
    quad(...mapped)
  }
  const caps:number[][]=[],stride=2*(steps+1)
  for(let i=0;i<points.length;i++){
    const [x,y]=points[i]
    const [u,v]=tangent[Math.max(0,i-1)],[U,V]=tangent[Math.min(i,tangent.length-1)]
    const denom=1+u*U+v*V
    if(denom<1e-6)throw RangeError('degenerate miter')
    const nx=-(v+V)/denom,ny=(u+U)/denom
    for(let j=0;j<=steps;j++){
      const a=start+keep*j/steps
      for(const r of [outerR,innerR]){
        const h=r*Math.cos(a)
        kind.push(r===outerR?0:1)
        pos.push(x+nx*h,y+ny*h,r*Math.sin(a))
      }
      const p=i*stride+2*j
      if(i){
        const q=p-stride
        if((pos[p*3]-pos[q*3])*u+(pos[p*3+1]-pos[q*3+1])*v<=0)
          throw RangeError('overlapping miters: coarsen shell rings near knot, not numerical cells')
        if(j){quad(q-2,q,p,p-2);quad(q-1,p-1,p+1,q+1)}
        if(kept<360&&j===0)caps.push([0,q,p,p+1,q+1])
        if(kept<360&&j===steps)caps.push([1,q,q+1,p+1,p])
      }
      if(j&&i===0)caps.push([2,p-2,p-1,p+1,p])
      if(j&&i===points.length-1)caps.push([3,p-2,p,p+1,p-1])
    }
  }
  for(const [key,...ids] of caps)cap(key,...ids)
  const geometry=new T.BufferGeometry()
  geometry.setAttribute('surfaceKind',new T.Uint8BufferAttribute(kind,1))
  geometry.setAttribute('position',new T.Float32BufferAttribute(pos,3))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  return geometry
}

/** Numeric sRGB ramp lookup (runtime.mjs `field`). Values are clamped; callers label overflow. */
export function field(value:number,lo:number,hi:number,colors:number[][]):number[]|null{
  if(![value,lo,hi].every(Number.isFinite)||!(hi>lo)||colors.length<2)return null
  const u=Math.min(1,Math.max(0,(value-lo)/(hi-lo)))*(colors.length-1)
  const i=Math.min(colors.length-2,Math.floor(u))
  return colors[i].map((c,k)=>c+(colors[i+1][k]-c)*(u-i))
}

// ---------------------------------------------------------------------------------------------
// Phase geometry. One constant partition per numerical cell, split at knots. Every vertex comes
// from the same `section()` result that the cross-section diagram and the readout use.

export type CellState='consistent'|'closed'|'conflict'|'unknown'|'sealed'
export interface CellView {phase:CellPhase;state:CellState;s0:number;s1:number}
/**
 * Classifies every cell of a frame. `sealed` is the explicit synthetic Sealed override
 * (open area 0 with unknown inventory). It is drawn as a closure, never as a known mass.
 */
export function cells(run:SpatialRun,frame:Snapshot):CellView[]{
  const n=run.config.cells,L=run.dx*n
  return Array.from({length:n},(_,i)=>{
    const phase=cellPhase(run,frame,i)
    const v=frame.values
    const sealed=v.areaM2[i]===0&&!Number.isFinite(v.iceKg[i])
    return {phase,state:sealed?'sealed':phase.status,s0:Math.max(0,i*run.dx),s1:Math.min(L,(i+1)*run.dx)}
  })
}
/** Sub-intervals of [s0,s1] split at interior knots. */
export function pieces(r:Route,s0:number,s1:number){
  const cuts=[s0,...r.map.knots.filter(k=>k>s0+1e-12&&k<s1-1e-12),s1]
  return cuts.slice(1).map((b,i)=>[cuts[i],b] as const)
}
const chord=(r:number,n:number)=>Math.sqrt(Math.max(0,r*r-n*n))

export interface PhaseMesh {
  ice:Float32Array; iceNormal:Float32Array; iceKind:Float32Array
  liquid:Float32Array; liquidNormal:Float32Array; liquidKind:Float32Array
  gas:Float32Array; gasCell:Uint16Array
  sealed:Float32Array; conflict:Float32Array; unknown:Float32Array
  /** Per-cell analytic areas of what was tessellated (m²) for verification, NaN where nothing drawn. */
  drawn:{bottom:Float64Array;liquid:Float64Array;wall:Float64Array;gas:Float64Array}
}
class Buf {
  p:number[]=[];n:number[]=[];k:number[]=[]
  tri(a:number[],b:number[],c:number[],normal:number[],kind=0){
    this.p.push(...a,...b,...c);for(let i=0;i<3;i++){this.n.push(...normal);this.k.push(kind)}
  }
  quad(a:number[],b:number[],c:number[],d:number[],normal:number[],kind=0){
    this.tri(a,b,c,normal,kind);this.tri(a,c,d,normal,kind)
  }
}
/**
 * Half-section phase solids (z ≤ 0, cut plane z = 0 facing the camera) for one frame.
 * Bottom ice, liquid and annular wall ice are swept as constant cell partitions; gas is a cut-plane
 * band used only for open-gas scalars. Conflict, unknown and missing cells produce no geometry.
 */
export function phaseMesh(r:Route,views:CellView[],R:number,arc=10):PhaseMesh{
  const ice=new Buf(),liquid=new Buf(),gas:number[]=[],gasCell:number[]=[],sealed:number[]=[],conflict:number[]=[],unknown:number[]=[]
  const n=views.length
  const drawn={bottom:new Float64Array(n).fill(NaN),liquid:new Float64Array(n).fill(NaN),
    wall:new Float64Array(n).fill(NaN),gas:new Float64Array(n).fill(NaN)}
  const P=(s:number,nn:number,z:number)=>{const [x,y]=r.offset(s,nn);return [x,y,z]}
  // Convex half region n∈[lo,hi] of disk radius rad (z ≤ 0) as a polygon in (n,z).
  function region(rad:number,lo:number,hi:number){
    lo=Math.max(-rad,lo);hi=Math.min(rad,hi)
    if(!(hi>lo))return null
    const pts:[number,number][]=[[hi,0]]
    for(let k=0;k<=arc;k++){const nn=hi+(lo-hi)*k/arc;pts.push([nn,-chord(rad,nn)])}
    pts.push([lo,0])
    return pts
  }
  function solid(buf:Buf,s0:number,s1:number,rad:number,lo:number,hi:number,top:boolean,kind:number){
    const poly=region(rad,lo,hi)
    if(!poly)return
    const [ax,ay]=r.offset(s1,0),[bx,by]=r.offset(s0,0),len=Math.hypot(ax-bx,ay-by)
    const t=[(ax-bx)/len,(ay-by)/len,0],up=[-t[1],t[0],0]
    // Cut face in the plane z = 0.
    buf.quad(P(s0,lo,0),P(s1,lo,0),P(s1,hi,0),P(s0,hi,0),[0,0,1],kind)
    // Upper chord surface.
    if(top){const w=chord(rad,hi);buf.quad(P(s0,hi,0),P(s1,hi,0),P(s1,hi,-w),P(s0,hi,-w),up,kind+2)}
    // End caps (fan; region is convex).
    for(const [s,sign] of [[s0,-1],[s1,1]] as const)for(let k=1;k<poly.length-1;k++){
      const a=P(s,poly[0][0],poly[0][1]),b=P(s,poly[k][0],poly[k][1]),c=P(s,poly[k+1][0],poly[k+1][1])
      buf.tri(a,sign>0?b:c,sign>0?c:b,t.map(x=>x*sign),kind)
    }
  }
  function annulus(buf:Buf,s0:number,s1:number,inner:number,outer:number){
    const steps=2*arc
    const [ax,ay]=r.offset(s1,0),[bx,by]=r.offset(s0,0),len=Math.hypot(ax-bx,ay-by)
    const t=[(ax-bx)/len,(ay-by)/len,0],up=[-t[1],t[0],0]
    buf.quad(P(s0,inner,0),P(s1,inner,0),P(s1,outer,0),P(s0,outer,0),[0,0,1],1)
    buf.quad(P(s0,-outer,0),P(s1,-outer,0),P(s1,-inner,0),P(s0,-inner,0),[0,0,1],1)
    for(let k=0;k<steps;k++){
      const a0=Math.PI*k/steps,a1=Math.PI*(k+1)/steps
      const n0=inner*Math.cos(a0),z0=-inner*Math.sin(a0),n1=inner*Math.cos(a1),z1=-inner*Math.sin(a1)
      const mid=(a0+a1)/2,normal=[-(up[0]*Math.cos(mid)),-(up[1]*Math.cos(mid)),Math.sin(mid)]
      buf.quad(P(s0,n0,z0),P(s0,n1,z1),P(s1,n1,z1),P(s1,n0,z0),normal,1)
      for(const [s,sign] of [[s0,-1],[s1,1]] as const){
        const o0=[outer*Math.cos(a0),-outer*Math.sin(a0)],o1=[outer*Math.cos(a1),-outer*Math.sin(a1)]
        const q=[P(s,n0,z0),P(s,n1,z1),P(s,o1[0],o1[1]),P(s,o0[0],o0[1])]
        if(sign>0)buf.quad(q[0],q[1],q[2],q[3],t,1);else buf.quad(q[3],q[2],q[1],q[0],t.map(x=>-x),1)
      }
    }
  }
  views.forEach((view,i)=>{
    const {state,phase}=view,s=phase.shape
    const flag=state==='sealed'?sealed:state==='conflict'?conflict:state==='unknown'?unknown:null
    if(flag){
      for(const [a,b] of pieces(r,view.s0,view.s1))flag.push(...P(a,-R,0),...P(b,-R,0),...P(b,R,0),...P(a,-R,0),...P(b,R,0),...P(a,R,0))
      return
    }
    if(!s||(state!=='consistent'&&state!=='closed'))return
    const rr=Math.sqrt(Math.max(0,R*R-s.wall/Math.PI))
    drawn.bottom[i]=s.bottom;drawn.liquid[i]=s.liquid;drawn.wall[i]=s.wall;drawn.gas[i]=s.gas
    for(const [a,b] of pieces(r,view.s0,view.s1)){
      if(s.wall>1e-12*R*R)annulus(ice,a,b,rr,R)
      if(s.bottom>0)solid(ice,a,b,rr,-rr,s.floor,true,0)
      if(s.liquid>0)solid(liquid,a,b,rr,s.floor,s.level,true,0)
      if(s.gas>0){
        const lo=Math.max(-rr,s.level),q=[P(a,lo,0),P(b,lo,0),P(b,rr,0),P(a,lo,0),P(b,rr,0),P(a,rr,0)]
        for(const v of q)gas.push(...v)
        for(let k=0;k<6;k++)gasCell.push(i)
      }
    }
  })
  return {ice:new Float32Array(ice.p),iceNormal:new Float32Array(ice.n),iceKind:new Float32Array(ice.k),
    liquid:new Float32Array(liquid.p),liquidNormal:new Float32Array(liquid.n),liquidKind:new Float32Array(liquid.k),
    gas:new Float32Array(gas),gasCell:Uint16Array.from(gasCell),sealed:new Float32Array(sealed),
    conflict:new Float32Array(conflict),unknown:new Float32Array(unknown),drawn}
}

// ---------------------------------------------------------------------------------------------
// Gas passage bounds for directional marks, rebuilt from the same phase partition.

export interface Bounds {origin:number;dx:number;floor:Float64Array;ceiling:Float64Array}
/**
 * Horizontal slab bounds (world Y) of the open gas region on the cut plane. Each slab takes the
 * highest lower boundary (liquid surface, ice surface or residual bore) and the lowest roof of every
 * cell piece that crosses it, dilated by one slab. Any slab touched by a cell without a drawable open
 * passage (sealed, conflict, unknown, closed or zero gas) is invalid (NaN).
 */
export function gasBounds(r:Route,views:CellView[],R:number,slab=.01):Bounds{
  const xs=r.profile.map(p=>p[0]),origin=xs[0]-R,end=xs[xs.length-1]+R
  const count=Math.ceil((end-origin)/slab)
  const floor=new Float64Array(count).fill(-Infinity),ceiling=new Float64Array(count).fill(Infinity)
  const bad=new Uint8Array(count)
  const index=(x:number)=>Math.floor((x-origin)/slab)
  function mark(x0:number,y0:number,x1:number,y1:number,low:boolean){
    if(x1<x0)[x0,y0,x1,y1]=[x1,y1,x0,y0]
    for(let j=Math.max(0,index(x0)-1);j<=Math.min(count-1,index(x1)+1);j++){
      const a=Math.max(x0,origin+j*slab),b=Math.min(x1,origin+(j+1)*slab)
      const ya=x1>x0?y0+(y1-y0)*(Math.min(Math.max(a,x0),x1)-x0)/(x1-x0):y0
      const yb=x1>x0?y0+(y1-y0)*(Math.min(Math.max(b,x0),x1)-x0)/(x1-x0):y1
      if(low)floor[j]=Math.max(floor[j],ya,yb)
      else ceiling[j]=Math.min(ceiling[j],ya,yb)
    }
  }
  views.forEach(view=>{
    const s=view.phase.shape
    const open=!!s&&view.state==='consistent'&&s.gas>1e-12
    for(const [a,b] of pieces(r,view.s0,view.s1)){
      if(!open){
        const xa=[r.offset(a,-R)[0],r.offset(a,R)[0],r.offset(b,-R)[0],r.offset(b,R)[0]]
        for(let j=Math.max(0,index(Math.min(...xa))-1);j<=Math.min(count-1,index(Math.max(...xa))+1);j++)bad[j]=1
        continue
      }
      const rr=Math.sqrt(Math.max(0,R*R-s!.wall/Math.PI)),lo=Math.max(-rr,s!.level)
      const [x0,y0]=r.offset(a,lo),[x1,y1]=r.offset(b,lo)
      const [X0,Y0]=r.offset(a,rr),[X1,Y1]=r.offset(b,rr)
      mark(x0,y0,x1,y1,true)
      mark(X0,Y0,X1,Y1,false)
    }
  })
  for(let j=0;j<count;j++)if(bad[j]||!Number.isFinite(floor[j])||!Number.isFinite(ceiling[j])||ceiling[j]<=floor[j]){
    floor[j]=NaN;ceiling[j]=NaN
  }
  return {origin,dx:slab,floor,ceiling}
}

// ---------------------------------------------------------------------------------------------
// Directional marks: deterministic seeds, advanced with the supplied signed cell velocity against
// the shared display clock (no second clock). Travel coordinate τ = ∫ ds / |v(s)|.

export type FlowState='forward'|'reverse'|'stopped'|'missing'|'blocked'
export interface Mark {center:number;lane:number;v:number;s:number}
/** Visual deadband (m/s). A display assumption, not a numerical threshold. Near-zero readings stay visible as numbers. */
export const deadband=.02
export function flowState(frame:Snapshot,views:CellView[]):FlowState{
  const q=frame.flowM3h
  if(!Number.isFinite(q))return 'missing'
  if(views.some(v=>v.state==='sealed'||v.state==='conflict'))return 'blocked'
  if(Math.abs(q)<1e-12)return 'stopped'
  return q>0?'forward':'reverse'
}
/** Connected runs of cells with a drawable open passage and finite, same-sign, above-deadband velocity. */
export function openRuns(frame:Snapshot,views:CellView[]){
  const runs:{a:number;b:number;sign:number}[]=[]
  let start=-1,sign=0
  views.forEach((view,i)=>{
    const v=frame.values.velocity[i],s=view.phase.shape
    const ok=view.state==='consistent'&&!!s&&s.gas>1e-12&&Number.isFinite(v)&&Math.abs(v)>=deadband
    const sg=ok?Math.sign(v):0
    if(start>=0&&(!ok||sg!==sign)){runs.push({a:start,b:i-1,sign});start=-1}
    if(ok&&start<0){start=i;sign=sg}
  })
  if(start>=0)runs.push({a:start,b:views.length-1,sign})
  return runs
}
function hash(k:number){let h=Math.imul(k+1,2654435761)>>>0;h^=h>>>15;h=Math.imul(h,2246822519)>>>0;return (h>>>0)/4294967296}
/**
 * Mark positions at display time `visual` (shared timeline seconds / 240). Deterministic: the same
 * frame and time always give the same marks, so seek reconstructs and pause freezes.
 */
export function marks(r:Route,run:SpatialRun,frame:Snapshot,views:CellView[],count:number,visual:number):Mark[]{
  const runs=openRuns(frame,views)
  const dx=run.dx,total=runs.reduce((sum,q)=>sum+(q.b-q.a+1),0)
  if(!total||!Number.isFinite(visual))return []
  const out:Mark[]=[]
  let k=0
  for(const q of runs){
    const share=Math.max(1,Math.round(count*(q.b-q.a+1)/total))
    const tau=[0]
    for(let i=q.a;i<=q.b;i++)tau.push(tau[tau.length-1]+dx/Math.abs(frame.values.velocity[i]))
    const span=tau[tau.length-1],s0=q.a*dx,length=(q.b-q.a+1)*dx
    for(let m=0;m<share&&out.length<count;m++,k++){
      const progress=((hash(k)*span+q.sign*visual)%span+span)%span
      const j=Math.min(q.b-q.a,right(tau,progress)-1)
      const s=s0+j*dx+(progress-tau[j])*Math.abs(frame.values.velocity[q.a+j])
      if(!(s>=s0&&s<=s0+length))continue
      const p=r.map.at(s)
      if(!p)continue
      out.push({center:p.x,lane:.2+.6*hash(k+97),v:frame.values.velocity[q.a+j],s})
    }
  }
  return out
}

// Ribbon batch (runtime.mjs `ribbons`, same clearance algorithm; z offset added for the cut plane).
const u=[0,.22,.47,.65,.72,.721,.84,1]
const w=[.00035,.0009,.0015,.00195,.0021,.0061,.0036,.00014]
export function ribbons(capacity=24,{lengthScale=1,opacity=1,hz=24,z=0}={}){
  if(!(Number.isFinite(lengthScale)&&lengthScale>0&&lengthScale<=2&&Number.isFinite(opacity)&&opacity>=0&&opacity<=1&&
    Number.isFinite(hz)&&hz>0&&hz<=120))throw RangeError('invalid display settings')
  if(!Number.isInteger(capacity)||capacity<1||capacity>80)throw Error('budget')
  const position=new T.BufferAttribute(new Float32Array(capacity*48),3).setUsage(T.DynamicDrawUsage)
  const color=new T.BufferAttribute(new Float32Array(capacity*48),3)
  const index=new Uint16Array(capacity*42)
  const ramp=['#299c91','#37c5b6','#63ead6','#8cfce2','#baffdd','#ceffe4','#ceffe4','#effff5']
  for(let i=0;i<capacity;i++)for(let k=0;k<8;k++){
    const a=i*16+k*2,c=new T.Color(ramp[k])
    for(const v of [a,a+1])color.setXYZ(v,c.r,c.g,c.b)
    if(k<7)index.set([a,a+2,a+3,a,a+3,a+1],i*42+6*k)
  }
  const geo=new T.BufferGeometry()
  geo.setAttribute('position',position);geo.setAttribute('color',color)
  geo.setIndex(new T.BufferAttribute(index,1));geo.setDrawRange(0,0)
  const material=new T.MeshBasicMaterial({vertexColors:true,side:T.DoubleSide,depthTest:true,toneMapped:false,
    opacity,transparent:opacity<1,depthWrite:opacity===1})
  material.forceSinglePass=true
  const mesh=new T.Mesh(geo,material)
  mesh.frustumCulled=false
  mesh.raycast=()=>{}
  const low=new Float64Array(8),high=new Float64Array(8),x=new Float64Array(8)
  let last=-Infinity
  function due(nowMs:number,force=false){
    if(!Number.isFinite(nowMs))return false
    if(!force&&nowMs>=last&&nowMs-last<1000/hz)return false
    last=nowMs
    return true
  }
  /** Returns submitted count. Every vertex is kept inside [floor, ceiling] of all slabs it spans. */
  function update(list:{center:number;lane:number;v:number}[],b:Bounds|null,signedQ:number){
    geo.setDrawRange(0,0)
    const {origin,dx,floor,ceiling}=b??{origin:NaN,dx:NaN,floor:[] as unknown as Float64Array,ceiling:[] as unknown as Float64Array}
    if(!list||!floor.length||!ceiling.length||!opacity)return 0
    if(!Number.isFinite(signedQ)||signedQ===0||!Number.isFinite(dx)||dx<=0||!Number.isFinite(origin))return 0
    let count=0
    outer:for(const {center,lane,v} of list){
      if(count>=capacity)break
      if(!Number.isFinite(center)||!Number.isFinite(lane)||lane<0||lane>1)continue
      if(!Number.isFinite(v)||v*signedQ<=0)continue
      const length=lengthScale*Math.sign(v)*Math.min(.082,.014+.026*Math.abs(v))
      low.fill(-Infinity);high.fill(Infinity)
      for(let i=0;i<8;i++){
        x[i]=center+(u[i]-.5)*length
        if(!i)continue
        const a=Math.floor((Math.min(x[i],x[i-1])-origin-.00001)/dx)
        const bb=Math.floor((Math.max(x[i],x[i-1])-origin+.00001)/dx)
        if(a<0||bb>=floor.length||bb>=ceiling.length)continue outer
        for(let j=a;j<=bb;j++){
          if(!Number.isFinite(floor[j])||!Number.isFinite(ceiling[j]))continue outer
          low[i]=Math.max(low[i],floor[j]);low[i-1]=Math.max(low[i-1],floor[j])
          high[i]=Math.min(high[i],ceiling[j]);high[i-1]=Math.min(high[i-1],ceiling[j])
        }
      }
      for(let i=0;i<8;i++){
        const gap=high[i]-low[i]
        if(gap<.002)continue outer
        const rr=Math.min(w[i],gap*.29)
        const y=low[i]+rr+.00025+lane*(gap-2*rr-.0005)
        const id=count*16+2*i
        position.setXYZ(id,x[i],y-rr,z)
        position.setXYZ(id+1,x[i],y+rr,z)
      }
      count++
    }
    geo.setDrawRange(0,count*42)
    position.needsUpdate=true
    return count
  }
  return {mesh,position,due,update,dispose(){geo.dispose();material.dispose()}}
}

// ---------------------------------------------------------------------------------------------
// Hardware seats. The only supported service seats are the 2.3B procedural line-flange seats
// (display segment midpoints after trim). They are mapped to physical stations by station identity
// through the approved anchors (well-a, trap-a, join): same reach, same fraction of reach length.
export function seatStations(displayPoints:[number,number,number][],seats:{position:{x:number;y:number;z:number}}[],map:StationMap){
  if(displayPoints.length!==map.knots.length)return []
  return seats.map(seat=>{
    let best=Infinity,result=NaN
    for(let i=0;i<displayPoints.length-1;i++){
      const a=displayPoints[i],b=displayPoints[i+1]
      const d=[b[0]-a[0],b[1]-a[1],b[2]-a[2]],len=Math.hypot(...d)
      const q=[seat.position.x-a[0],seat.position.y-a[1],seat.position.z-a[2]]
      const t=(q[0]*d[0]+q[1]*d[1]+q[2]*d[2])/len
      const off=Math.hypot(q[0]-d[0]*t/len,q[1]-d[1]*t/len,q[2]-d[2]*t/len)
      if(t>=0&&t<=len&&off<best){best=off;result=map.knots[i]+t/len*(map.knots[i+1]-map.knots[i])}
    }
    return best<1e-6?result:NaN
  }).filter(Number.isFinite)
}
