import {chromium} from '@playwright/test'
import {mkdir,writeFile} from 'node:fs/promises'
const output=process.env.WG_EVIDENCE_DIR||'test-results/spatial'
await mkdir(output,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.WG_CHROMIUM,args:process.env.WG_SOFTWARE_GL?['--use-angle=swiftshader','--enable-unsafe-swiftshader']:[]})
const results=[]
try{
 for(const [width,height] of [[1360,1080],[390,844]]){
  const p=await browser.newPage({viewport:{width,height},isMobile:width<500,hasTouch:width<500})
  p.on('console',m=>{if(m.type()==='error') console.error(m.text())})
  p.on('pageerror',e=>console.error(e))
  await p.goto((process.env.WG_URL||'http://127.0.0.1:5175/simulation-lab/spatial')+'?benchmark=1')
  const stage=p.getByTestId('spatial-stage')
  async function snap(name){
    await stage.locator('canvas').waitFor()
    await p.waitForTimeout(1400)
    await p.screenshot({path:output+'/'+name+'.png',fullPage:true})
  }
  await snap(width<500?'mobile':'ice')
  if(width>500){
    const time=async n=>p.getByLabel('Physical time').evaluate((el,value)=>{
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,value)
      el.dispatchEvent(new Event('input',{bubbles:true}))
    },String(n))
    const field=p.getByLabel('Spatial field')
    await time(0);await snap('normal');await time(8);await snap('early-freeze')
    await time(120);await snap('particles')
    await field.selectOption('gasC');await snap('temperature')
    await field.selectOption('pressurePa');await snap('pressure')
    await p.getByLabel('Spatial view').selectOption('cross-section');await snap('section')
    await p.getByLabel('Spatial view').selectOption('cutaway')
    await field.selectOption('flow')
    await p.getByLabel('Next cell').click();await snap('station')
    await p.getByLabel('Chart quantity').selectOption('areaM2');await snap('distance')
    await p.getByRole('button',{name:/Peak occupancy/}).click()
    await time(180);await snap('critical')
    await p.getByRole('button',{name:'History · min'}).click()
    await time(207);await snap('heating')
    await time(240);await snap('recovery')
    await p.getByLabel('Spatial scenario').selectOption('Cooling & pooling');await snap('condensate')
    await p.getByLabel('Spatial scenario').selectOption('Wall frost assumption');await snap('wall')
    await p.getByLabel('Spatial scenario').selectOption('Freeze & recovery');await stage.locator('canvas').waitFor()
  }
  await p.getByRole('button',{name:'Play',exact:true}).click()
  const stats=await p.evaluate(async()=>{
    const canvas=document.querySelector('.wg-stage canvas')
    const gl=canvas.getContext('webgl2')
    const ext=gl.getExtension('WEBGL_debug_renderer_info')
    const renderer=ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):'unknown'
    performance.clearMarks()
    const start=performance.now()
    await new Promise(resolve=>setTimeout(resolve,6500))
    const count=performance.getEntriesByName('winterguard:render-frame').length
    const ms=performance.now()-start
    return {renderer,count,ms,fps:count*1000/ms,buffer:[canvas.width,canvas.height]}
  })
  console.log(width,stats)
  results.push({width,height,...stats})
  await p.close()
 }
 await writeFile(output+'/benchmark.json',JSON.stringify(results,null,2))
}finally{await browser.close()}
