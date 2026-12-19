import { branchA } from '../scenario'

export const defaults = {
  version: 1, assetId: 'branch-a', profile: branchA.profileM.map(p => [...p]),
  diameterM: branchA.innerDiameterM, outerM: branchA.outerDiameterM,
  cells: 121, stepS: 10, durationS: 14400, snapshotS: 60,
  initialC: 6, ambientC: -24, inletC: 5, heaterStartS: 10800, heaterW: 650, cutoffC: 6,
  feedStartS: 60, feedEndS: 3060, feedKgS: .0014, drainKgS: .002,
  initialWaterKg: 0, initialIceKg: 0, poolSigmaM: .095,
  insideH: 6, outsideH: 45, wallK: .54, wallDensity: 958, wallCp: 1760,
  insulationM: 0, insulationK: .04, gasDensity: 1.2, gasCp: 1300,
  viscosity: .000016, roughnessM: .00001, lossK: 2,
  inletPa: -300, outletPa: -302, atmospherePa: 101325,
  waterDensity: 1000, iceDensity: 917, waterCp: 4180, iceCp: 2100, latentJkg: 334000,
  warningFraction: .25, criticalFraction: .6, seed: 31, particles: 4200,
  lifetimeS: 1.6, bandwidthM: .08, wallDeposit: false,
}
export type Config = typeof defaults
export const longPipe = {...defaults, assetId:'synthetic-100ft', cells: 201, poolSigmaM:.19,
  profile:[1,0,1,0,1].map((y,i)=>[i*Math.sqrt(7.62**2-1),y])}
export function validate(c:Config) {
  if (!c || c.version !== 1 || !['branch-a','synthetic-100ft'].includes(c.assetId) ||
    Object.keys(c).some(k=>!Object.hasOwn(defaults,k)) || !Array.isArray(c.profile) ||
    c.profile.length < 2 || c.profile.length > 128 || c.profile.some((p,i)=>
      !Array.isArray(p) || p.length!==2 || !p.every(Number.isFinite) || Math.abs(p[1])>1000 ||
      (i ? p[0]<=c.profile[i-1][0] : p[0]!==0)) ||
    c.profile.at(-1)![0]<1 || c.profile.at(-1)![0]>500) throw Error('Check version, asset and increasing [horizontal m, elevation m] profile from zero.')
  for(const key of Object.keys(defaults) as (keyof Config)[]) {
    const value=c[key]
    if(typeof value!==typeof defaults[key] || typeof value==='number' &&
      (!Number.isFinite(value) || Math.abs(value)>1e7 ||
       (value<0 && !['ambientC','inletC','initialC','inletPa','outletPa'].includes(key))))
      throw Error('Invalid '+key)
  }
  if (![c.cells,c.snapshotS,c.stepS,c.durationS,c.seed,c.particles].every(Number.isInteger) ||
      c.cells<10 || c.cells>500 || c.stepS<1 || c.stepS>60 || c.snapshotS%c.stepS!==0 ||
      c.durationS%c.snapshotS!==0 || c.durationS<c.snapshotS || c.durationS/c.snapshotS>600 ||
      c.cells*c.durationS/c.stepS>1500000 || c.feedStartS>c.feedEndS ||
      c.particles>20000 || c.warningFraction>=c.criticalFraction || c.criticalFraction>1)
    throw Error('Check timing, grid, thresholds and particle limits. Steps must divide snapshots and snapshots must divide duration.')
  if (c.diameterM<.05 || c.outerM<=c.diameterM || c.outerM>.6 ||
    Math.min(c.insideH,c.outsideH,c.gasDensity,c.gasCp,c.viscosity,c.wallDensity,c.wallCp,c.wallK,
      c.insulationK,c.iceDensity,c.waterDensity,c.iceCp,c.waterCp,c.latentJkg,c.poolSigmaM,c.bandwidthM,c.lifetimeS)<=0 ||
    Math.max(Math.abs(c.initialC),Math.abs(c.ambientC),Math.abs(c.inletC))>100 ||
    Math.max(Math.abs(c.inletPa),Math.abs(c.outletPa))>=.05*c.atmospherePa ||
    c.initialIceKg>0 && c.initialC>0 || c.initialWaterKg>0 && c.initialC<0)
    throw Error('Check bore, material properties, initial phase and gauge pressures (<5% atmosphere).')
}
export interface Edge {
  id:string; from:string; to:string; xyz:Float64Array; distance:Float64Array
}
export type Sample = {
  wallC:number; gasC:number; pressurePa:number; velocity:number; waterKg:number; iceKg:number
  depthM:number; areaM2:number; fraction:number; heatW:number; iceHeight:number; radius:number
}
export interface Snapshot {
  elapsedS:number; flowM3h:number; massFlowKgS:number; values:Record<keyof Sample,Float64Array>
  massErrorKg:number; energyErrorJ:number; drainedKg:number; heaterWh:number
}
export interface SpatialRun {
  version:1; config:Config; edge:Edge; horizontal:Float64Array; dx:number; frames:Snapshot[]
  source:string; classification:'SIMULATED'; synthetic:true
}
export interface SpatialProvider {
  run(config:Config,signal:AbortSignal):Promise<SpatialRun>
}
// Split tracers by outgoing flow magnitude.
export function nextEdge(node:string, edges:Edge[], flows:Record<string,number|null>, draw:number) {
  const exits=edges.filter(e=> e.from===node && Number(flows[e.id])>0 || e.to===node && Number(flows[e.id])<0)
  let target=draw*exits.reduce((sum,e)=>sum+Math.abs(flows[e.id]!),0)
  return exits.find(e=>(target-=Math.abs(flows[e.id]!))<0)
}
export function grid(c:Config) {
  const profile=c.profile
  const distances=[0]
  for(let i=1;i<profile.length;i++) distances.push(distances[i-1]+Math.hypot(
    profile[i][0]-profile[i-1][0],profile[i][1]-profile[i-1][1]))
  const dx=distances.at(-1)!/c.cells
  const distance=Float64Array.from({length:c.cells},(_,i)=>(i+.5)*dx)
  const horizontal=new Float64Array(c.cells)
  const xyz=new Float64Array(c.cells*3)
  distance.forEach((s,i)=>{
    const j=distances.findIndex(d=>d>s)
    const t=(s-distances[j-1])/(distances[j]-distances[j-1])
    for(let k=0;k<2;k++) xyz[3*i+k]=profile[j-1][k]*(1-t)+profile[j][k]*t
    horizontal[i]=xyz[3*i]
  })
  const lows=distances.filter((_,i)=>i>0 && i<profile.length-1 &&
    profile[i][1]<profile[i-1][1] && profile[i][1]<profile[i+1][1])
  if(!lows.length && (c.feedKgS || c.initialWaterKg || c.initialIceKg)) throw Error('Wet runs require a defined interior sag.')
  const weights=distance.map(s=>lows.reduce((sum,d)=>sum+Math.exp(-.5*((s-d)/c.poolSigmaM)**2),0))
  const total=weights.reduce((a,b)=>a+b,0)
  if(lows.length && !total) throw Error('Refine the grid to resolve the sag.')
  return {dx,horizontal,weights:weights.map(w=>w/(total||1)),edge:{
    id:c.assetId,from:c.assetId==='branch-a'?'well-a':'start',to:c.assetId==='branch-a'?'join':'end',distance,xyz}}
}

