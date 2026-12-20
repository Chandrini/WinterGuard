import {displayRoute} from './layout'
import * as T from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js'
import type {Asset,Point} from './site'

const steel=0xa7b2bb,iron=0x363d44,black=0x151e25,blue=0x1263ac,orange=0xe18a21
const yellow=0xf3ae32,white=0xeff6ff,cement=0x858482
const V=(p:Point)=>new T.Vector3(...p)
const up=new T.Vector3(0,1,0)
const tau=Math.PI*2

// Bake fittings into one geometry per finish per asset, retaining the asset root for picking.
export function build(a:Asset, fittingsOnly=false, skipLineFlanges=false){
  const batches:T.BufferGeometry[][]=[[],[]]
  const group=new T.Group()
  group.name=a.id
  group.position.set(...a.position)
  function part(g:T.BufferGeometry,color:number){
    const geo=g.index?g.toNonIndexed():g
    const c=new T.Color(color)
    const values=new Float32Array(geo.attributes.position.count*3)
    for(let i=0;i<values.length;i+=3)c.toArray(values,i)
    geo.setAttribute('color',new T.BufferAttribute(values,3))
    batches[+([steel,iron,blue,orange,yellow].includes(color))].push(geo)
  }
  function box(x:number,y:number,z:number,w:number,h:number,d:number,c:number,r=0){
    const g=r?new RoundedBoxGeometry(w,h,d,2,r):new T.BoxGeometry(w,h,d)
    part(g.translate(x,y,z),c)
  }
  function rod(p:Point,q:Point,r:number,c:number,n=20,r2=r){
    const v=V(q).sub(V(p))
    const g=new T.CylinderGeometry(r2,r,v.length(),n)
    g.applyQuaternion(new T.Quaternion().setFromUnitVectors(up,v.normalize()))
    part(g.translate(...V(p).lerp(V(q),.5).toArray()),c)
  }
  function vertical(x:number,y:number,z:number,r:number,h:number,c:number,n=28){
    rod([x,y-h/2,z],[x,y+h/2,z],r,c,n)
  }
  function ring(y:number,r:number,b:number,c:number){
    part(new T.TorusGeometry(r,b,8,56).rotateX(Math.PI/2).translate(0,y,0),c)
  }
  function flange(p:T.Vector3,d:T.Vector3,r:number){
    const at=(s:number)=>p.clone().addScaledVector(d,r*s).toArray()
    rod(at(-.52),at(.52),r*1.14,iron)
    for(const i of [-1,1])rod(at(.05*i),at(.34*i),1.48*r,steel)
    const rot=new T.Quaternion().setFromUnitVectors(up,d)
    for(let j=0;j<8;j++){
      const v=new T.Vector3(Math.cos(j*tau/8),0,Math.sin(j*tau/8)).multiplyScalar(1.27*r).applyQuaternion(rot).add(p)
      rod(v.clone().addScaledVector(d,-.44*r).toArray(),v.addScaledVector(d,.44*r).toArray(),.12*r,iron,6)
    }
  }
  if(a.route){
    const r=a.size[0]*(fittingsOnly?.72:.5)
    const path=pipePath(a)
    path.curves.forEach(segment=>{
      if(!(segment instanceof T.LineCurve3))return
      const prev=segment.v1,to=segment.v2,d=to.clone().sub(prev).normalize()
      const len=prev.distanceTo(to)
      if(len<.28||a.id==='lr-01'&&Math.abs(d.x)>.99&&prev.y<2)return
      if(!skipLineFlanges)for(const seat of segmentSeats(a,prev,to))flange(seat.position,d,r)
      if(a.id==='ld-01'){
        for(let s=.12;s<len;s+=.29){
          const p=prev.clone().addScaledVector(d,s)
          rod([p.x,p.y,p.z+r-.013],[p.x,p.y,p.z+r+.009],.047,black,10)
          rod([p.x,p.y+r-.013,p.z],[p.x,p.y+r+.009,p.z],.047,black,10)
        }
      }
    })
    if(a.id==='ls-02'||a.id==='lr-01'){
      const p=path.getPoint(a.id==='ls-02'?1:0)
      const axis=a.id==='ls-02'?new T.Vector3(1,0,0):up
      rod(p.clone().addScaledVector(axis,-.025).toArray(),p.clone().addScaledVector(axis,.035).toArray(),.183,steel)
    }
    const length=path.getLength()
    if(!fittingsOnly)part(new T.TubeGeometry(path,Math.ceil(length*(a.id==='lr-01'?32:9)),r,24),a.system==='Leachate'?orange:black)
    for(let s=.14;!fittingsOnly&&s<length;s+=.75){
      const p=path.getPointAt(s/length),d=path.getTangentAt(s/length)
      rod(p.toArray(),p.addScaledVector(d,.026).toArray(),r*1.014,a.system==='Leachate'?yellow:0x298aa2)
    }
  }
  if(a.kind==='well'){
    group.scale.set(a.size[0]/.58,a.size[1]/8.7,a.size[2]/.58)
    vertical(0,-3.18,0,.21,8.5,black)
    for(let i=0;i<18;i++){
      const y=-7.2+i*.17
      vertical(0,y,0,.222,.064,iron)
      box(0,y,.21,.16,.034,.023,0x050709)
    }
    for(const y of [-4.05,-2.3,-.22,.42,.84])flange(new T.Vector3(0,y,0),up,.22)
    vertical(0,.13,0,.38,.25,cement)
    vertical(0,1.11,0,.08,.39,steel)
    box(0,1.34,0,.99,.09,.12,yellow,.032)
    vertical(0,1.39,0,.075,.075,iron,6)
    rod([0,.66,0],[.46,.66,0],.064,steel)
    rod([.46,.66,0],[.46,.66,.12],.176,iron)
    rod([.46,.66,.12],[.46,.66,.13],.14,white)
    rod([.46,.66,.14],[.4,.76,.14],.012,black)
  }
  if(a.kind==='tank'){
    group.scale.set(a.size[0]/3.7,a.size[1]/4.6,a.size[2]/3.7)
    vertical(0,.11,0,2.09,.32,cement,64)
    vertical(0,2.12,0,1.65,3.8,steel,80)
    rod([0,4,0],[0,4.29,0],1.68,steel,80,.26)
    for(const y of [.28,.36,1.52,2.77,3.98])ring(y,1.66,.036,iron)
    vertical(0,4.34,0,.21,.24,iron)
    for(const y of [4.38,4.77])ring(y,1.69,.031,yellow)
    for(let j=0;j<20;j++){
      const t=tau*j/20
      vertical(Math.cos(t)*1.69,4.37,Math.sin(t)*1.69,.031,.83,yellow,8)
    }
    for(const x of [-.28,.28])vertical(x,2.54,1.77,.042,4.55,iron,10)
    for(let i=0;i<16;i++)rod([-.28,.38+.28*i,1.77],[.28,.38+.28*i,1.77],.029,yellow,8)
    for(let i=0;i<6;i++)part(new T.TorusGeometry(.41,.024,6,20,Math.PI).rotateX(Math.PI/2).translate(0,1.95+i*.53,1.73),steel)
    box(.79,2.4,1.49,.64,.4,.045,white)
    box(.79,2.51,1.52,.58,.1,.016,orange)
  }
  if(a.kind==='junction')part(new T.SphereGeometry(.5,24,18).scale(...a.size),iron)
  if(a.kind==='trap'){
    group.scale.set(a.size[0]/.65,a.size[1]/1.32,a.size[2]/.65)
    vertical(0,-.29,0,.118,.65,black)
    vertical(0,-.86,0,.29,.73,steel)
    for(const y of [-.54,-1.19])vertical(0,y,0,.33,.082,iron)
    vertical(0,-1.32,0,.086,.19,yellow)
    box(0,-.89,.294,.108,.45,.034,blue)
  }
  if(['pump','blower','sump'].includes(a.kind)){
    const surface=a.kind==='blower',sump=a.kind==='sump'
    const w=surface?5.8:sump?4.3:5.65,h=surface?3.65:sump?2.24:2.2,d=surface?3.6:1.85
    group.scale.set(a.size[0]/w,a.size[1]/h,a.size[2]/d)
    const base=surface?0:-h/2
    box(0,base,0,w,.22,d,cement,.046)
    box(0,base+h/2,surface?-d/2:-.43,w,h,.17,0x282c30)
    for(const s of [-1,1])box(s*(w/2-.09),base+h/2,0,.18,h,d,cement)
    if(!sump){
      box(0,base+h,0,w+.22,.16,d+.2,iron)
      if(surface){
        box(0,h+.12,0,w+.28,.12,d+.29,white,.056)
        for(let i=0;i<48;i++)box(i*.12-2.8,1.8,-1.67,.043,3.42,.09,steel)
        for(const x of [-1.85,1.85])box(x,h-.15,.83,.94,.062,.23,0xffe6b2)
        vertical(-1.93,1.49,0,.51,2.49,steel,48)
        for(const y of [.36,2.6])vertical(-1.93,y,0,.564,.106,iron)
        rod([-1.93,2.72,0],[-1.93,2.96,0],.5,steel,32,.13)
        rod([-1.93,1.05,0],[-.61,1.05,0],.17,black)
        vertical(-.62,1.72,0,.17,1.6,black)
        rod([-.62,2.49,0],[1.1,2.49,0],.17,black)
        vertical(1.1,2.91,0,.17,.84,black)
        flange(new T.Vector3(-.62,2.08,0),up,.17)
        box(2.04,2.12,-1.46,.81,1.08,.4,steel,.06)
        box(2.04,2.27,-1.24,.53,.32,.04,black)
        for(let i=0;i<3;i++)rod([1.84+i*.19,1.9,-1.26],[1.84+i*.19,1.9,-1.19],.055,[yellow,blue,orange][i])
        for(const y of [1.89,2.19])vertical(-1.93,y,0,.531,.046,iron)
        for(const [x,y] of [[-.62,2.49],[1.1,2.49]])part(new T.SphereGeometry(.174,20,14).translate(x,y,0),black)
        vertical(1.1,3.57,0,.17,.7,black)
        vertical(1.1,3.92,0,.29,.09,steel)
        vertical(1.1,4.06,0,.13,.23,iron)
        rod([1.1,4.2,0],[1.1,4.32,0],.32,steel,24,.08)
      }
      const dir=surface?1:-1,x=surface?-.62:.92,y=base+.94
      box(0,base+.22,0,3.9,.21,1.23,iron,.055)
      box(x+dir*1.12,base+.45,0,2.82,.24,.8,blue,.04)
      function shaft(start:number,end:number,r:number,c:number){
        rod([x+start*dir,y,0],[x+end*dir,y,0],r,c,44)
      }
      shaft(-.33,.28,.615,blue)
      shaft(-.39,-.32,.49,steel)
      shaft(-.45,-.38,.34,blue)
      shaft(.27,.91,.174,steel)
      shaft(.68,2.18,.44,blue)
      for(const i of [.73,2.16,2.32])shaft(i,i+.065,.49,iron)
      shaft(2.19,2.32,.47,blue)
      for(let j=0;j<24;j++){
        const t=j*tau/24
        const b=y+.446*Math.cos(t),z=.446*Math.sin(t)
        rod([x+.84*dir,b,z],[x+2.11*dir,b,z],.031,blue,7)
      }
      box(x+1.6*dir,y+.48,0,.57,.25,.55,blue,.052)
      vertical(x,y+.42,0,.17,.8,blue)
      flange(new T.Vector3(x,y+.75,0),up,.164)
      if(!surface)shaft(-1.01,-.39,.16,orange)
      // Pressure gauge, casting bolts, motor cable and base anchors.
      for(let i=0;i<12;i++){
        const angle=i*tau/12
        const ax=x+.54*Math.cos(angle),ay=y+.54*Math.sin(angle)
        rod([ax,ay,.23],[ax,ay,.38],.036,steel,6)
      }
      vertical(x+.47*dir,y+.55,.31,.035,.65,steel)
      rod([x+.47*dir,y+.81,.3],[x+.47*dir,y+.81,.46],.16,black)
      rod([x+.47*dir,y+.81,.46],[x+.47*dir,y+.81,.47],.132,white)
      rod([x+.47*dir,y+.81,.475],[x+.52*dir,y+.91,.475],.013,iron)
      for(let i=0;i<6;i++)vertical(-1.8+i*.72,base+.33,.52,.051,.092,steel,6)
      part(new T.TubeGeometry(new T.CatmullRomCurve3([
        new T.Vector3(x+dir*1.73,y+.55,.18),new T.Vector3(x+dir*2.3,y+.47,.44),
        new T.Vector3(x+dir*2.68,y-.28,.34),new T.Vector3(x+dir*2.95,base+.23,0)
      ]),34,.039,8),black)
    }else{
      box(0,base+.49,0,w-.36,.78,d-.03,0x704123)
      box(0,base+.89,0,w-.36,.032,d-.02,0xa57644)
      for(let i=0;i<44;i++){
        const x=Math.sin(i*78)*1.75,z=Math.cos(i*36)*.77
        box(x,base+.91,z,.09+.06*Math.sin(i),.008,.031,0xd8ad70)
      }
      for(let i=0;i<4;i++)box(1.69,base+1.1+.24*i,.87,.31,.036,.044,yellow)
    }
  }
  batches.forEach((batch,i)=>{
    if(!batch.length)return
    const mesh=new T.Mesh(mergeGeometries(batch),new T.MeshStandardMaterial({
      vertexColors:true,metalness:i?.61:.11,roughness:i?.33:.66
    }))
    mesh.castShadow=mesh.receiveShadow=true
    group.add(mesh)
    batch.forEach(g=>g.dispose())
  })
  return group
}

