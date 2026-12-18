// Record actual Chromium compositor frames with their original presentation times.
import {chromium} from '@playwright/test'
import {mkdir,writeFile} from 'node:fs/promises'
import {execFileSync} from 'node:child_process'
import {resolve} from 'node:path'

const dir=resolve(process.env.WG_EVIDENCE_DIR||'test-results/spatial','recording')
await mkdir(dir,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.WG_CHROMIUM,
  args:process.env.WG_SOFTWARE_GL?['--use-angle=swiftshader','--enable-unsafe-swiftshader']:[]})
try {
  const page=await browser.newPage({viewport:{width:1100,height:1010}})
  page.on("pageerror",e=>console.error(e))
  await page.goto(process.env.WG_URL||'http://127.0.0.1:5175/simulation-lab/spatial')
  await page.getByTestId('spatial-stage').locator('canvas').waitFor()
  await page.getByRole('button',{name:'Reset',exact:true}).click()
  await page.getByLabel('Time compression').selectOption('480')
  const cdp=await page.context().newCDPSession(page)
  const frames=[]
  cdp.on('Page.screencastFrame',({data,metadata,sessionId})=>{
    cdp.send('Page.screencastFrameAck',{sessionId}).catch(()=>{})
    const file=frames.length+'.jpg'
    frames.push({file,time:metadata.timestamp,write:writeFile(resolve(dir,file),Buffer.from(data,'base64'))})
  })
  await cdp.send('Page.startScreencast',{format:'jpeg',quality:90})
  await page.getByRole('button',{name:'Play',exact:true}).click()
  await page.getByRole('button',{name:'Play',exact:true}).waitFor({timeout:60000})
  await page.waitForTimeout(1000)
  await cdp.send('Page.stopScreencast')
  await Promise.all(frames.map(f=>f.write))
  const list=frames.map(({file,time},i)=>'file '+file+'\nduration '+(frames[i+1]?frames[i+1].time-time:1)).join('\n')
  await writeFile(resolve(dir,'frames.txt'),list)
  execFileSync('ffmpeg',['-loglevel','error','-y','-f','concat','-i','frames.txt','-vf','fps=24','-pix_fmt','yuv420p','-movflags','+faststart','../playback.mp4'],{cwd:dir})
  console.log(frames.length,'frames recorded')
} finally {await browser.close()}
