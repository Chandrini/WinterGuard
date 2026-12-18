import {test,expect} from '@playwright/test'
import {defaults} from '../src/digital-twin/spatial/model'
import {solve} from '../src/digital-twin/spatial/solver'
import {grade,peak,synthetic,transfer,value,scales} from '../src/landfill/network'

test('synthetic network shares snapshots and retains two separate severity regions',()=>{
  const run=solve(defaults)
  const net=synthetic(run,'Cold snap')
  const a=net.series['branch-a']
  expect(a.run.frames[180].values).toBe(run.frames[180].values)
  expect(peak(a,180)).toBe(60)
  expect([0,29,43,60,95].map(i=>grade(a.severity[180][i],net.limits))).toEqual(['Normal','Warning','Normal','Critical','Normal'])
  expect([0,90,180,240].map(i=>grade(a.severity[i][60],net.limits))).toEqual(['Normal','Warning','Critical','Normal'])
  expect(value(a,180,60,'ice')).toBeLessThan(run.frames[180].values.fraction[60]*100)
  expect(new Set(Object.values(scales).map(s=>s.slice(4).join())).size).toBe(7)
  expect(net.intervention[207]).toMatch(/heating/)
})
test('continuous signed junction travel and stopped, sealed and missing cases',()=>{
  const base=solve(defaults)
  for(const name of ['Cold snap','Reverse','Stopped','Sealed','Missing data'] as const){
    const net=synthetic(base,name)
    const a=net.series['branch-a'],h=net.series.header
    const tracer=(time:number)=>transfer(a,h,180,time,45)
    if(name==='Cold snap'||name==='Reverse'){
      expect(tracer(45)?.fromJoin).toBeCloseTo(0)
      expect(tracer(44.999)?.id).toBe(name==='Cold snap'?'branch-a':'header')
      expect(tracer(45.001)?.id).toBe(name==='Cold snap'?'header':'branch-a')
      expect(Math.abs(tracer(44.999)!.fromJoin)).toBeLessThan(.01)
    }else expect(tracer(44)).toBeNull()
    if(name==='Missing data')expect(grade(value(a,180,60,'risk'),net.limits)).toBe('Unavailable')
    if(name==='Sealed')expect(value(a,180,60,'ice')).toBe(100)
  }
})

test('in-place to detailed inspection retains station, time, mode changes and playback speed',async({page})=>{
  test.setTimeout(120000)
  const errors:string[]=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.goto('/simulation-lab/landfill')
  const btn=(name:string)=>page.getByRole('button',{name,exact:true})
  await page.waitForSelector('[data-anchor="branch-a"]')
  await page.locator('[data-anchor="branch-a"]').click()
  await page.getByLabel('Network station').press('ArrowRight')
  await page.getByLabel('Network time').press('ArrowRight')
  await page.getByLabel('Cycle playback speed').click()
  await btn('Pressure').click()
  await btn('Open Detailed Inspection').click()
  await expect(page.getByLabel('Station',{exact:true})).toHaveValue('61')
  await expect(page.getByLabel('Physical time')).toHaveValue('181')
  await expect(page.getByLabel('Time compression')).toHaveValue('480')
  await page.getByLabel('Physical time').press('ArrowRight')
  await btn('← Back to network').click()
  await expect(page.getByLabel('Network time')).toHaveValue('182')
  await expect(btn('Pressure')).toHaveAttribute('aria-pressed','true')
  await btn('Gas flow').click()
  await btn('Stopped').click()
  await expect(page.locator('.site-flow path')).toHaveAttribute('d','')
  await btn('Missing data').click()
  await expect(page.getByText('Risk Unavailable')).toBeVisible()
  await btn('Reverse').click()
  await page.getByRole('combobox').selectOption('branch-b')
  await btn('Open Detailed Inspection').click()
  await expect(page.getByText('Branch B · branch-b')).toBeVisible()
  await expect(page.getByLabel('Physical time')).toHaveValue('182')
  await btn('← Back to network').click()
  await btn('Play').click()
  await expect(page.getByLabel('Network time')).not.toHaveValue('182')
  await btn('Pause').click()
  expect(errors).toEqual([])
})

test('paused flow projection survives scrubbing and a sealed branch retains no through-flow',async({page})=>{
  test.setTimeout(90000)
  await page.goto('/simulation-lab/landfill')
  const projection=page.locator('.site-flow path')
  await expect(projection).toHaveAttribute('d',/^M/,{timeout:20000})
  const original=await projection.getAttribute('d')
  await page.getByLabel('Network time').press('Home')
  await expect(projection).not.toHaveAttribute('d',original!)
  await page.getByLabel('Network time').press('End')
  await page.getByLabel('Network time').evaluate(el=>{
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value')!.set!.call(el,'180')
    el.dispatchEvent(new Event('input',{bubbles:true}))
  })
  await expect(projection).toHaveAttribute('d',original!)
  await page.getByRole('button',{name:'Sealed',exact:true}).click()
  await expect(page.locator('.net-title')).toContainText('No flow')
  await expect(page.locator('.net-panel').getByText('Ice occupancy').locator('..')).toContainText('100.00 %')
  await expect(projection).toHaveAttribute('d',/^M/)
  await page.getByRole('button',{name:'Stopped',exact:true}).click()
  await expect(projection).toHaveAttribute('d','')
})
