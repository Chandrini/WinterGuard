import type {SpatialRun, Snapshot, Sample} from './model'

export function gaussian(data:Float64Array,area:Float64Array,index:number,width:number){
  if(!Number.isFinite(data[index]) || !(area[index]>0)) return NaN
  let total=data[index], weight=1
  for(const sign of [-1,1]){
    for(let offset=1;offset<=3*width;offset++){
      const j=index+offset*sign
      if(!(area[j]>0) || !Number.isFinite(data[j])) break
      const w=Math.exp(-.5*(offset/width)**2)
      total+=w*data[j]
      weight+=w
    }
  }
  return total/weight
}
export const quantities={
  gasC:['Gas temperature','°C'],wallC:['Wall temperature','°C'],pressurePa:['Pressure','Pa(g)'],
  velocity:['Velocity','m/s'],iceKg:['Ice','kg/cell'],depthM:['Liquid depth','m'],areaM2:['Open area','m²'],
  fraction:['Occupied bore','%']
} as const
export type Field=keyof typeof quantities
export function scaleValue(key:keyof Sample,value:number){
  return key==='fraction'?value*100:value
}
export function sample(run:SpatialRun,frame:Snapshot,s:number){
  const pos=Math.max(0,Math.min(run.config.cells-1,s/run.dx-.5))
  const i=Math.floor(pos), j=Math.ceil(pos)
  const mix=(a:Float64Array)=>a[i]+(pos-i)*(a[j]-a[i])
  const r=mix(frame.values.radius)
  const floor=mix(frame.values.iceHeight)-r
  return {r,floor,level:floor+mix(frame.values.depthM),speed:mix(frame.values.velocity)}
}
// Map normalized disk coordinates into a circular segment with a bounded vertical coordinate.
export function particlePoint(r:number,level:number,u:number,v:number){
  const top=Math.max(0,r-level)
  const y=level+u*top
  const z=(2*v-1)*Math.sqrt(Math.max(0,r*r-y*y))
  return [y,z]
}
