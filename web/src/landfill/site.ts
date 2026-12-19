import facility from '../../../physics/network/facility.synthetic.json' with {type:'json'}

export type Point=[number,number,number]
export type System='Gas extraction'|'Leachate'
export type Kind='well'|'blower'|'pump'|'sump'|'tank'|'trap'|'junction'|'line'
export interface Asset {
  id:string
  name:string
  system:System
  kind:Kind
  position:Point
  // Dimensions are the local model envelope or the line's display diameter.
  size:Point
  backendId:string|null
  route?:Point[]
  ends?:[string,string]
  buried:boolean
}
const known=new Set([...facility.nodes,...facility.pipes,...facility.drains].map(a=>a.id))
const gas='Gas extraction',liquid='Leachate'
function unit(id:string,name:string,kind:Kind,position:Point,size:Point,system:System=gas,buried=false):Asset{
  return {id,name,kind,position,size,system,buried,backendId:known.has(id)?id:null}
}
function line(id:string,name:string,system:System,route:Point[],ends:[string,string],diameter:number):Asset{
  return {...unit(id,name,'line',route[0],[diameter,diameter,diameter],system,true),route,ends}
}
// Illustrative section coordinates in metres. Pipe paths are exploded for visibility.
// The engineering fixture remains authoritative for stationing, exposure and bore.
const routes:Record<string,Point[]>={
  'branch-a':[[-7,-1.55,.43],[-3,-2.55,.43],[1,-1.55,.43]],
  'branch-b':[[10,-.55,.43],[1,-1.55,.43]],
  header:[[1,-1.55,.43],[1.5,-2.55,.78],[12.6,-2.55,.78],[12.6,1.05,.78],[12.6,1.05,-1.3],[14,1.05,-1.3]]
}
export const assets:Asset[]=[
  unit('well-a','Extraction well A','well',[-7,0,.43],[.58,8.7,.58]),
  unit('well-b','Extraction well B','well',[10,0,.43],[.58,8.7,.58]),
  ...facility.pipes.map(p=>line(p.id,p.id==='header'?'Gas header':'Branch '+p.id.slice(-1).toUpperCase(),gas,routes[p.id],[p.start,p.end],p.od_m*1.55)),
  unit('join','Gas junction','junction',[1,-1.55,.43],[.56,.56,.56],gas,true),
  unit('trap-a','Condensate trap','trap',[-3,-2.55,.43],[.65,1.32,.65],gas,true),
  unit('blower','Blower station','blower',[15,0,-1.3],[5.8,3.65,3.6]),
  unit('lt-01','Storage tank','tank',[-14.8,0,-1.7],[3.7,4.6,3.7],liquid),
  unit('ls-01','Collection sump','sump',[-8.6,-9.42,.69],[4.3,2.24,1.85],liquid,true),
  unit('lp-01','Transfer pump','pump',[-14.45,-9.38,.69],[5.65,2.2,1.85],liquid,true),
  line('ld-01','Perforated drain',liquid,[[15.4,-7.88,.72],[-7.2,-9.38,.72]],['infiltration','ls-01'],.36),
  line('ls-02','Suction line',liquid,[[-9.35,-9.91,.76],[-9.35,-9.57,.76],[-13.5,-9.57,.76]],['ls-01','lp-01'],.32),
  line('lr-01','Discharge riser',liquid,[[-13.5,-9.36,.76],[-13.5,-8.85,.76],[-17.7,-8.85,.76],[-17.7,1.6,.76],[-17.7,1.6,-1.7],[-16,1.6,-1.7]],['lp-01','lt-01'],.32)
]
export function focus(a:Asset):Point{
  if(a.route){
    const p=a.route[0],q=a.route[1]
    return p.map((n,i)=>(n+q[i])/2) as Point
  }
  const [x,y,z]=a.position
  return [x,y+(a.kind==='well'?-2.6:a.kind==='tank'||a.kind==='blower'?1.8:0),z]
}
