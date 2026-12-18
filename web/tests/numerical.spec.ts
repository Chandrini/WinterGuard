import {test,expect} from '@playwright/test'
import {solve,phase,height} from '../src/digital-twin/spatial/solver'
import {defaults as c,longPipe,nextEdge,validate,advance,centreline,type NetworkFrame} from '../src/digital-twin/spatial/model'
import {gaussian,particlePoint,sample} from '../src/digital-twin/spatial/passage'

test('mass, energy, restriction and recovery',()=>{
  const run=solve(c)
  const cold=run.frames[180], end=run.frames.at(-1)!
  expect(cold.values.fraction[60]).toBeGreaterThan(.6)
  expect(end.values.iceKg[60]).toBeLessThan(cold.values.iceKg[60])
  expect(end.flowM3h).toBeGreaterThan(cold.flowM3h)
  expect(end.drainedKg).toBeGreaterThan(0)
  for(const frame of run.frames){
    expect(Math.abs(frame.massErrorKg)).toBeLessThan(1e-8)
    expect(Math.abs(frame.energyErrorJ)).toBeLessThan(.001)
    const v=frame.values
    expect(v.waterKg.every(m=>m>=0)&&v.iceKg.every(m=>m>=0)).toBeTruthy()
    expect(v.areaM2.every((a,i)=>a>=0&&a<=Math.PI*.1**2&&Math.abs(a*v.velocity[i]*c.gasDensity-frame.massFlowKgS)<1e-9)).toBeTruthy()
    const {r,level}=sample(run,frame,run.dx*60.5)
    const [y,z]=particlePoint(r,level,.72,.34)
    expect(y>=level && Math.hypot(y,z)<=r).toBeTruthy()
  }
  console.log('Peak residuals kg / J',...(['massErrorKg','energyErrorJ'] as const).map(k=>Math.max(...run.frames.map(f=>Math.abs(f[k])))))
})
test('dry, latent plateau, sensitivity and repeatability',()=>{
  expect(phase(c.latentJkg/2,1,200,c)).toEqual({ice:.5,liquid:.5,temp:0})
  const last=(changes:Partial<typeof c>)=>solve({...c,...changes}).frames.at(-1)!
  expect(last({feedKgS:0}).values.iceKg.every(x=>x===0)).toBeTruthy()
  expect(last({heaterW:0}).values.iceKg[60]).toBeGreaterThan(0)
  expect(last({drainKgS:0}).drainedKg).toBe(0)
  expect(last({ambientC:10}).values.wallC[0]).toBeGreaterThan(0)
  expect(last({diameterM:.18}).flowM3h).toBeLessThan(last({}).flowM3h)
  expect(last({})).toEqual(last({}))
})
test('sealed, reversed, missing and long pipe',()=>{
  const sealed=solve({...c,feedKgS:.003}).frames[150]
  expect(sealed.flowM3h).toBe(0)
  expect(Number.isNaN(sealed.values.pressurePa[60])).toBeTruthy()
  expect(solve({...c,outletPa:-299}).frames[0].flowM3h).toBeLessThan(0)
  expect(()=>validate({...c,atmospherePa:0})).toThrow()
  const run=solve(longPipe)
  expect(run.frames[180].values.iceKg[50]*run.frames[180].values.iceKg[150]).toBeGreaterThan(0)
  expect(nextEdge('start',[run.edge],{[run.edge.id]:null},.2)).toBeUndefined()
  expect(nextEdge('start',[run.edge],{[run.edge.id]:1},.2)).toBe(run.edge)
})
test('grid refinement, volume inversion and disconnected Gaussian support',()=>{
  const coarse=solve(c).frames[180], fine=solve({...c,cells:241,stepS:5}).frames[180]
  console.log('Flow m³/h coarse / fine',coarse.flowM3h,fine.flowM3h)
  expect(Math.abs(coarse.flowM3h/fine.flowM3h-1)).toBeLessThan(.03)
  for(let i=1;i<100;i++){
    const x=1-height(i/100)
    expect(Math.abs((Math.acos(x)-x*Math.sqrt(1-x*x))/Math.PI-i/100)).toBeLessThan(.00001)
  }
  const a=new Float64Array([2,4,100])
  expect(gaussian(a,new Float64Array([1,0,1]),0,3)).toBe(2)
  expect(a[0]).toBe(2)
})

test('connected centreline and signed junction transfer retain excess transit time',()=>{
  const {edge,frames,dx}=solve(c)
  const frame=frames[0],lengthM=dx*c.cells
  const shared={edge,frame,lengthM}
  const network:NetworkFrame={
    nodes:{join:[8,0,0]},
    pipes:{
      [edge.id]:shared,
      downstream:{...shared,edge:{...edge,id:'downstream',from:'join',to:'sink'}},
      reverse:{...shared,edge:{...edge,id:'reverse',from:'other'},
        frame:{...frame,flowM3h:-frame.flowM3h,values:{...frame.values,velocity:frame.values.velocity.map(x=>-x)}}}
    }
  }
  const start={id:edge.id,s:lengthM-.01,u:.3,v:.2}
  const dt=.03/frame.values.velocity[0]
  const next=advance(network,start,dt,()=>.1)!
  expect(next.id).toBe('downstream')
  expect(next.s).toBeCloseTo(.02)
  expect(centreline(network,{...start,s:lengthM})).toEqual(centreline(network,{...next,s:0}))
  const back=advance(network,start,dt,()=>.9)!
  expect(back.id).toBe('reverse')
  expect(back.s).toBeCloseTo(lengthM-.02)
})