export function pipePath(a:Asset){
    const group={position:V(a.position)}
    const points=displayRoute(a).map(p=>V(p).sub(group.position))
    const path=new T.CurvePath<T.Vector3>()
    let prev=points[0]
    for(let i=1;i<points.length;i++){
      const end=points[i],next=points[i+1],d=end.clone().sub(prev).normalize()
      const trim=a.id==='lr-01'&&i===1?.11:.35
      const to=next?end.clone().addScaledVector(d,-trim):end
      path.add(new T.LineCurve3(prev,to))
      if(next){
        prev=end.clone().lerp(next,trim/end.distanceTo(next))
        path.add(new T.QuadraticBezierCurve3(to,end,prev))
      }
    }
    return path
}

// Service seats of the procedural line flanges: segment midpoints after the
// display trim, exactly where 2.3B draws them. Illustrative, not surveyed joints.
function segmentSeats(a:Asset,prev:T.Vector3,to:T.Vector3){
  const d=to.clone().sub(prev).normalize(),len=prev.distanceTo(to)
  if(len<.28||a.id==='lr-01'&&Math.abs(d.x)>.99&&prev.y<2)return []
  const n=Math.ceil(len/3.8)
  return Array.from({length:n},(_,j)=>({position:prev.clone().lerp(to,(j+.5)/n),direction:d.clone()}))
}
export function flangeSeats(a:Asset){
  if(!a.route)return []
  return pipePath(a).curves.flatMap(segment=>segment instanceof T.LineCurve3?segmentSeats(a,segment.v1,segment.v2):[])
}
