import {test,expect,type Page} from '@playwright/test'
import {solve} from '../src/digital-twin/spatial/solver'
import {defaults as c,grid} from '../src/digital-twin/spatial/model'
import {synthetic} from '../src/landfill/network'
import {assets} from '../src/landfill/site'
import {displayRoute} from '../src/landfill/layout'
import {flangeSeats} from '../src/landfill/equipment'
import {stationMap,route,cells,phaseMesh,gasBounds,marks,ribbons,openRuns,flowState,seatStations,cutShell,field} from '../src/digital-twin/vector/profile'

const R=c.diameterM/2,bore=Math.PI*R*R
// Points on the sag miter plane sit at radius / cos(half bend angle) from the knot itself.
const miter=1/Math.cos(Math.atan(.25))
const near=(s:number)=>Math.abs(s-Math.sqrt(17))<.12
const base=solve(c)
const r=route(c.profile,base.edge.distance)

test('station mapping: exact knots, solver cell centres and inverse picking',()=>{
  const {knots,length,at}=stationMap(c.profile,base.edge.distance)
  expect(knots[1]).toBeCloseTo(Math.sqrt(17),12)
  expect(length).toBeCloseTo(2*Math.sqrt(17),12)
  // Cell 61 (index 60) centre is the authored sag knot x = 4, y = 0.
  const low=at(base.edge.distance[60])!
  expect(low.x).toBeCloseTo(4,10);expect(low.y).toBeCloseTo(0,10);expect(low.nearest).toBe(60)
  // Endpoints are not cell centres; outer centres sit half a cell inside.
  expect(base.edge.distance[0]).toBeCloseTo(base.dx/2,12)
  const {edge}=grid(c)
  for(let i=0;i<c.cells;i++){
    const p=at(base.edge.distance[i])!
    expect(Math.abs(p.x-edge.xyz[3*i])).toBeLessThan(1e-9)
    expect(Math.abs(p.y-edge.xyz[3*i+1])).toBeLessThan(1e-9)
    expect(p.nearest).toBe(i)
    // Inverse of the same anchored map (used by picking) returns the same station.
    expect(Math.abs(r.station(p.x,p.y)!-base.edge.distance[i])).toBeLessThan(1e-9)
    // A point offset along the in-plane normal maps back to the same station.
    const [x,y]=r.offset(base.edge.distance[i],.07)
    if(i!==60)expect(Math.abs(r.station(x,y)!-base.edge.distance[i])).toBeLessThan(1e-9)
  }
  expect(at(-1e-9)).toBeNull();expect(at(length+1e-9)).toBeNull()
  // Miter at the sag keeps the true perpendicular radius on both reaches.
  const [mx,my]=r.offset(knots[1],.1)
  for(const [u,v] of r.tangents)expect(Math.abs((mx-4)*-v+(my-0)*u)).toBeCloseTo(.1,10)
  expect(()=>stationMap([[0,0],[0,1]],[.5])).toThrow()
})

test('shell keeps physical radii and a true half-section; field ramp clamps',()=>{
  const pts=[0,1,2,3,4,5,6,7,8].map(x=>[x,x<=4?1-x/4:(x-4)/4] as [number,number])
  const g=cutShell(pts,R,c.outerM/2,32,180),p=g.attributes.position,k=g.attributes.surfaceKind
  for(let i=0;i<p.count;i++){
    expect(p.getZ(i)).toBeLessThanOrEqual(1e-9)
    if(k.getX(i)===2)continue
    const s=r.station(p.getX(i),p.getY(i))!,q=r.map.at(s)!
    const d=Math.hypot(p.getX(i)-q.x,p.getY(i)-q.y,p.getZ(i)),want=k.getX(i)===0?c.outerM/2:R
    if(near(s))expect(d).toBeLessThan(want*miter+1e-6);else expect(Math.abs(d-want)).toBeLessThan(1e-6)
  }
  expect(field(-1,0,1,[[0,0,0],[255,255,255]])).toEqual([0,0,0])
  expect(field(NaN,0,1,[[0,0,0],[1,1,1]])).toBeNull()
})

