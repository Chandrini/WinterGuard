import {useEffect,useLayoutEffect,useMemo,useState} from 'react'
import {useThree} from '@react-three/fiber'
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {build,flangeSeats} from './equipment'
import type {Asset} from './site'

const root=import.meta.env.BASE_URL+'assets/vector-2.3a/'
const models=new Map<string,Promise<T.Group>>()
const textures=new Map<string,Promise<T.Texture>>()
const loader=new GLTFLoader()
const images=new T.TextureLoader()

// The cache owns the immutable source buffers. Never dispose these on a view switch.
function model(file:string){
  if(!models.has(file))models.set(file,loader.loadAsync(root+file).then(g=>g.scene))
  return models.get(file)!
}
function texture(file:string,fallback:string){
  if(!textures.has(file))textures.set(file,images.loadAsync(root+file)
    .catch(()=>images.loadAsync(import.meta.env.BASE_URL+'site/'+fallback))
    .then(map=>{
      map.colorSpace=T.SRGBColorSpace
      map.anisotropy=2
      map.name=map.image.src.split('/').pop()
      return map
    }))
  return textures.get(file)!
}
export function useMaps(){
  const [maps,set]=useState<T.Texture[]>()
  useEffect(()=>{
    let live=true
    Promise.all([texture('windpack.jpg','snow.jpg'),texture('strata-cell.jpg','strata.jpg'),
      texture('spruce-atlas.png','fir.png')]).then(m=>{if(live)set(m)})
    return ()=>{live=false}
  },[])
  return maps
}
function each(root:T.Group,fn:(mat:T.MeshStandardMaterial)=>void,dispose=false){
  root.traverse(node=>{
    if(!(node instanceof T.Mesh))return
    // Cached 2.3C.1 hardware geometry is shared by every instance. Never dispose it here.
    if(dispose&&!node.userData.shared)node.geometry.dispose()
    for(const mat of [node.material].flat())fn(mat)
  })
}
function instance(source:T.Group,a:Asset){
  const group=source.clone()
  group.name=a.id
  group.position.set(...a.position)
  group.traverse(node=>{
    if(!(node instanceof T.Mesh))return
    node.castShadow=node.receiveShadow=true
    node.material=Array.isArray(node.material)?node.material.map(m=>m.clone()):node.material.clone()
  })
  return group
}
// Vector 2.3C.1 external hardware: one loader/cache per URL, immutable sources.
const hardwareRoot=import.meta.env.BASE_URL+'assets/vector-2.3c.1/'
const hardwareModels=new Map<string,Promise<T.Group>>()
export function hardware(file:string){
  if(!hardwareModels.has(file))hardwareModels.set(file,loader.loadAsync(hardwareRoot+file).then(g=>g.scene))
  return hardwareModels.get(file)!
}
export function useHardware(file?:string){
  const [source,set]=useState<{file:string;group:T.Group}>()
  useEffect(()=>{
    if(!file)return
    let live=true
    hardware(file).then(group=>{if(live)set({file,group})},()=>console.warn('Using procedural fallback',file))
    return ()=>{live=false}
  },[file])
  return file&&source?.file===file?source.group:undefined
}
const axis=new T.Vector3(1,0,0)
/** GLB +X is axial. Rotate once onto the display tangent; uniform scale to the displayed OD. */
function sleeves(source:T.Group,a:Asset){
  const group=new T.Group()
  group.name=a.id+':service-flange'
  group.userData.origin='hardware-2.3c.1'
  const scale=a.size[0]*.72*2/.22
  for(const seat of flangeSeats(a)){
    const sleeve=source.clone()
    sleeve.position.copy(seat.position)
    sleeve.quaternion.setFromUnitVectors(axis,seat.direction)
    sleeve.scale.setScalar(scale)
    sleeve.traverse(node=>{
      if(!(node instanceof T.Mesh))return
      node.userData.shared=true
      node.castShadow=node.receiveShadow=true
      node.material=Array.isArray(node.material)?node.material.map(m=>m.clone()):node.material.clone()
    })
    group.add(sleeve)
  }
  return group
}
const files:Record<string,string>={'well-a':'well-a','well-b':'well-a',blower:'blower','trap-a':'trap-a',
  'lp-01':'lp-01','ls-01':'ls-01','lt-01':'lt-01'}
export function Equipment({asset,active,choose,concept=false,close=false}:{asset:Asset;active:boolean;choose:()=>void;concept?:boolean;close?:boolean}){
  const file=asset.kind==='well'?'well-a':files[asset.id]
  const line=!concept&&asset.system==='Gas extraction'&&!!asset.route
  // Close inspection only: swap the procedural line flanges for the 2.3C.1 sleeve at the same seats.
  const sleeve=useHardware(close&&line?'service-flange.glb':undefined)
  const [source,set]=useState<T.Group>()
  const {gl,invalidate}=useThree()
  useEffect(()=>{
    if(!file)return
    let live=true
    model(file+'.glb').then(group=>{if(live)set(group)},()=>console.warn('Using procedural fallback',file))
    return ()=>{live=false}
  },[file])
  const object=useMemo(()=>{
    const group=source?instance(source,asset):build(asset,line,!!sleeve)
    group.userData.origin=source?'vector':'procedural'
    if(sleeve&&!source)group.add(sleeves(sleeve,asset))
    return group
  },[source,asset,line,sleeve])
  useLayoutEffect(()=>{
    each(object,m=>m.emissive.set(active?(asset.system==='Leachate'?0x502d0d:0x0a354e):0))
    invalidate()
  },[active,object,asset.system,invalidate])
  useLayoutEffect(()=>{gl.shadowMap.needsUpdate=true},[object,gl])
  useEffect(()=>()=>each(object,m=>m.dispose(),!source),[object,source])
  return <primitive object={object} dispose={null} onClick={(e:{stopPropagation:()=>void;delta:number})=>{
    e.stopPropagation()
    if(e.delta<5)choose()
  }}/>
}

/** Display-only neck collar at trap-a (manifest: +X onto site +Y, centre 0.265 m below the trap origin). */
export function NeckCollar({trap}:{trap:Asset}){
  const source=useHardware('neck-collar-display.glb')
  const object=useMemo(()=>{
    if(!source)return null
    const group=source.clone()
    group.name='trap-a:neck-collar'
    group.userData.origin='hardware-2.3c.1'
    group.position.set(trap.position[0],trap.position[1]-.265,trap.position[2])
    group.quaternion.setFromUnitVectors(axis,new T.Vector3(0,1,0))
    group.traverse(node=>{if(node instanceof T.Mesh){node.userData.shared=true;node.raycast=()=>{}}})
    return group
  },[source,trap])
  const invalidate=useThree(s=>s.invalidate)
  useLayoutEffect(()=>{invalidate()},[object,invalidate])
  return object?<primitive object={object} dispose={null}/>:null
}
