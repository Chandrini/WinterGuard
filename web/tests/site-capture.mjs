import {chromium} from '@playwright/test'
import {mkdir,writeFile} from 'node:fs/promises'
const output=process.env.WG_EVIDENCE_DIR||'test-results/site'
await mkdir(output,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.WG_CHROMIUM,args:process.env.WG_SOFTWARE_GL?['--use-angle=swiftshader','--enable-unsafe-swiftshader']:[]})
try{
 const p=await browser.newPage({viewport:{width:1440,height:960}})
 p.on('pageerror',e=>console.log(e))
 p.on('console',m=>{if(m.type()==='error')console.log(m.text())})
 await p.goto((process.env.WG_URL||'http://127.0.0.1:5175/simulation-lab/landfill')+'?benchmark=1')
 const shot=async name=>{
   await p.waitForTimeout(1700)
   await p.screenshot({path:output+'/'+name+'.png',fullPage:true})
 }
 await p.locator('.site-tag').first().waitFor({state:'attached',timeout:30000})
 await p.waitForFunction(()=>document.querySelector('.site-tag')?.style.left && !document.body.innerText.includes('Building terrain'))
 await shot('cutaway')
 if(!process.env.QUICK){
   await p.getByRole('button',{name:'Labels'}).click()
   await shot('terrain')
   for(const id of ['blower','lp-01','lt-01']){
     await p.getByRole('combobox').selectOption(id)
     await p.getByText('Focus asset').click()
     await shot(id)
   }
   await p.getByText('Surface',{exact:true}).click()
   await shot('surface')
   await p.getByText('Cutaway',{exact:true}).click()
   const results=[]
   for(const [width,height] of [[1440,960],[390,844]]){
     await p.setViewportSize({width,height})
     await shot('view-'+width)
     const info=await p.evaluate(async()=>{
       const canvas=document.querySelector('canvas')
       const gl=canvas.getContext('webgl2')
       const ext=gl.getExtension('WEBGL_debug_renderer_info')
       const renderer=ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):'unknown'
       const rect=canvas.getBoundingClientRect()
       const event=(type,x)=>canvas.dispatchEvent(new WheelEvent(type,{bubbles:true,deltaY:x,clientX:rect.left+100,clientY:rect.top+100}))
       performance.clearMarks()
       const start=performance.now()
       let count=0
       while(performance.now()-start<6500){
         event('wheel',count++%8<4?-18:18)
         await new Promise(requestAnimationFrame)
       }
       const ms=performance.now()-start,frames=performance.getEntriesByName('site-frame').length
       return {renderer,ms,frames,fps:frames*1000/ms,buffer:[canvas.width,canvas.height]}
     })
     console.log(info)
     results.push({width,height,...info})
   }
   await writeFile(output+'/benchmark.json',JSON.stringify(results,null,2))
 }
}finally{await browser.close()}