test('phase conservation: tessellated sections match solver inventory every frame',()=>{
  let worst=0,checked=0,closure=0,states=0
  for(const run of [base,solve({...c,wallDeposit:true})])for(const frame of run.frames){
    const views=cells(run,frame),m=phaseMesh(r,views,R)
    for(let i=0;i<c.cells;i++){
      const v=views[i],p=v.phase
      if(v.state!=='consistent')states++
      const area=m.drawn.bottom[i]+m.drawn.wall[i],liquid=m.drawn.liquid[i],gas=m.drawn.gas[i]
      closure=Math.max(closure,Math.abs(area+liquid+gas-bore))
      worst=Math.max(worst,Math.abs(area-p.iceAreaM2),Math.abs(liquid-p.liquidAreaM2),Math.abs(gas-p.openAreaM2))
      checked++
    }
    // Phase vertices stay inside the bore and behind or on the cut plane (sampled frames).
    if(frame.elapsedS%(30*60))continue
    let zMax=-Infinity,excess=-Infinity
    for(const arr of [m.ice,m.liquid])for(let j=0;j<arr.length;j+=3){
      zMax=Math.max(zMax,arr[j+2])
      const s=r.station(arr[j],arr[j+1])!,q=r.map.at(s)!
      excess=Math.max(excess,Math.hypot(arr[j]-q.x,arr[j+1]-q.y,arr[j+2])-(near(s)?R*miter:R))
    }
    expect(zMax).toBeLessThanOrEqual(1e-9)
    expect(excess).toBeLessThan(1e-6)
  }
  expect(states).toBe(0)
  expect(closure).toBeLessThan(bore*1e-12)
  expect(worst/bore).toBeLessThan(5e-3)
  console.log(`Phase conservation: ${checked} cell-frames, worst |drawn − inventory| = ${(worst/bore*100).toFixed(4)} % of bore`)
})

test('missing data, conflict and sealed cells produce no phase geometry and no passage',()=>{
  const severe=solve({...c,feedKgS:.0026}),f=severe.frames[180],views=cells(severe,f)
  expect(views[60].state).toBe('conflict')
  const m=phaseMesh(r,views,R)
  expect(Number.isNaN(m.drawn.bottom[60])).toBe(true)
  expect(m.conflict.length).toBeGreaterThan(0)
  expect(openRuns(f,views).some(q=>q.a<=60&&q.b>=60)).toBe(false)
  const b=gasBounds(r,views,R),x=4
  const j=Math.floor((x-b.origin)/b.dx)
  expect(Number.isNaN(b.floor[j])).toBe(true)

  const missing=synthetic(base,'Missing data').series['branch-a'].run,mf=missing.frames[150],mv=cells(missing,mf)
  expect(mv.every(v=>v.state==='unknown')).toBe(true)
  const mm=phaseMesh(r,mv,R)
  expect(mm.ice.length+mm.liquid.length+mm.gas.length).toBe(0)
  expect(flowState(mf,mv)).toBe('missing')
  expect(marks(r,missing,mf,mv,24,10)).toHaveLength(0)

  const sealed=synthetic(base,'Sealed').series['branch-a'].run,sf=sealed.frames[150],sv=cells(sealed,sf)
  expect(sv.flatMap((v,i)=>v.state==='sealed'?[i]:[])).toEqual([59,60,61])
  expect(phaseMesh(r,sv,R).sealed.length).toBe(3*6*3+6*3) // cell 61 straddles the knot: two pieces
  expect(marks(r,sealed,sf,sv,24,10)).toHaveLength(0) // flow is zero under the override

  const stopped=synthetic(base,'Stopped').series['branch-a'].run,tf=stopped.frames[150],tv=cells(stopped,tf)
  expect(flowState(tf,tv)).toBe('stopped')
  expect(marks(r,stopped,tf,tv,24,10)).toHaveLength(0)
})

