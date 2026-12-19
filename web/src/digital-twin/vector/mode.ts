import {createContext,useContext} from 'react'
export type Renderer='enhanced'|'legacy'
/** `?twin=enhanced` opts in; anything else keeps the verified 2.3B renderer. */
export function rendererFromUrl(search=typeof location==='undefined'?'':location.search):Renderer{
  return new URLSearchParams(search).get('twin')==='enhanced'?'enhanced':'legacy'
}
export const RendererContext=createContext<Renderer>(rendererFromUrl())
export const useEnhanced=()=>useContext(RendererContext)==='enhanced'
