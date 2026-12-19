import {useEffect,useLayoutEffect,useMemo,useState} from 'react'
import {useThree} from '@react-three/fiber'
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {build} from './equipment'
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
    if(dispose)node.geometry.dispose()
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
const files:Record<string,string>={'well-a':'well-a','well-b':'well-a',blower:'blower','trap-a':'trap-a',
  'lp-01':'lp-01','ls-01':'ls-01','lt-01':'lt-01'}
export function Equipment({asset,active,choose,concept=false}:{asset:Asset;active:boolean;choose:()=>void;concept?:boolean}){
  const file=asset.kind==='well'?'well-a':files[asset.id]
  const [source,set]=useState<T.Group>()
  const {gl,invalidate}=useThree()
  useEffect(()=>{
    if(!file)return
    let live=true
    model(file+'.glb').then(group=>{if(live)set(group)},()=>console.warn('Using procedural fallback',file))
    return ()=>{live=false}
  },[file])
  const object=useMemo(()=>{
    const group=source?instance(source,asset):build(asset,!concept&&asset.system==='Gas extraction'&&!!asset.route)
    group.userData.origin=source?'vector':'procedural'
    return group
  },[source,asset,concept])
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