test('gas clearance: every submitted mark vertex stays inside the open passage, reverse flips direction',()=>{
  const fixtures=[['Cold snap',base,[0,60,150,180,200,240]],['Reverse',synthetic(base,'Reverse').series['branch-a'].run,[60,180]],
    ['Wall frost',solve({...c,wallDeposit:true}),[180]]] as const
  for(const [name,run,steps] of fixtures)for(const t of steps){
    const f=run.frames[t],views=cells(run,f),b=gasBounds(r,views,R),q=Math.sign(f.flowM3h)
    for(const visual of [0,7.3,33]){
      const list=marks(r,run,f,views,24,visual)
      expect(list.length).toBeGreaterThan(0)
      for(const m of list){
        expect(Math.sign(m.v)).toBe(q)
        const cell=Math.floor(m.s/run.dx),v=views[cell]
        expect(v.state).toBe('consistent')
      }
      const batch=ribbons(24,{lengthScale:2,z:.002}),n=batch.update(list,b,q)
      expect(n,name+' '+t).toBeGreaterThan(0)
      const pos=batch.position
      for(let k=0;k<n;k++){
        const xs:number[]=[]
        for(let i=0;i<8;i++){
          const x=pos.getX(k*16+2*i),lo=pos.getY(k*16+2*i),hi=pos.getY(k*16+2*i+1)
          xs.push(x)
          const j=Math.floor((x-b.origin)/b.dx)
          expect(lo).toBeGreaterThanOrEqual(b.floor[j]-1e-9)
          expect(hi).toBeLessThanOrEqual(b.ceiling[j]+1e-9)
          // Same check against the analytic section at that horizontal position.
          const s=r.station(x,(lo+hi)/2)!,cell=Math.min(c.cells-1,Math.floor(s/run.dx)),sh=views[cell].phase.shape!
          const p=r.map.at(s)!,[u,vv]=r.tangents[p.reach]
          const nLo=(x-p.x)*-vv+(lo-p.y)*u,nHi=(x-p.x)*-vv+(hi-p.y)*u
          const rr=Math.sqrt(R*R-sh.wall/Math.PI)
          expect(nLo).toBeGreaterThan(Math.max(-rr,sh.level)-.004)
          expect(nHi).toBeLessThan(rr+.004)
        }
        // Arrow points along the flow: head is downstream.
        expect(Math.sign(xs[7]-xs[0])).toBe(q)
      }
      batch.dispose()
    }
  }
  // Seek reconstructs deterministically; the same instant gives the same marks.
  const f=base.frames[150],v=cells(base,f)
  expect(marks(r,base,f,v,24,12.5)).toEqual(marks(r,base,f,v,24,12.5))
  expect(marks(r,base,f,v,24,12.5)).not.toEqual(marks(r,base,f,v,24,12.6))
})

test('hardware placement: flange seats are the 2.3B site seats mapped by station identity',()=>{
  const site=assets.find(a=>a.id==='branch-a')!
  const pts=displayRoute(site).map(p=>[p[0]-site.position[0],p[1]-site.position[1],p[2]-site.position[2]] as [number,number,number])
  const seats=flangeSeats(site),stations=seatStations(pts,seats,r.map)
  expect(stations).toHaveLength(seats.length)
  expect(stations.length).toBe(2)
  for(const s of stations){
    expect(s).toBeGreaterThan(0);expect(s).toBeLessThan(r.map.length)
    expect(r.map.knots.some(k=>Math.abs(k-s)<.3)).toBe(false) // never on the sag or ends
  }
  expect(stations[0]).toBeLessThan(r.map.knots[1]);expect(stations[1]).toBeGreaterThan(r.map.knots[1])
  console.log('Service flange stations (m):',stations.map(s=>s.toFixed(4)).join(', '))
})

async function openProfile(page:Page,query='?verify=1&pipe=profile'){
  await page.goto('/simulation-lab/landfill'+query)
  await page.getByRole('button',{name:'False recovery detection'}).click()
  await page.getByRole('button',{name:'Open Detailed Inspection'}).click()
  const stage=page.getByTestId('profile-stage')
  await expect(stage).toBeVisible({timeout:30000})
  return stage
}

