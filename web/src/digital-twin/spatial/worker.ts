import {solve} from './solver'
self.onmessage=({data})=>{
  try { self.postMessage({run:solve(data)}) }
  catch(error){ self.postMessage({error:String(error)}) }
}
