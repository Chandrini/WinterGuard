import {createContext,useContext} from 'react'
export type Renderer='enhanced'|'legacy'
/** Enhanced 2.3D renderer by default. `?twin=legacy` restores the verified 2.3B renderer. */
export function rendererFromUrl(search=typeof location==='undefined'?'':location.search):Renderer{
  return new URLSearchParams(search).get('twin')==='legacy'?'legacy':'enhanced'
}
export const RendererContext=createContext<Renderer>(rendererFromUrl())
export const useEnhanced=()=>useContext(RendererContext)==='enhanced'
