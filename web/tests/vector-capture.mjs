import {chromium} from '@playwright/test'
import {mkdir} from 'node:fs/promises'
const out=process.env.WG_EVIDENCE_DIR||'test-results/vector'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.WG_CHROMIUM,args:process.env.WG_SOFTWARE_GL==='1'?['--use-angle=swiftshader','--enable-unsafe-swiftshader']:[]})
try{
 const page=await browser.newPage({viewport:{width:1440,height:970}})
 page.on('pageerror',console.error)
 page.on('console',m=>{if(m.type()==='error')console.log(m.text())})
 await page.goto((process.env.WG_URL||'http://127.0.0.1:5173/simulation-lab/landfill')+'?verify=1')
 const shot=async n=>{
   await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
   await page.screenshot({path:out+'/'+n+'.png',fullPage:true})
   console.log(n,await page.locator('canvas').getAttribute('data-roots'))
 }
 const click=name=>page.getByRole('button',{name,exact:true}).click()
 await page.waitForFunction(()=>document.querySelector('canvas')?.dataset.roots?.match(/=vector/g)?.length===7&&document.querySelector('canvas').dataset.roots.includes('spruce-atlas'))
 await click('Labels')
 await shot('two')
 await click('Four-well preview')
 await page.waitForFunction(()=>document.querySelector('canvas')?.dataset.roots?.match(/=vector/g)?.length===9)
 await shot('four')
 await page.setViewportSize({width:390,height:844})
 await shot('four-mobile')
 await click('Return to two wells')
 await shot('two-mobile')
 await page.setViewportSize({width:1440,height:970})
 await click('Surface')
 await shot('surface')
 await click('Cutaway')
 for(const id of ['lp-01','blower','well-b','trap-a','ls-01','lt-01']){
   await page.getByRole('combobox').selectOption(id)
   await click('Focus asset')
   await shot(id)
 }
}finally{await browser.close()}
