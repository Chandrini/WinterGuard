import {chromium} from '@playwright/test'
import {mkdir,writeFile} from 'node:fs/promises'
const out=process.env.WG_EVIDENCE_DIR||'test-results/network'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.WG_CHROMIUM,headless:process.env.WG_HEADED!=='1',args:process.env.WG_SOFTWARE_GL==='1'?['--use-angle=swiftshader','--enable-unsafe-swiftshader','--enable-precise-memory-info']:['--enable-precise-memory-info']})
try{
 const page=await browser.newPage({viewport:{width:1440,height:970}})
 const errors=[]
 page.on('pageerror',e=>{console.log(e);errors.push(e.message)})
 page.on('console',m=>{if(m.type()==='error'){console.log(m.text());errors.push(m.text())}})
 await page.goto((process.env.WG_URL||'http://127.0.0.1:5173/simulation-lab/landfill')+'?benchmark=1')
 const shot=async n=>{
   await page.waitForTimeout(1500)
   await page.screenshot({path:out+'/'+n+'.png',fullPage:true})
 }
 const btn=name=>page.getByRole('button',{name,exact:true})
 await page.waitForSelector('canvas[data-stats]')
 if(process.env.WG_REQUIRE_HARDWARE==='1'){
   const renderer=await page.evaluate(()=>{
     const gl=document.querySelector('canvas').getContext('webgl2')
     const ext=gl.getExtension('WEBGL_debug_renderer_info')
     return ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):'unknown'
   })
   if(/swiftshader|software|llvmpipe|microsoft basic|unknown|lavapipe|warp|virtualbox/i.test(renderer)||
     !/nvidia|radeon|amd|intel|apple|adreno|mali|geforce/i.test(renderer))throw Error('Hardware renderer unverified: '+renderer)
 }
 await shot('overview')
 await page.locator('[data-anchor="branch-a"]').click()
 await shot('inplace')
 await btn('Open Detailed Inspection').click()
 await page.waitForSelector('.wg-stage canvas')
 await shot('detail')
 if(!process.env.QUICK){
   await btn('← Back to network').click()
   await btn('Reset view').click()
   for(const mode of ['Operational risk','Wall temperature','Pressure','Velocity magnitude','Ice occupancy','Liquid depth']){
     await btn(mode).click()
     await shot(mode.replaceAll(' ','-'))
   }
   await btn('Gas flow').click()
   await btn('Missing data').click()
   await shot('missing')
   await btn('Cold snap').click()
   const results=[]
   for(const [width,height] of [[1440,970],[390,844]]){
     await page.setViewportSize({width,height})
     await page.getByLabel('Network time').press('Home')
     await shot('healthy-'+width)
     await btn('Play').click()
     await page.waitForTimeout(1200)
     const data=await page.evaluate(async()=>{
       const canvas=document.querySelector('canvas')
       const gl=canvas.getContext('webgl2')
       const debug=gl.getExtension('WEBGL_debug_renderer_info')
       const renderer=debug?gl.getParameter(debug.UNMASKED_RENDERER_WEBGL):'unknown'
       const marks=()=>performance.getEntriesByName('site-frame')
       performance.clearMarks()
       const start=performance.now()
       let mutations=0
       const observer=new MutationObserver(()=>mutations++)
       observer.observe(document.querySelector('.site-flow path'),{attributes:true})
       await new Promise(r=>setTimeout(r,10000))
       observer.disconnect()
       const ms=performance.now()-start
       const frames=marks().length
       return {ms,renderer,frames,renderFPS:frames*1000/ms,meanFrameMs:ms/frames,overlayUpdatesPerSec:mutations*1000/ms,
          jsHeapMiB:performance.memory?.usedJSHeapSize/1048576,buffer:[canvas.width,canvas.height],...JSON.parse(canvas.dataset.stats)}
     })
     console.log(width,data)
     results.push({width,height,browser:browser.version(),...data})
     await btn('Pause').click()
   }
   await writeFile(out+'/benchmark.json',JSON.stringify(results,null,2))
 }
 if(errors.length)throw Error(errors.join(' '))
}finally{await browser.close()}
