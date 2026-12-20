import {createContext,useContext} from 'react'
export type Renderer='enhanced'|'legacy'
/** Enhanced 2.3D renderer by default. `?twin=legacy` restores the verified 2.3B renderer. */
export function rendererFromUrl(search=typeof location==='undefined'?'':location.search):Renderer{
  return new URLSearchParams(search).get('twin')==='legacy'?'legacy':'enhanced'
}
export const RendererContext=createContext<Renderer>(rendererFromUrl())
export const useEnhanced=()=>useContext(RendererContext)==='enhanced'
/**
 * 2.3C.2 detailed-inspection switch. The verified straightened window stays the default until the
 * physical-profile view passes review; `?pipe=profile` opens detailed inspection in the new view.
 * The view selector offers it in the enhanced renderer only, never in `?twin=legacy`.
 */
export type PipeView='window'|'profile'
export function pipeViewFromUrl(search=typeof location==='undefined'?'':location.search):PipeView{
  return new URLSearchParams(search).get('pipe')==='profile'?'profile':'window'
}