// Renderer boundary for a future network snapshot. Nodes supply exact endpoints,
// while edge samples follow a curved centreline in increasing arc length.
export type NetworkFrame = {
  nodes:Record<string,readonly [number,number,number]>
  pipes:Record<string,{edge:Edge; lengthM:number; frame:Snapshot}>
}
export type Tracer = {id:string; s:number; u:number; v:number}

export function centreline(network:NetworkFrame,{id,s}:Tracer){
  const {edge,lengthM}=network.pipes[id]
  const {distance,xyz}=edge
  let i=0
  while(i<distance.length && distance[i]<s)i++
  const start=distance[i-1]??0, end=distance[i]??lengthM
  const t=Math.min(1,Math.max(0,(s-start)/(end-start)))
  return [0,1,2].map(k=>{
    const a=i?xyz[3*(i-1)+k]:network.nodes[edge.from][k]
    const b=i<distance.length?xyz[3*i+k]:network.nodes[edge.to][k]
    return a+(b-a)*t
  })
}

// Integrate piecewise constant cell velocities. Keep transverse coordinates
// through junctions and retire tracers at sinks or absent downstream results.
export function advance(network:NetworkFrame,tracer:Tracer,seconds:number,random:()=>number):Tracer|null{
  let {id,s}=tracer
  const pipes=Object.values(network.pipes)
  const flows=Object.fromEntries(pipes.map(p=>[p.edge.id,p.frame.flowM3h]))
  for(let n=0;n<10000;n++){
    const {edge,lengthM,frame}=network.pipes[id]
    if(!Number.isFinite(frame.flowM3h))return null
    if(!frame.flowM3h || seconds<=0)return {...tracer,id,s}
    const forward=frame.flowM3h>0
    const cells=edge.distance.length, dx=lengthM/cells
    const i=forward?Math.floor(s/dx+1e-10):Math.ceil(s/dx-1e-10)-1
    if(i<0 || i>=cells){
      const next=nextEdge(forward?edge.to:edge.from,pipes.map(p=>p.edge),flows,random())
      if(!next)return null
      id=next.id
      s=flows[id]>0?0:network.pipes[id].lengthM
      continue
    }
    const velocity=frame.values.velocity[i]
    if(!Number.isFinite(velocity)||velocity*frame.flowM3h<=0)return null
    const boundary=(forward?i+1:i)*dx
    const dt=(boundary-s)/velocity
    if(dt>=seconds)return {...tracer,id,s:s+velocity*seconds}
    seconds-=dt
    s=boundary
  }
  throw Error('Reduce the network playback time step.')
}
