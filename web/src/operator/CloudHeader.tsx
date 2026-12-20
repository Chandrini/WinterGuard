import { useEffect, useState } from 'react';
import { currentToken } from '../api/auth';

export type CloudEvent = {
  run:string; synthetic:true; facility:'demo-landfill'; asset:'header'; incident:'case-1';
  owner:'demo-gas-A'; sectors:string[]; initialPa:number; finalPa:number; deltaPa:number;
  seconds:number; ratePaPerS:number; receivedAt:string;
};

function valid(e:CloudEvent) {
  return e?.synthetic === true && e.facility === 'demo-landfill' && e.asset === 'header'
    && e.incident === 'case-1' && e.owner === 'demo-gas-A' && Array.isArray(e.sectors)
    && e.sectors.join(',') === 'A,B' && typeof e.run === 'string' && /^[0-9a-f]{24}$/.test(e.run)
    && e.initialPa === -300 && e.finalPa === -180 && e.deltaPa === e.finalPa - e.initialPa
    && e.seconds === 60 && e.ratePaPerS === e.deltaPa / e.seconds
    && Number.isFinite(Date.parse(e.receivedAt));
}

export default function CloudHeader({operator, inspect}:{operator:string; inspect:(event:CloudEvent)=>void}) {
  const [event,setEvent] = useState<CloudEvent|null>(null);
  const [status,setStatus] = useState('Checking for a paired reading…');
  const token = currentToken();
  const enabled = !!token && ['demo-duty','demo-gas-a','demo-gas-b'].includes(operator.toLowerCase());
  useEffect(() => {
    if (!enabled || !token) return;
    let stopped = false;
    let timer:number;
    let request:AbortController;
    async function refresh(auth:string) {
      request = new AbortController();
      const timeout = window.setTimeout(() => request.abort(), 8000);
      try {
        const response = await fetch('/api/v1/header-replay', {
          headers:{'X-WG-Auth':auth}, cache:'no-store', redirect:'error', signal:request.signal
        });
        if (!response.ok) throw Error();
        const data = await response.json();
        if (data.event !== null && !valid(data.event)) throw Error();
        if (!stopped) {
          setEvent(data.event);
          setStatus('Waiting for the synthetic header alarm');
        }
      } catch {
        if (!stopped) {
          setEvent(null);
          setStatus('Cloud readings unavailable. Local replay remains separate.');
        }
      } finally {
        window.clearTimeout(timeout);
        if (!stopped) timer = window.setTimeout(() => refresh(auth), 10000);
      }
    }
    void refresh(token);
    return () => { stopped = true; window.clearTimeout(timer); request.abort(); };
  }, [enabled,token]);
  if (!enabled) return null;
  return <section className="record" aria-label="AWS header replay" style={{marginBottom:12,overflowWrap:'anywhere'}}>
    <div className="eyebrow">AWS IoT Core · Synthetic replay · Latest EC2 receipt</div>
    {!event ? <p role="status">{status}</p> : <>
      <h2>Header pressure change · {event.incident}</h2>
      <p>{event.initialPa} → {event.finalPa} Pa gauge · +{event.deltaPa} Pa in {event.seconds} s · {event.ratePaPerS} Pa/s</p>
      <p>Lead {event.owner} · Sectors {event.sectors.join(', ')} · Human review required</p>
      <p className="mono">Run {event.run} · Received {new Date(event.receivedAt).toISOString()}</p>
      <button className="case-simulation" onClick={() => inspect(event)}>Inspect cloud event in twin</button>
    </>}
  </section>;
}
