import type {DigitalTwinProps} from './Landfill'
import type {Scenario} from './network'

// Reads the operator dashboard's "Open in Digital Twin" link
// (/simulation-lab/landfill?facility&asset&incident&scenario&timestampS).
// Only the synthetic demo facility is accepted; anything else is ignored, never guessed.
export const twinFacility='demo-landfill'
const scenarios:readonly Scenario[]=['Cold snap','Reverse','Stopped','Sealed','Missing data']
const id=/^[a-z0-9][a-z0-9-]{0,63}$/

export function twinPropsFromUrl(search:string):Pick<DigitalTwinProps,'selectedAssetId'|'selectedIncidentId'|'scenario'|'playback'>{
  const q=new URLSearchParams(search)
  const facility=q.get('facility')
  if(facility!==null&&facility!==twinFacility)return {}
  const asset=q.get('asset'),incident=q.get('incident'),name=q.get('scenario'),t=q.get('timestampS')
  const scenario=scenarios.find(s=>s===name)
  const seconds=t===null||t.trim()===''?NaN:Number(t)
  return {
    ...(asset&&id.test(asset)&&{selectedAssetId:asset}),
    ...(asset&&incident&&id.test(asset)&&id.test(incident)&&{selectedIncidentId:incident}),
    ...(scenario&&{scenario}),
    ...(Number.isFinite(seconds)&&seconds>=0&&(!name||scenario)&&{playback:{timestampS:seconds,playing:false,speed:240}}),
  }
}