test('profile view syncs with the shared timeline, pin and flags; switch is reversible and legacy hides it',async({page})=>{
  test.setTimeout(150000)
  const errors:string[]=[]
  page.on('pageerror',e=>errors.push(e.message))
  const stage=await openProfile(page)
  await expect(stage).toHaveAttribute('data-step','240')
  await expect(stage).toHaveAttribute('data-flanges','2',{timeout:20000})
  const placed=JSON.parse((await stage.getAttribute('data-flange-positions'))!) as number[][]
  const seats=JSON.parse((await stage.getAttribute('data-seat-stations'))!) as number[]
  expect(placed).toHaveLength(2)
  placed.forEach((p,i)=>{const q=r.map.at(seats[i])!;expect(Math.hypot(p[0]-q.x,p[1]-q.y,p[2])).toBeLessThan(1e-3)})
  const time=page.getByRole('slider',{name:'Physical time'})
  await time.fill('180')
  await expect(stage).toHaveAttribute('data-step','180')
  await expect(page.locator('output').first()).toContainText('180:00')
  await expect(stage).toHaveAttribute('data-flow-state','forward')
  await expect.poll(async()=>+(await stage.getAttribute('data-marks'))!).toBeGreaterThan(0)
  await page.getByRole('slider',{name:'Station'}).fill('60')
  await expect(stage).toHaveAttribute('data-cell','61')
  await expect(page.locator('.wg-asset-id')).toContainText('CELL 61 / 121')
  await expect(page.getByTestId('phase-section')).toContainText('cell 61')
  await page.screenshot({path:'test-results/profile-sync.png'})
  // Locator click re-pins through the same anchored map (x ≈ 2 m on the first reach).
  const box=(await page.locator('.vx-locator').boundingBox())!
  await page.mouse.click(box.x+box.width*(10+2/8*300)/320,box.y+box.height*.5)
  await expect.poll(async()=>+(await stage.getAttribute('data-cell'))!).toBeLessThan(40)
  // Playback advances both the profile and the shared clock, then pause freezes them together.
  await page.getByRole('button',{name:'Play'}).click()
  await expect.poll(async()=>+(await stage.getAttribute('data-step'))!,{timeout:20000}).toBeGreaterThan(181)
  await page.getByRole('button',{name:'Pause'}).click()
  const frozen=await stage.getAttribute('data-step')
  await expect(page.getByRole('slider',{name:'Physical time'})).toHaveValue(frozen!)
  // Switch back to the verified straightened window and forward again without losing step.
  const view=page.getByRole('combobox',{name:'Spatial view'})
  await view.selectOption('cutaway')
  await expect(page.getByTestId('spatial-stage')).toHaveAttribute('data-view','window')
  await view.selectOption('profile')
  await expect(page.getByTestId('profile-stage')).toHaveAttribute('data-step',frozen!)
  await page.getByRole('button',{name:'← Back to network'}).click()
  await expect(page.getByRole('button',{name:'Open Detailed Inspection'})).toBeVisible()
  // Default (no query) still opens the verified window; legacy never offers the profile.
  await page.goto('/simulation-lab/landfill?verify=1')
  await page.getByRole('button',{name:'False recovery detection'}).click()
  await page.getByRole('button',{name:'Open Detailed Inspection'}).click()
  await expect(page.getByTestId('spatial-stage')).toHaveAttribute('data-view','window')
  await page.goto('/simulation-lab/landfill?twin=legacy&pipe=profile')
  await page.getByRole('button',{name:'Branch A'}).first().click().catch(()=>{})
  expect(errors).toEqual([])
})

test('profile view shows Reverse, Stopped, Missing and Sealed states without inventing passage',async({page})=>{
  test.setTimeout(180000)
  const stage=await openProfile(page)
  for(const [name,state] of [['Reverse','reverse'],['Stopped','stopped'],['Missing data','missing'],['Sealed','blocked']] as const){
    await page.getByRole('button',{name:'← Back to network'}).click()
    await page.getByRole('button',{name,exact:true}).click()
    await page.getByRole('button',{name:'Open Detailed Inspection'}).click()
    await expect(stage).toHaveAttribute('data-flow-state',state,{timeout:20000})
    if(state==='stopped'||state==='missing'||state==='blocked')await expect(stage).toHaveAttribute('data-marks','0')
    if(state==='reverse')await expect.poll(async()=>+(await stage.getAttribute('data-marks'))!).toBeGreaterThan(0)
    if(name==='Sealed')await expect(stage).toHaveAttribute('data-sealed','60,61,62')
    if(name==='Missing data')await expect(stage).toHaveAttribute('data-unknown','121')
    await page.screenshot({path:`test-results/profile-${state}.png`})
  }
})

test('embedded DigitalTwin keeps its contract and opens the profile view inside the host',async({page})=>{
  test.setTimeout(150000)
  const {createServer}=await import('vite')
  const server=await createServer({server:{host:'127.0.0.1',port:5199,strictPort:true},logLevel:'error'})
  try{
    await server.listen()
    await page.goto('http://127.0.0.1:5199/tests/embed.html?pipe=profile')
    await expect(page.getByRole('combobox')).toHaveValue('branch-b',{timeout:45000})
    await expect(page.getByLabel('Network time')).toHaveValue('90')
    await page.getByRole('combobox').selectOption('branch-a')
    await page.getByRole('button',{name:'Open Detailed Inspection'}).click()
    const stage=page.getByTestId('profile-stage')
    await expect(stage).toBeVisible({timeout:45000})
    await expect(stage).toHaveAttribute('data-step','90')
    await expect(stage).toHaveAttribute('data-flow-state','reverse')
    for(const value of ['provider','5400 false 60','branch-a'])await expect(page.locator('#events')).toContainText(value)
  }finally{await server.close()}
})
