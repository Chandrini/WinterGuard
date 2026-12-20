// TypeScript port of the reviewed Vector 2.3C.1 helpers `section` and
// `inventoryStatus` (docs/assets/vector-2.3c.1/runtime.mjs). Presentation only:
// these never feed the solver and never repair a solver value.
import type {SpatialRun,Snapshot} from '../spatial/model'

export interface Section {
  /** Annular wall ice between bore radius R and remaining radius r (m²). */
  wall:number
  /** Bottom ice segment below height h (m²). */
  bottom:number
  /** Liquid segment between h and h+d (m²). */
  liquid:number
  /** Open gas area above h+d (m²). */
  gas:number
  /** Signed ice-surface and liquid-surface ordinates from the bore centre (m). */
  floor:number
  level:number
}
/** Circular-segment partition of one bore. Returns null for unsupported inputs. */
export function section(R:number,r:number,h:number,d:number):Section|null{
  if(![R,r,h,d].every(Number.isFinite)||R<=0||r<0||r>R||h<0||d<0||h+d>2*r+1e-12)return null
  const circle=Math.PI*r*r
  const below=(a:number)=>{
    if(a<=0)return 0
    if(a>=2*r)return circle
    const y=r-a
    return r*r*Math.acos(y/r)-y*Math.sqrt(Math.max(0,r*r-y*y))
  }
  const ice=below(h),wet=below(h+d)
  return {wall:Math.PI*R*R-circle,bottom:ice,liquid:wet-ice,gas:circle-wet,floor:h-r,level:h+d-r}
}
export type Inventory='consistent'|'closed'|'conflict'|'unknown'
/** Compares local inventory (kg) with the open area the solver reports. Surfaces conflicts, never repairs. */
export function inventoryStatus(R:number,dx:number,iceKg:number,waterKg:number,rhoIce:number,rhoWater:number,openM2:number,tolM2:number):Inventory{
  if(![R,dx,iceKg,waterKg,rhoIce,rhoWater,openM2,tolM2].every(Number.isFinite))return 'unknown'
  if(Math.min(R,dx,rhoIce,rhoWater)<=0||Math.min(iceKg,waterKg,openM2,tolM2)<0)return 'conflict'
  const bore=Math.PI*R*R
  const occupied=(iceKg/rhoIce+waterKg/rhoWater)/dx
  if(occupied>bore+tolM2||openM2>bore+tolM2||Math.abs(occupied+openM2-bore)>tolM2)return 'conflict'
  return openM2===0?'closed':'consistent'
}

export interface CellPhase {
  status:Inventory
  /** Geometry to draw, or null when it would be physically impossible or unknown. */
  shape:Section|null
  boreM2:number
  /** Raw inventory volume per unit length divided by bore area, unclamped (1 = full bore). */
  inventoryRatio:number
  iceAreaM2:number
  liquidAreaM2:number
  openAreaM2:number
}
/**
 * Reads one cell of an existing simulation frame. Areas come from the solver's
 * own mass fields (m / (ρ·Δs)), exactly as `hydraulics()` derives them, so the
 * drawing and the solver agree. When inventory exceeds the bore the original
 * ratio is preserved for diagnostics and no geometry is returned.
 */
export function cellPhase(run:SpatialRun,frame:Snapshot,i:number):CellPhase{
  const c=run.config,v=frame.values,R=c.diameterM/2,bore=Math.PI*R*R
  const iceAreaM2=v.iceKg[i]/(c.iceDensity*run.dx),liquidAreaM2=v.waterKg[i]/(c.waterDensity*run.dx)
  const inventoryRatio=(iceAreaM2+liquidAreaM2)/bore
  const status=inventoryStatus(R,run.dx,v.iceKg[i],v.waterKg[i],c.iceDensity,c.waterDensity,v.areaM2[i],bore*1e-6)
  const shape=status==='consistent'||status==='closed'?section(R,v.radius[i],v.iceHeight[i],v.depthM[i]):null
  return {status,shape,boreM2:bore,inventoryRatio,iceAreaM2,liquidAreaM2,openAreaM2:v.areaM2[i]}
}
