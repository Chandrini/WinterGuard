// Record actual Chromium compositor frames with their original presentation times.
import {chromium} from '@playwright/test'
import {mkdir,writeFile} from 'node:fs/promises'
import {execFileSync} from 'node:child_process'
import {resolve} from 'node:path'

const dir=resolve(process.env.WG_EVIDENCE_DIR||'test-results/network','recording')
await mkdir(dir,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.WG_CHROMIUM,
  args:process.env.WG_SOFTWARE_GL?['--use-angle=swiftshader','--enable-unsafe-swiftshader']:[]})
try {
  const page=await browser.newPage({viewport:{width:1260,height:1000}})
  page.on("pageerror",e=>console.error(e))
  await page.goto(process.env.WG_URL||'http://127.0.0.1:5173/simulation-lab/landfill')
  const button=name=>page.getByRole('button',{name,exact:true})
  const anchor=page.locator('[data-anchor="branch-a"]')
  await anchor.waitFor()
  await page.getByLabel('Network time').press('Home')
  await page.getByLabel('Cycle playback speed').click()
  await page.waitForTimeout(2000)
  const cdp=await page.context().newCDPSession(page)
  const frames=[]
  cdp.on('Page.screencastFrame',({data,metadata,sessionId})=>{
    cdp.send('Page.screencastFrameAck',{sessionId}).catch(()=>{})
    const file=frames.length+'.jpg'
    frames.push({file,time:metadata.timestamp,write:writeFile(resolve(dir,file),Buffer.from(data,'base64'))})
  })
  await cdp.send('Page.startScreencast',{format:'jpeg',quality:90})
  await page.waitForTimeout(850)
  await button('Play').click()
  const waitMinute=minute=>page.waitForFunction(min=>Number(document.querySelector('[aria-label="Network time"]').value)>=min,minute,{timeout:75000})
  await waitMinute(68)
  await button('Operational risk').click()
  await waitMinute(118)
  await button('Gas flow').click()
  await waitMinute(138)
  await button('Pause').click()
  // Pin the exact intervention boundary even if the browser skipped frames.
  await page.getByLabel('Network time').evaluate(el=>{
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,'180')
    el.dispatchEvent(new Event('input',{bubbles:true}))
  })
  await page.waitForTimeout(1400)
  await anchor.click()
  await page.waitForTimeout(2500)
  await button('Open Detailed Inspection').click()
  await page.locator('.wg-stage canvas').waitFor()
  await page.waitForTimeout(4000)
  await page.getByLabel('Time compression').selectOption('240')
  await button('Play').click()
  await button('Play').waitFor({timeout:65000})
  await page.waitForTimeout(2000)
  await button('← Back to network').click()
  await button('Reset view').click()
  await page.waitForTimeout(3200)
  await cdp.send('Page.stopScreencast')
  await Promise.all(frames.map(f=>f.write))
  const list=frames.map(({file,time},i)=>'file '+file+'\nduration '+(frames[i+1]?frames[i+1].time-time:1)).join('\n')
  await writeFile(resolve(dir,'frames.txt'),list)
  execFileSync('ffmpeg',['-loglevel','error','-y','-f','concat','-i','frames.txt','-vf','fps=24','-pix_fmt','yuv420p','-movflags','+faststart','../network.mp4'],{cwd:dir})
  console.log(frames.length,'frames recorded')
} finally {await browser.close()}
