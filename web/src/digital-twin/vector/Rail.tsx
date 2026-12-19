import type {Snapshot} from '../spatial/model'
const sprite=import.meta.env.BASE_URL+'assets/vector-2.3c.1/markers.svg'
// Registry field IDs from markers.svg mapped to existing simulated frame values.
const fields=[
  ['wall_c','Wall','°C',(f:Snapshot,i:number)=>f.values.wallC[i]],
  ['pressure_gauge_pa','Pressure','Pa(g)',(f:Snapshot,i:number)=>f.values.pressurePa[i]],
  ['dry_flow_actual_m3h','Flow (model basis)','m³/h',(f:Snapshot)=>f.flowM3h],
  ['pool_depth_m','Pool depth','mm',(f:Snapshot,i:number)=>f.values.depthM[i]*1000],
] as const
/** DOM asset rail. No physical sensor coordinates exist, so nothing is pinned in 3D. */
export function Rail({frame,index}:{frame:Snapshot;index:number}){
  return <div className="vx-rail" data-testid="marker-rail" aria-label="Registry signals for the pinned cell">
    {fields.map(([id,label,unit,read])=>{
      const n=read(frame,index),known=Number.isFinite(n)
      return <span key={id} className={known?'sim':'unknown'} data-field={id} title={known?'Simulated value, not a measurement':'Unavailable: no value is substituted'}>
        <svg aria-hidden="true"><use href={sprite+'#'+id}/></svg>{label} {known?n.toFixed(id==='pool_depth_m'?1:2)+' '+unit:'—'}<em>{known?'◆ SIM':'unknown'}</em></span>
    })}
    <small>Registry rail · no surveyed sensor positions · no measured feed</small>
  </div>
}
