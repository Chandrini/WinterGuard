import {assets,type Asset,type Point} from './site'

// Local illustration only. Keep provider origins, lengths and station indices intact.
export function displayRoute(a:Asset):Point[]{
  const route=a.route!
  if(!assets.includes(a))return route
  switch(a.id){
    case 'header':return route.map(([x,y,z])=>[x,y,z===.78?1.20:z])
    case 'ls-02':return [route[0],[-9.35,-9.54,.69],[-12.52,-9.54,.69]]
    case 'lr-01':return [[-13.53,-8.70,.69],[-13.53,-8.56,.69],[-17.7,-8.56,.69],...route.slice(3)]
    default:return route
  }
}

export const proposal={
  west:[-11.8,0,.43] as Point,central:[1,0,.43] as Point,westConnectionY:-1.05,diameter:.49104
}
// Render keys exist only inside this layout. No provider IDs, observations or graph edges.
export function composition(config=proposal){
  const well=assets.find(a=>a.id==='well-a')!
  const branch=assets.find(a=>a.id==='branch-a')!
  const start:Point=[config.west[0],config.westConnectionY,config.west[2]]
  const feeder:Asset={...branch,id:'concept:feeder',name:'Proposed feeder',backendId:null,
    ends:undefined,position:start,route:[start,branch.position],size:[config.diameter,config.diameter,config.diameter]}
  return [...assets.map(a=>a.system==='Gas extraction'&&a.route?
    {...a,route:displayRoute(a),size:a.size.map(n=>n*1.44) as Point}:a),
    {...well,id:'concept:west',name:'Proposed West well',position:config.west,backendId:null},
    {...well,id:'concept:central',name:'Proposed Central well',position:config.central,backendId:null},feeder]
}
