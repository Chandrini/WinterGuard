import {test,expect} from '@playwright/test'
import {solve} from '../src/digital-twin/spatial/solver'
import {defaults as c} from '../src/digital-twin/spatial/model'
import {synthetic} from '../src/landfill/network'
import {section,cellPhase} from '../src/digital-twin/vector/section'
import {recoveryCheck} from '../src/digital-twin/vector/Novelty'

test('phase section matches simulated inventory and flags the Severe overfill',()=>{
  const R=c.diameterM/2,bore=Math.PI*R*R
  const empty=section(R,R,0,0)!,full=section(R,R,2*R,0)!
  expect(empty.gas).toBeCloseTo(bore,12)
  expect(full.bottom).toBeCloseTo(bore,12)
  expect(section(R,R,.15,.06)).toBeNull()
  const run=solve(c)
  let worst=0
  for(const frame of run.frames)for(let i=0;i<c.cells;i++){
    const p=cellPhase(run,frame,i)
    expect(p.status).not.toBe('conflict')
    expect(Math.abs(p.iceAreaM2+p.liquidAreaM2+p.openAreaM2-bore)).toBeLessThan(bore*1e-9)
    const s=p.shape!
    expect(Math.abs(s.wall+s.bottom+s.liquid+s.gas-bore)).toBeLessThan(bore*1e-12)
    worst=Math.max(worst,Math.abs(s.bottom-p.iceAreaM2),Math.abs(s.bottom+s.liquid-p.iceAreaM2-p.liquidAreaM2))
  }
  // Drawn segments come from the solver's tabulated heights; the readout uses mass areas.
  expect(worst/bore).toBeLessThan(5e-3)
  console.log('Max drawn vs inventory area mismatch, fraction of bore',worst/bore)
  const severe=solve({...c,feedKgS:.0026}),f=severe.frames[180],p=cellPhase(severe,f,60)
  expect(p.status).toBe('conflict')
  expect(p.shape).toBeNull()
  expect(p.inventoryRatio).toBeGreaterThan(1.09)
  expect(f.values.areaM2[60]).toBe(0)
  console.log('Severe minute 180, cell 61 inventory / bore volume',p.inventoryRatio)
})

test('recovery check separates apparent from verified recovery',()=>{
  const net=synthetic(solve(c),'Cold snap')
  const apparent=recoveryCheck(net,'branch-a',220,60)!
  expect(apparent.signals.flow).toBe(true)
  expect(apparent.iceClear&&apparent.signals.wall).toBe(false)
  expect(apparent.verdict).toMatch(/NOT verified/)
  const end=recoveryCheck(net,'branch-a',240,60)!
  expect(Object.values(end.signals).every(Boolean)).toBe(true)
  expect(end.iceClear).toBe(false)
  expect(end.verdict).toMatch(/FALSE RECOVERY/)
  expect(recoveryCheck(net,'branch-a',180,60)!.verdict).toBe('Not recovered')
  expect(recoveryCheck(synthetic(solve(c),'Missing data'),'branch-a',220,60)!.verdict).toMatch(/Unavailable/)
})

test('legacy stays default; enhanced wires 2.3C.1 hardware, section, rail and storyline',async({page})=>{
  test.setTimeout(90000)
  const errors:string[]=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.goto('/simulation-lab/landfill?verify=1')
  await expect(page.getByTestId('landfill')).toBeVisible()
  await expect(page.getByRole('group',{name:'Novelty storyline'})).toHaveCount(0)
  await expect(page.locator('canvas')).toHaveAttribute('data-roots',/well-a=/,{timeout:20000})
  expect(await page.locator('canvas').getAttribute('data-roots')).not.toContain('hardware-2.3c.1')

  await page.goto('/simulation-lab/landfill?twin=enhanced&verify=1')
  await page.getByRole('button',{name:'False recovery detection'}).click()
  await expect(page.getByTestId('recovery-verdict')).toHaveText(/FALSE RECOVERY/)
  await expect(page.getByTestId('phase-section')).toHaveAttribute('data-status','consistent')
  await expect(page.getByTestId('phase-section')).toContainText('cell 61 / 121')
  await expect(page.getByTestId('marker-rail').locator('[data-field]')).toHaveCount(4)
  await expect(page.locator('canvas')).toHaveAttribute('data-roots',/branch-a:service-flange=hardware-2\.3c\.1/,{timeout:20000})
  await expect(page.locator('canvas')).toHaveAttribute('data-roots',/trap-a:neck-collar=hardware-2\.3c\.1/)
  await page.getByRole('button',{name:'Fault-tolerant conservative heating'}).click()
  await expect(page.getByTestId('novelty-evidence')).toContainText('NOT DEMONSTRATED')
  await expect(page.getByTestId('marker-rail').locator('.unknown')).toHaveCount(4)
  await expect(page.getByTestId('phase-section')).toHaveAttribute('data-status','unknown')
  await page.getByRole('button',{name:'Shutdown-induced freeze cascade'}).click()
  await expect(page.getByTestId('novelty-evidence')).toContainText('not re-simulated')
  await page.getByRole('button',{name:'Adaptive automation'}).click()
  await expect(page.getByTestId('novelty-evidence')).toContainText('COMPUTED')
  await page.getByRole('button',{name:'← Overview'}).click()
  await expect(page.locator('canvas')).not.toHaveAttribute('data-roots',/service-flange/,{timeout:20000})
  expect(errors).toEqual([])
})

test('spatial lab flags the Severe overfill instead of drawing it',async({page})=>{
  test.setTimeout(120000)
  await page.goto('/simulation-lab/spatial?twin=enhanced')
  await expect(page.locator('.spatial[data-solved=true]')).toBeVisible({timeout:20000})
  await page.getByLabel('Spatial scenario').selectOption('Severe restriction')
  await expect(page.locator('.spatial[data-solved=true]')).toBeVisible({timeout:30000})
  await page.getByLabel('Pin cell 61').click()
  await expect(page.getByTestId('overfill')).toContainText(/109\.\d %/,{timeout:20000})
  await expect(page.getByTestId('phase-section')).toHaveAttribute('data-status','conflict')
})
