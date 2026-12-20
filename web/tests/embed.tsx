import {createRoot} from 'react-dom/client'
import {DigitalTwin} from '../src/digital-twin'
import {local} from '../src/digital-twin/spatial/Lab'
import {provider} from '../src/landfill/network'
const events=document.querySelector('#events')!
const emit=(...items:unknown[])=>{events.textContent+=items.join(' ')+'\n'}
const adapter=provider(local)
const root=createRoot(document.querySelector('#mount')!)
function render(id:string){
  root.render(<DigitalTwin selectedIncidentId={id} resolveIncident={key=>key==='example'?'branch-b':undefined}
    scenario="Reverse" playback={{timestampS:5400,playing:false,speed:60}}
    provider={{...adapter,load:signal=>{emit('provider');return adapter.load(signal)}}}
    onNavigate={emit} onAssetSelect={emit} onScenarioChange={emit}
    onPlaybackChange={p=>emit(p.timestampS,p.playing,p.speed)}/>)
}
render(location.hash==='#unknown'?'unknown':'example')
