import {test,expect} from '@playwright/test'
import {assets,focus} from '../src/landfill/site'
import {build} from '../src/landfill/equipment'
import facility from '../../physics/network/facility.synthetic.json' with {type:'json'}
import {Box3} from 'three'

test('scene registry preserves gas topology and separates synthetic liquid infrastructure',()=>{
  const ids=new Set(assets.map(a=>a.id))
  expect(ids.size).toBe(assets.length)
  for(const item of [...facility.pipes,...facility.nodes,...facility.drains]){
    expect(assets.find(a=>a.id===item.id)?.backendId).toBe(item.id)
  }
  for(const p of facility.pipes)expect(assets.find(a=>a.id===p.id)?.ends).toEqual([p.start,p.end])
  for(const a of assets){
    expect([...a.position,...focus(a)].every(Number.isFinite)).toBeTruthy()
    expect(a.size.every(n=>n>0)).toBeTruthy()
    expect(new Box3().setFromObject(build(a)).isEmpty()).toBeFalsy()
    if(a.system==='Leachate')expect(a.backendId).toBeNull()
    if(a.route){
      expect(a.route[0]).toEqual(a.position)
      for(const id of a.ends!)if(id!=='infiltration')expect(assets.find(b=>b.id===id)?.system).toBe(a.system)
    }
  }
})

test('select geometry, orbit, zoom, focus, change section and return to standalone replay',async({page})=>{
  test.setTimeout(120000)
  const errors:string[]=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())})
  await page.goto('/simulation-lab/landfill?verify=1')
  await page.waitForFunction(()=>{
    const roots=document.querySelector('canvas')?.dataset.roots
    return roots?.includes('spruce-atlas.png')&&roots.match(/=vector/g)?.length===7
  })
  const tank=page.locator('[data-anchor="lt-01"]')
  await expect.poll(()=>tank.evaluate(e=>e.style.left)).toBeTruthy()
  const canvas=page.locator('canvas')
  const box=await canvas.boundingBox()
  const x=box!.width*.5,y=box!.y+box!.height*.5
  const initial=await tank.getAttribute('style')
  await page.mouse.move(x,y)
  await page.mouse.down()
  await page.mouse.move(x+48,y+4)
  await page.mouse.up()
  await expect.poll(()=>tank.getAttribute('style')).not.toEqual(initial)
  const rotated=await tank.getAttribute('style')
  await page.getByLabel('Zoom in').click()
  await expect.poll(()=>tank.getAttribute('style')).not.toEqual(rotated)
  await page.getByText('Reset view').click()
  await expect.poll(()=>tank.getAttribute('style')).toEqual(initial)
  const rect=await tank.boundingBox()
  await page.mouse.click(rect!.x+rect!.width/2,rect!.y+rect!.height+85)
  await expect(page.getByRole('combobox')).toHaveValue('lt-01')
  await page.locator('[data-anchor="blower"]').click()
  await expect(page.getByRole('combobox')).toHaveValue('blower')
  await page.getByText('Focus asset').click()
  await expect(tank).toBeHidden()
  await page.getByText('Surface',{exact:true}).click()
  await expect(page.locator('option[value="lp-01"]')).toHaveCount(0)
  await page.getByText('Cutaway',{exact:true}).click()
  await page.getByRole('combobox').selectOption('lp-01')
  await expect(page.getByText('Unmapped')).toBeVisible()
  await page.setViewportSize({width:390,height:844})
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await page.getByRole('link',{name:'Replay'}).click()
  await expect(page.getByRole('heading',{name:'Pipeline inspection'})).toBeVisible()
  expect(errors).toEqual([])
})
