import {useCallback,useEffect,useRef,useState} from 'react'
export function useTimeline(end:number,snapshotS:number,initial:number){
  const [step,setStep]=useState(initial)
  const [playing,play]=useState(false)
  const [speed,setSpeed]=useState(240)
  const visual=useRef(initial*snapshotS/240)
  const seek=useCallback((i:number)=>{
    play(false)
    const next=Math.min(end,Math.max(0,i))
    visual.current=next*snapshotS/240
    setStep(next)
  },[end,snapshotS])
  useEffect(()=>{
    if(!playing)return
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
  },[playing,end,snapshotS,speed])
  return {step,playing,play,speed,setSpeed,visual,seek}
}
export type Timeline=ReturnType<typeof useTimeline>
