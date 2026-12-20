import {grid,validate,type Config,type Sample,type Snapshot,type SpatialRun} from './model'
const pi=Math.PI
// Normalized circular segment area inversion by monotone lookup.
const table=Float64Array.from({length:4097},(_,i)=>{
  const x=1-i/2048
  return (Math.acos(x)-x*Math.sqrt(1-x*x))/pi
})
export function height(fraction:number) {
  if(fraction<=0) return 0
  if(fraction>=1) return 2
  let a=0,b=4096
  while(b-a>1){
    const m=(a+b)>>1
    if(table[m]<fraction) a=m
    else b=m
  }
  return (a+(fraction-table[a])/(table[b]-table[a]))/2048
}
export function phase(energy:number,mass:number,capacity:number,c:Config) {
  const liquid=Math.min(mass,Math.max(0,energy/c.latentJkg))
  return {liquid,ice:mass-liquid,temp:(energy-liquid*c.latentJkg)/
    (capacity+liquid*c.waterCp+(mass-liquid)*c.iceCp)}
}
function fields(n:number) {
  const array=()=>new Float64Array(n)
  return {wallC:array(),gasC:array(),pressurePa:array(),velocity:array(),waterKg:array(),iceKg:array(),
    depthM:array(),areaM2:array(),fraction:array(),heatW:array(),iceHeight:array(),radius:array()}
}
type Fields=Record<keyof Sample,Float64Array>
export function hydraulics(c:Config,v:Fields,dx:number,head:number) {
  const bore=pi*c.diameterM**2/4
  const dh=new Float64Array(c.cells)
  for(let i=0;i<c.cells;i++){
    const iceArea=v.iceKg[i]/(c.iceDensity*dx)
    const liquidArea=v.waterKg[i]/(c.waterDensity*dx)
    const r=c.wallDeposit?Math.sqrt(Math.max(0,(bore-iceArea)/pi)):c.diameterM/2
    const floorArea=c.wallDeposit?0:iceArea
    const bottom=r*height(floorArea/(pi*r*r||1))
    const level=r*height((floorArea+liquidArea)/(pi*r*r||1))
    v.radius[i]=r
    v.iceHeight[i]=bottom
    v.depthM[i]=level-bottom
    v.areaM2[i]=Math.max(0,bore-iceArea-liquidArea)
    v.fraction[i]=1-v.areaM2[i]/bore
    const theta=Math.acos(Math.max(-1,Math.min(1,1-level/(r||1))))
    dh[i]=4*v.areaM2[i]/(2*r*(pi-theta+Math.sin(theta))||1)
  }
  if(v.areaM2.some(a=>a<=1e-9*bore)){
    v.velocity.fill(0)
    v.pressurePa.fill(NaN)
    return 0
  }
  const losses=new Float64Array(c.cells)
  function drop(q:number) {
    let sum=0
    for(let i=0;i<c.cells;i++){
      const speed=q/v.areaM2[i]
      const re=c.gasDensity*speed*dh[i]/c.viscosity
      const laminar=64/Math.max(re,1e-20)
      const turbulent=.25/Math.log10(c.roughnessM/(3.7*dh[i])+5.74/Math.max(1,re)**.9)**2
      const f=laminar+(turbulent-laminar)*Math.min(1,Math.max(0,(re-2300)/1700))
      losses[i]=.5*c.gasDensity*speed*speed*(f*dx/dh[i]+c.lossK/c.cells)
      sum+=losses[i]
    }
    return sum
  }
  let low=0,high=bore*50
  if(drop(high)<Math.abs(head)) throw Error('Flow exceeds low-speed model range.')
  for(let k=0;k<36;k++){
    const mid=(low+high)/2
    if(drop(mid)<Math.abs(head)) low=mid
    else high=mid
  }
  const q=Math.sign(head)*low
  drop(low)
  let pressure=c.inletPa
  for(let i=0;i<c.cells;i++){
    v.velocity[i]=q/v.areaM2[i]
    v.pressurePa[i]=pressure-Math.sign(q)*losses[i]/2
    pressure-=Math.sign(q)*losses[i]
  }
  return q
}
export function solve(c:Config):SpatialRun {
  validate(c)
  const {edge,dx,horizontal,weights}=grid(c)
  const capacity=pi*(c.outerM**2-c.diameterM**2)*dx*c.wallDensity*c.wallCp/4
  const wallR=Math.log(c.outerM/c.diameterM)/(2*pi*c.wallK*dx)
  const insulated=c.outerM+2*c.insulationM
  const external=1/(wallR/2+Math.log(insulated/c.outerM)/(2*pi*c.insulationK*dx)+1/(pi*insulated*dx*c.outsideH))
  const internal=1/(wallR/2+1/(pi*c.diameterM*dx*c.insideH))
  const v=fields(c.cells)
  v.wallC.fill(c.initialC)
  v.gasC.fill(c.inletC)
  const energy=weights.map((w,i)=>{
    v.waterKg[i]=c.initialWaterKg*w
    v.iceKg[i]=c.initialIceKg*w
    return c.initialC*(capacity+v.waterKg[i]*c.waterCp+v.iceKg[i]*c.iceCp)+v.waterKg[i]*c.latentJkg
  })
  const sum=(arr:Float64Array)=>arr.reduce((a,b)=>a+b,0)
  let expectedEnergy=sum(energy), supplied=c.initialWaterKg+c.initialIceKg,drainedKg=0,heaterWh=0
  const head=c.inletPa-c.outletPa-c.gasDensity*9.80665*(c.profile.at(-1)![1]-c.profile[0][1])
  function flow(){
    const result=hydraulics(c,v,dx,head)
    for(let i=0;i<c.cells;i++) v.pressurePa[i]-=c.gasDensity*9.80665*(edge.xyz[3*i+1]-c.profile[0][1])
    return result
  }
  let q=flow()
  const frames:Snapshot[]=[]
  for(let t=0;t<=c.durationS;t+=c.stepS){
    if(t%c.snapshotS===0){
      frames.push({elapsedS:t,flowM3h:q*3600,massFlowKgS:q*c.gasDensity,values:structuredClone(v),
        massErrorKg:sum(v.waterKg)+sum(v.iceKg)+drainedKg-supplied,
        energyErrorJ:sum(energy)-expectedEnergy,drainedKg,heaterWh})
    }
    if(t===c.durationS) break
    const dt=c.stepS
    const warm=Math.max(0,t+dt-Math.max(t,c.heaterStartS))
    const feed=Math.max(0,Math.min(t+dt,c.feedEndS)-Math.max(t,c.feedStartS))*c.feedKgS
    const heatCapacityRate=Math.abs(q)*c.gasDensity*c.gasCp
    const exchange=heatCapacityRate ? -heatCapacityRate*Math.expm1(-internal/heatCapacityRate):0
    let gas=c.inletC
    for(let j=0;j<c.cells;j++){
      const i=q<0?c.cells-1-j:j
      const w=weights[i]
      const mass=v.waterKg[i]+v.iceKg[i]+w*feed
      const unheated=energy[i]+w*feed*c.latentJkg+dt*(external*c.ambientC+exchange*gas)
      const limit=mass*c.latentJkg+c.cutoffC*(capacity+mass*c.waterCp+dt*(external+exchange))
      const heating=Math.min(w*warm*c.heaterW,Math.max(0,limit-unheated))
      const input=w*feed*c.latentJkg+heating
      const rhs=energy[i]+input+dt*(external*c.ambientC+exchange*gas)
      // Backward Euler with a piecewise-linear enthalpy plateau.
      const state=phase(rhs,mass,capacity+dt*(external+exchange),c)
      const gasHeat=exchange*(gas-state.temp)
      if(heatCapacityRate) gas-=gasHeat/heatCapacityRate
      v.gasC[i]=heatCapacityRate?gas:NaN
      v.heatW[i]=external*(c.ambientC-state.temp)+gasHeat
      const drain=Math.min(state.liquid,w*warm*c.drainKgS)
      const outgoing=drain*(c.latentJkg+c.waterCp*state.temp)
      supplied+=w*feed
      drainedKg+=drain
      heaterWh+=heating/3600
      expectedEnergy+=input+dt*v.heatW[i]-outgoing
      v.waterKg[i]=state.liquid-drain
      v.iceKg[i]=state.ice
      v.wallC[i]=state.temp
      energy[i]=state.temp*(capacity+v.waterKg[i]*c.waterCp+state.ice*c.iceCp)+v.waterKg[i]*c.latentJkg
      if(!Number.isFinite(energy[i]) || Math.abs(state.temp)>150) throw Error('Thermal state outside demonstration range.')
    }
    q=flow()
  }
  return {version:1,config:c,edge,horizontal,dx,frames,source:'Reduced-order • synthetic',classification:'SIMULATED',synthetic:true}
}
