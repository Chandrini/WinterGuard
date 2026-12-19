import {useCallback,useLayoutEffect,useRef,useState} from 'react'
export function useTimeline(end:number,snapshotS:number,initial:number,paused=false,external?:{timestampS:number;playing:boolean;speed:number}){
  const start=external&&Number.isFinite(external.timestampS)?Math.max(0,Math.min(external.timestampS,end*snapshotS)):initial*snapshotS
  const [step,setStep]=useState(Math.floor(start/snapshotS))
  const [playing,play]=useState(!!external?.playing&&start<end*snapshotS)
  const [speed,setSpeed]=useState(external&&external.speed>0&&Number.isFinite(external.speed)?external.speed:240)
  const visual=useRef(start/240)
  const seek=useCallback((i:number)=>{
    play(false)
    const next=Math.min(end,Math.max(0,i))
    visual.current=next*snapshotS/240
    setStep(next)
  },[end,snapshotS])
  const stamp=external?.timestampS,run=external?.playing,rate=external?.speed
  useLayoutEffect(()=>{
    if(stamp===undefined||!Number.isFinite(stamp))return
    const seconds=Math.max(0,Math.min(end*snapshotS,stamp))
    const next=Math.floor(seconds/snapshotS)
    if(next!==Math.floor(visual.current*240/snapshotS)){
      visual.current=seconds/240
      setStep(next)
    }
    play(!!run&&next<end)
    if(rate&&rate>0&&Number.isFinite(rate))setSpeed(rate)
  },[stamp,run,rate,end,snapshotS])
  useLayoutEffect(()=>{
    if(!playing||paused)return
    let prev=performance.now(),handle=0
    function tick(now:number){
      const seconds=Math.min(end*snapshotS,visual.current*240+Math.max(0,now-prev)*speed/1000)
      prev=now
      visual.current=seconds/240
      setStep(Math.floor(seconds/snapshotS))
      if(seconds>=end*snapshotS)play(false)
      else handle=requestAnimationFrame(tick)
    }
    handle=requestAnimationFrame(tick)
    return ()=>cancelAnimationFrame(handle)
  },[playing,end,snapshotS,speed,paused])
  return {step,playing:playing&&!paused,play,speed,setSpeed,visual,seek}
}
export type Timeline=ReturnType<typeof useTimeline>
