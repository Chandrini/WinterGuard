// 2.3C.2 evidence: physical-profile screenshots, a freezing-to-recovery frame sequence and a
// playback measurement. Run against `node preview-local.mjs` (default http://127.0.0.1:5173).
// Software rendering numbers describe this machine only; they are not hardware performance.
import {chromium} from '@playwright/test'
import {mkdir,writeFile} from 'node:fs/promises'
const out=process.env.WG_EVIDENCE_DIR||'test-results/profile'
const base=process.env.WG_URL||'http://127.0.0.1:5173'
const record=process.env.WG_RECORD!=='0'
await mkdir(out+'/frames',{recursive:true})
const browser=await chromium.launch({executablePath:process.env.WG_CHROMIUM,
  args:process.env.WG_SOFTWARE_GL==='1'?['--use-angle=swiftshader','--enable-unsafe-swiftshader']:[]})
const report={browser:browser.version(),captures:[],measurements:[]}
const settle=page=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
async function open(page,query='?verify=1&pipe=profile'){
  await page.goto(base+'/simulation-lab/landfill'+query)
  await page.getByRole('button',{name:'False recovery detection'}).click()
  await page.getByRole('button',{name:'Open Detailed Inspection'}).click()
  await page.getByTestId('profile-stage').waitFor({timeout:60000})
  await page.waitForFunction(()=>document.querySelector('[data-testid=profile-stage]')?.dataset.flanges==='2',null,{timeout:30000}).catch(()=>{})
}
async function seek(page,step){
  await page.getByRole('slider',{name:'Physical time'}).fill(String(step))
  await page.waitForFunction(s=>{
    const d=document.querySelector('[data-testid=profile-stage]')
    return d?d.dataset.step===String(s):document.querySelector('input[aria-label="Physical time"]')?.value===String(s)
  },step)
  await settle(page)
}
async function shot(page,name,full=false){
  await settle(page)
  const stage=page.getByTestId(full?'spatial-stage':'profile-stage')
  await stage.scrollIntoViewIfNeeded()
  await (full?page:stage).screenshot({path:`${out}/${name}.png`,...(full?{fullPage:false}:{})})
  const d=await page.getByTestId('profile-stage').evaluate(e=>({...e.dataset})).catch(()=>({}))
  report.captures.push({name,...d})
  console.log(name,JSON.stringify(d))
}
async function measure(page,label,seconds=10){
  await seek(page,0)
  await page.getByRole('combobox',{name:'Time compression'}).selectOption('240')
  await page.getByRole('button',{name:'Play'}).click()
  await page.waitForTimeout(1500)
  const r=await page.evaluate(async ms=>{
    const t=[];let live=true
    const tick=now=>{t.push(now);if(live)requestAnimationFrame(tick)}
    requestAnimationFrame(tick)
    const heap0=performance.memory?.usedJSHeapSize
    await new Promise(done=>setTimeout(done,ms))
    live=false
    const d=t.slice(1).map((x,i)=>x-t[i]).sort((a,b)=>a-b)
    const pct=p=>d[Math.min(d.length-1,Math.floor(p*d.length))]
    return {frames:t.length,fps:t.length/(ms/1000),p50:pct(.5),p95:pct(.95),heapMiB:(performance.memory?.usedJSHeapSize??heap0)/1048576}
  },seconds*1000)
  await page.getByRole('button',{name:'Pause'}).click().catch(()=>{})
  const stats=await page.getByTestId('profile-stage').evaluate(e=>({calls:+e.dataset.calls,triangles:+e.dataset.triangles})).catch(()=>({}))
  const renderer=await page.evaluate(()=>{
    const gl=document.createElement('canvas').getContext('webgl2'),ext=gl?.getExtension('WEBGL_debug_renderer_info')
    return ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):'unknown'
  })
  const entry={label,seconds,viewport:page.viewportSize(),renderer,...r,...stats}
  report.measurements.push(entry)
  console.log('measure',JSON.stringify(entry))
}
try{
  const page=await browser.newPage({viewport:{width:1440,height:970}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  if(process.env.WG_MEASURE_ONLY!=='1'){
  await open(page)
  await page.getByRole('slider',{name:'Station'}).fill('60')
  for(const [step,name] of [[0,'01-min000-dry'],[60,'02-min060-pooling'],[150,'03-min150-freezing'],[180,'04-min180-peak-ice'],
    [210,'05-min210-heating'],[240,'06-min240-residual-ice']]){await seek(page,step);await shot(page,name)}
  await seek(page,180)
  await page.getByRole('combobox',{name:'Spatial field'}).selectOption('wallC');await shot(page,'07-min180-wall-temperature')
  await page.getByRole('combobox',{name:'Spatial field'}).selectOption('pressurePa');await shot(page,'08-min180-pressure-open-gas')
  await page.getByRole('combobox',{name:'Spatial field'}).selectOption('flow')
  await page.getByRole('button',{name:'Whole profile'}).click();await shot(page,'09-whole-profile')
  await page.getByRole('slider',{name:'Station'}).fill('27');await shot(page,'10-service-flange-seat')
  await page.getByRole('combobox',{name:'Spatial view'}).selectOption('cutaway');await settle(page);await shot(page,'11-switch-back-straightened-window',true)
  await page.getByRole('combobox',{name:'Spatial view'}).selectOption('profile')
  for(const name of ['Reverse','Stopped','Missing data','Sealed']){
    await page.getByRole('button',{name:'← Back to network'}).click()
    await page.getByRole('button',{name,exact:true}).click()
    await page.getByRole('button',{name:'Open Detailed Inspection'}).click()
    await page.getByTestId('profile-stage').waitFor()
    await page.getByRole('slider',{name:'Station'}).fill('60')
    await seek(page,150)
    await shot(page,'12-'+name.toLowerCase().replace(/ /g,'-'))
  }
  await page.getByRole('button',{name:'← Back to network'}).click()
  await page.getByRole('button',{name:'Cold snap',exact:true}).click()
  // Severe restriction lives in the standalone spatial lab; the profile view is the same component.
  await page.goto(base+'/simulation-lab/spatial?pipe=profile')
  await page.locator('.spatial[data-solved=true]').waitFor({timeout:60000})
  await page.getByLabel('Spatial scenario').selectOption('Severe restriction')
  await page.locator('.spatial[data-solved=true]').waitFor({timeout:60000})
  await page.getByRole('slider',{name:'Station'}).fill('60')
  await seek(page,180)
  await shot(page,'13-severe-min180-conflict-flag')
  // Mobile layout.
  await open(page)
  await page.setViewportSize({width:390,height:844})
  await page.getByRole('slider',{name:'Station'}).fill('60')
  await seek(page,180)
  await shot(page,'14-mobile-390')
  await page.setViewportSize({width:1440,height:970})
  // Freezing-to-recovery sequence: one frame per 4 snapshots, minute 0 → 240.
  if(record){
    await open(page)
    await page.getByRole('slider',{name:'Station'}).fill('60')
    let n=0
    for(let step=0;step<=240;step+=4){
      await seek(page,step)
      await page.getByTestId('profile-stage').screenshot({path:`${out}/frames/${String(n++).padStart(3,'0')}.jpg`,type:'jpeg',quality:82})
    }
    console.log('frames',n)
  }
  }
  // Playback measurement: profile view and the verified straightened window, same machine and viewport.
  await open(page)
  await measure(page,'profile view, playback 240x')
  await page.getByRole('combobox',{name:'Spatial view'}).selectOption('cutaway')
  await measure(page,'straightened window (2.3D default), playback 240x')
  report.errors=errors
}finally{
  await writeFile(out+'/report.json',JSON.stringify(report,null,2))
  await browser.close()
}
