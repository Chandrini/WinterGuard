import facility from '../../../physics/network/facility.synthetic.json' with {type:'json'}
import {grid,defaults,type SpatialRun,type Snapshot,type SpatialProvider} from '../digital-twin/spatial/model'
import {assets,type Asset} from './site'

export const pipes=assets.filter(a=>a.system==='Gas extraction'&&a.route)
export const scenarios=['Cold snap','Reverse','Stopped','Sealed','Missing data'] as const
export type Scenario=typeof scenarios[number]
export const scales={
  flow:['Gas flow','m³/h',-240,240,'#a686ff','#183649','#1daabd'],
  wallC:['Wall temperature','°C',-25,10,'#1555eb','#72deff','#fa683d'],
  pressurePa:['Pressure','Pa(g)',-320,-280,'#611cbd','#b370e6','#ffd3e6'],
  velocity:['Velocity magnitude','m/s',0,4,'#17345e','#0ba492','#caff60'],
  ice:['Ice occupancy','%',0,100,'#303f6f','#609dec','#f5fbff'],
  depthM:['Liquid depth','mm',0,150,'#133853','#1481ca','#38ffcb'],
  risk:['Operational risk','%',0,100,'#455562','#ffb928','#ff4235']
} as const
export type Mode=keyof typeof scales
export interface Limits {warning:number;elevated:number;critical:number}
export interface PipeSeries {
  run:SpatialRun
  severity:Float32Array[]
  icePercent:Float32Array[]
  // Cumulative absolute displacement of illustrative tracers at each snapshot.
  travel:Float64Array
}
export interface Observation {
  state?:string;levelM?:number;fault?:string;forecast?:string;timeToCriticalS?:number
  proposal?:string;recovery?:string;comparison?:string
}
export interface Network {
  geometry:Asset[]; series:Record<string,PipeSeries>; limits:Limits; scenario:Scenario
  observations:Record<string,Observation[]>
  intervention:string[]
}
export interface NetworkProvider {load(signal:AbortSignal):Promise<SpatialRun>; scenario(base:SpatialRun,name:Scenario):Network}

