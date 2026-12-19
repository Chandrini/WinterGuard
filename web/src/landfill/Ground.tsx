import {useMemo,useLayoutEffect} from 'react'
import {useThree} from '@react-three/fiber'
import {useMaps} from './Vector'
import * as T from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'

const {sin,cos,exp}=Math
function relief(x:number,z:number){
  const r=Math.hypot(x*.74,(z+14)*1.25)+.27*sin(x*.9+z*.4)+.17*sin(x*1.7-z*.46)
  const bench=(radius:number)=>T.MathUtils.smoothstep(radius-r,-1.17,1.17)
  const f=Math.min(1,Math.abs(z)/2)
  return 1.22*bench(12)+1.1*bench(9)+1.14*bench(6)+.52*bench(3)
    +f*(sin(1.2*x+.7*z)*.06+cos(3*x+4*z)*.033+sin(x*8-z)*.023)
}
function terrain(surface:boolean){
  const depth=surface?32:28
  const g=new T.PlaneGeometry(38,depth,228,168).rotateX(-Math.PI/2).translate(0,0,-28+depth/2)
  const p=g.attributes.position
  const rgb=[]
  for(let i=0;i<p.count;i++){
    const x=p.getX(i),z=p.getZ(i)
    p.setY(i,relief(x,z))
    const dist=Math.abs(Math.hypot(x*.74,(z+14)*1.25)-13.25)
    const rut=Math.abs(dist-.49)
    const trail=Math.abs(z+6+.32*x-1.2*sin(x*.4))
    const ledge=Math.max(0,(relief(x,z-.2)-relief(x,z+.2))/.4)
    const patches=.45*sin(4*x+z*2)+.27*cos(16*x+z)+.24*sin(5*z+2*x)
    const soil=T.MathUtils.smoothstep(ledge+patches*.55,.64,1.26)
    const track=Math.min(rut,Math.abs(trail-.44))
    const shade=.86-.24*exp(-track*track*21)-.21*exp(-(Math.min(dist,trail)**4)*1.42)-.18*Math.min(1,ledge)
      -.18*exp(-((z+23)**2)*.45)
    rgb.push(shade*(.87-.32*soil),shade*(.93-.54*soil),shade*(1-.67*soil))
  }
  g.setAttribute('color',new T.Float32BufferAttribute(rgb,3))
  g.computeVertexNormals()
  return g
}
function banks(front:number){
  const panels=[]
  for(const [x,z,w,angle] of [[0,front,38,0],[0,-28,38,Math.PI],
    [-19,(front-28)/2,28+front,-Math.PI/2],[19,(front-28)/2,28+front,Math.PI/2]]){
    const g=new T.PlaneGeometry(w,11.65,228,78)
    const p=g.attributes.position
    for(let i=0;i<p.count;i++){
      const u=p.getX(i),y=p.getY(i)-5.825
      const k=Math.min(1,5.825-Math.abs(p.getY(i)),w/2-Math.abs(u))
      p.setZ(i,k*(.079*sin(7*u+y*2)*cos(8*y)+.05*sin(u*24-y*8)+.03*sin(y*41-u)))
    }
    g.computeVertexNormals()
    panels.push(g.rotateY(angle).translate(x,-5.825,z))
  }
  return mergeGeometries(panels)
}
// Snow-depth stakes and edge rails along the maintenance loop.
function roadside(){
  const parts=[]
  for(const side of [-1,1]){
    for(let i=0;i<27;i++){
      const x=side*18.72,z=-i
      if(i%2===0)parts.push(new T.CylinderGeometry(.037,.055,.91,8).translate(x,.4,z))
    }
    for(const h of [.37,.77])parts.push(new T.BoxGeometry(.044,.055,26).translate(side*18.72,h,-13))
  }
  return mergeGeometries(parts)
}
function stakes(){
  const parts=[]
  for(let i=0;i<42;i++){
    const x=Math.cos(i*.1496)*16.18,z=Math.sin(i*.1496)*9.58-14
    parts.push(new T.CylinderGeometry(.026,.042,.63,7).translate(x,.27+relief(x,z),z))
  }
  return mergeGeometries(parts)
}
// Aggregate bedding follows the synthetic drain grade. The membrane folds
// up at the edge of the waste cell, separate from the collection line.
function bedding(){
  const parts=[]
  let seed=21
  const rand=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296)
  for(let i=0;i<620;i++){
    const x=-6.6+rand()*22.95
    const y=-9.36+.066*(x+6.6)-rand()*.81
    const stone=new T.IcosahedronGeometry(.06+rand()*.082,0)
    stone.scale(1,.65,.81).rotateZ(rand()*3).translate(x,y,.18+rand()*.12)
    const color=new T.Color().setScalar(.12+rand()*.43)
    const data=new Float32Array(stone.attributes.position.count*3)
    for(let k=0;k<data.length;k+=3)color.toArray(data,k)
    stone.setAttribute('color',new T.BufferAttribute(data,3))
    parts.push(stone)
  }
  return mergeGeometries(parts)
}
function grove(atlas:boolean){
  let seed=42
  const rand=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296)
  const planes=[]
  for(let i=0;i<49;i++){
    const x=(rand()-.5)*35,z=-23-rand()*4,h=2+rand()*5.7
    for(const angle of [0,1.571]){
      const plane=new T.PlaneGeometry(h*.64,h)
      const uv=plane.attributes.uv
      if(atlas)for(let j=0;j<uv.count;j++)uv.setX(j,(i%4+uv.getX(j))/4)
      planes.push(plane.rotateY(angle+rand()*.4).translate(x,h/2-.4,z))
    }
  }
  return mergeGeometries(planes)
}
export function Ground({surface,dim}:{surface:boolean;dim:boolean}){
  const maps=useMaps()
  const atlas=maps?.[2].name==='spruce-atlas.png'
  const gl=useThree(s=>s.gl)
  useLayoutEffect(()=>{
    gl.shadowMap.autoUpdate=false
    gl.shadowMap.needsUpdate=true
  },[gl,surface,maps])
  const top=useMemo(()=>terrain(surface),[surface])
  const sides=useMemo(()=>banks(surface?4:0),[surface])
  const firs=useMemo(()=>grove(atlas),[atlas])
  const bed=useMemo(bedding,[])
  const rail=useMemo(roadside,[])
  const markers=useMemo(stakes,[])
  if(!maps)return null
  const [snow,soil,tree]=maps
  return <group>
    <mesh geometry={rail} castShadow><meshLambertMaterial color="#495b67"/></mesh>
    <mesh geometry={markers} castShadow><meshLambertMaterial color="#d97813"/></mesh>
    <mesh geometry={top} receiveShadow>
      <meshLambertMaterial map={snow} vertexColors/>
    </mesh>
    <mesh geometry={sides} receiveShadow>
      <meshBasicMaterial map={soil} color={dim?'#485663':'#b8aa9d'}/>
    </mesh>
    <mesh geometry={firs}>
      <meshBasicMaterial map={tree} alphaTest={.46} side={T.DoubleSide}/>
    </mesh>
    <mesh position={[0,-11.82,surface?-12:-14]}>
      <boxGeometry args={[38.06,.36,surface?32:28]}/><meshStandardMaterial color="#484849"/>
    </mesh>
    {!surface&&<>
      <mesh geometry={bed} receiveShadow><meshLambertMaterial vertexColors color={dim?'#526473':'#b8aeab'}/></mesh>
      <mesh position={[17.2,-4.78,.14]} rotation={[0,0,-.237]}>
        <boxGeometry args={[.18,8.29,.19]}/><meshStandardMaterial color="#172535"/>
      </mesh>
      <mesh position={[4.76,-9.52,.14]} rotation={[0,0,.066]}>
        <boxGeometry args={[23.05,.21,.26]}/><meshStandardMaterial color="#152433"/>
      </mesh>
      <mesh position={[0,-11.51,.09]}>
        <boxGeometry args={[37.43,.17,.17]}/><meshStandardMaterial color="#162130"/>
      </mesh>
      <mesh position={[0,-.073,.062]} receiveShadow>
        <boxGeometry args={[38,.155,.13]}/><meshStandardMaterial map={snow}/>
      </mesh>
    </>}
  </group>
}