export const limits:Limits={warning:30,elevated:60,critical:85}
export function grade(value:number,l:Limits){
  return !Number.isFinite(value)?'Unavailable':value>=l.critical?'Critical':value>=l.elevated?'Elevated':value>=l.warning?'Warning':'Normal'
}
export function value(s:PipeSeries,t:number,i:number,mode:Mode){
  const f=s.run.frames[t]
  switch(mode){
    case 'risk':return s.severity[t][i]
    case 'ice':return s.icePercent[t][i]
    case 'flow':return f.flowM3h
    case 'depthM':return f.values.depthM[i]*1000
    case 'velocity':return Math.abs(f.values.velocity[i])
    default:return f.values[mode][i]
  }
}
export function peak(s:PipeSeries,t:number){
  return s.severity[t].reduce((best,v,i,arr)=>v>arr[best]||(!Number.isFinite(arr[best])&&Number.isFinite(v))?i:best,0)
}
export function moving(f:Snapshot){
  return Number.isFinite(f.flowM3h)&&f.flowM3h!==0&&f.values.areaM2.every(a=>a>0)
}
const pulse=(minute:number)=>Math.max(0,Math.min(1,(minute-15)/155,(240-minute)/60))
// Authored values only. Spatial risk is independent of ice, pressure and solver decisions.
export function synthetic(base:SpatialRun,name:Scenario):Network{
  const series:Record<string,PipeSeries>={}
  const unknown=name==='Missing data'
  for(const p of facility.pipes){
    const primary=p.id==='branch-a',branch=p.id==='branch-b'
    const config={...defaults,assetId:p.id,profile:p.profile_m,diameterM:p.id_m,outerM:p.od_m,
      feedKgS:0,heaterW:0,cells:base.config.cells}
    const {edge,dx,horizontal}=grid(config)
    edge.from=p.start;edge.to=p.end
    const severity:Float32Array[]=[],icePercent:Float32Array[]=[]
    const travel=new Float64Array(base.frames.length)
    const frames=base.frames.map((frame,t)=>{
      const minute=frame.elapsedS/60,load=pulse(minute)
      const sealed=name==='Sealed'&&primary
      const signed=primary?frame.flowM3h:branch?82:82+(name==='Sealed'?0:frame.flowM3h)
      const q=unknown?NaN:sealed||name==='Stopped'?0:name==='Reverse'?-signed:signed
      const v=primary?(name==='Cold snap'?frame.values:{...frame.values}):structuredClone(base.frames[0].values)
      if(!primary){
        for(let i=0;i<config.cells;i++){
          const u=i/(config.cells-1)
          v.pressurePa[i]=branch?-296-6*u:-302-7*u
          v.wallC[i]=5-load*(branch?12:16)-u*2
          v.gasC[i]=4-load*6-u
          v.velocity[i]=branch?.73:1.75-.07*load
        }
      }
      if(name!=='Cold snap'){
        v.velocity=v.velocity.map(speed=>unknown?NaN:q===0?0:Math.sign(q)*Math.abs(speed))
        if(name==='Reverse'||!q)v.pressurePa=v.pressurePa.map(()=>NaN)
        if(unknown)for(const key of ['gasC','wallC','depthM','iceKg','waterKg','fraction','areaM2','heatW','iceHeight'] as const)
          v[key]=v[key].map(()=>NaN)
        if(sealed){
          for(const key of ['areaM2','fraction','iceHeight','depthM','iceKg','waterKg'] as const)v[key]=v[key].slice()
          for(let i=59;i<=61;i++){
            v.areaM2[i]=0;v.fraction[i]=1;v.iceHeight[i]=config.diameterM
            v.depthM[i]=0;v.iceKg[i]=NaN;v.waterKg[i]=0
          }
        }
      }
      severity.push(Float32Array.from(edge.distance,(_,i)=>{
        const u=(i+.5)/config.cells
        if(unknown)return NaN
        if(!primary)return 0
        const bell=(x:number,width:number)=>Math.exp(-.5*((u-x)/width)**2)
        return Math.max((sealed?100:98*load)*bell(.5,.062),55*load*bell(.24,.046))
      }))
      icePercent.push(Float32Array.from(v.iceKg,(kg,i)=>unknown?NaN:sealed&&v.areaM2[i]===0?100:
        100*kg/(config.iceDensity*dx*Math.PI*(p.id_m/2)**2)))
      if(t)travel[t]=travel[t-1]+(Number.isFinite(q)?Math.abs(q):0)*.018*(frame.elapsedS-base.frames[t-1].elapsedS)/240
      return {...frame,values:v,flowM3h:q,massFlowKgS:primary&&name==='Cold snap'?frame.massFlowKgS:NaN,
        heaterWh:unknown?NaN:primary?frame.heaterWh:0,drainedKg:primary?frame.drainedKg:NaN,
        massErrorKg:primary&&name==='Cold snap'?frame.massErrorKg:NaN,energyErrorJ:primary&&name==='Cold snap'?frame.energyErrorJ:NaN}
    })
    series[p.id]={run:primary?{...base,frames,source:name==='Cold snap'?base.source:'Synthetic override'}:
      {...base,config,edge,dx,horizontal,frames,source:'Authored synthetic'},severity,icePercent,travel}
  }
  return {geometry:assets,series,limits,scenario:name,observations:{},
    intervention:base.frames.map(f=>unknown?'Unavailable':f.heaterWh>0?'Branch A · heating and drainage':'No intervention')}
}
export function provider(local:SpatialProvider):NetworkProvider{
  return {load:signal=>local.run(defaults,signal),scenario:synthetic}
}

// Each tracer crosses the shared node at a deterministic time. Its position
// on either side is integrated from that crossing, never restarted per edge.
export function displacement(s:PipeSeries,seconds:number){
  const last=s.travel.length-1,x=seconds*240/s.run.config.snapshotS
  const i=Math.max(0,Math.min(last-1,Math.floor(x)))
  return s.travel[i]+(s.travel[i+1]-s.travel[i])*(x-i)
}
export function transfer(branch:PipeSeries,header:PipeSeries,t:number,now:number,crossing:number){
  const b=branch.run.frames[t],h=header.run.frames[t]
  if(!moving(b)||!moving(h)||branch.run.edge.to!==header.run.edge.from||
    Math.sign(b.flowM3h)!==Math.sign(h.flowM3h))return null
  const sign=Math.sign(b.flowM3h)
  const downstream=(now-crossing)*sign>=0
  const path=downstream?header:branch
  return {id:path.run.edge.id,fromJoin:(displacement(path,now)-displacement(path,crossing))*sign,sign}
}
