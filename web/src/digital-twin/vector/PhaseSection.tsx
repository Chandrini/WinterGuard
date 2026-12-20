import type {SpatialRun,Snapshot} from '../spatial/model'
import {cellPhase} from './section'
import './vector.css'

const cm2=(m2:number)=>Number.isFinite(m2)?(m2*1e4).toFixed(1):'—'
const pct=(x:number)=>Number.isFinite(x)?(x*100).toFixed(1):'—'
// Segment path for the region of a disk (centre 0,0, radius r, SVG y down) between ordinates y0<y1 (y up).
function band(r:number,y0:number,y1:number){
  const lo=Math.max(-r,y0),hi=Math.min(r,y1)
  if(hi<=lo)return ''
  const x=(y:number)=>Math.sqrt(Math.max(0,r*r-y*y))
  const xl=x(lo),xh=x(hi)
  // Bottom chord, right arc up, top chord, left arc down. Arcs never exceed a half circle per side.
  return `M${-xl} ${-lo}L${xl} ${-lo}A${r} ${r} 0 0 0 ${xh} ${-hi}L${-xh} ${-hi}A${r} ${r} 0 0 0 ${-xl} ${-lo}Z`
}
/**
 * Live normal cross-section of the selected cell, synchronized with the shared
 * time step and pinned station. Every area is read from the existing frame.
 */
export function PhaseSection({run,frame,index,label}:{run:SpatialRun;frame:Snapshot;index:number;label?:string}){
  const c=run.config,p=cellPhase(run,frame,index),R=c.diameterM/2,s=p.shape
  const scale=80/R,r=(s?Math.sqrt(Math.max(0,R*R-s.wall/Math.PI)):R)
  const flow=frame.flowM3h
  const gas=s&&s.gas>0?(Number.isFinite(flow)?flow===0?'No flow':'Open gas':'Gas · flow unknown'):'No open passage'
  return <figure className="vx-section" data-testid="phase-section" data-status={p.status}>
    <figcaption><b>Cross-section · cell {index+1} / {c.cells}</b>
      <span>{label??c.assetId} · {(run.edge.distance[index]).toFixed(2)} m along pipe · {(frame.elapsedS/60).toFixed(0)} min · SIMULATED</span></figcaption>
    <div className="vx-section-body">
      <svg viewBox="-100 -100 200 200" role="img" aria-label={'Phase cross-section, status '+p.status}>
        <circle r={(c.outerM/2)*scale} className="vx-wall"/>
        {s?<g transform={`scale(${scale})`}>
          <circle r={R} className="vx-ice"/>
          <circle r={r} className="vx-gas"/>
          <path d={band(r,-r,s.floor)} className="vx-ice"/>
          <path d={band(r,s.floor,s.level)} className="vx-liquid"/>
          {s.liquid>0&&<line x1={-Math.sqrt(Math.max(0,r*r-s.level**2))} x2={Math.sqrt(Math.max(0,r*r-s.level**2))} y1={-s.level} y2={-s.level} className="vx-surface"/>}
        </g>:<g>
          <circle r={R*scale} className={p.status==='unknown'?'vx-unknown':'vx-conflict'}/>
          <text y="6" textAnchor="middle" className="vx-flag-text">{p.status==='unknown'?'Unavailable':'Not drawn'}</text>
        </g>}
      </svg>
      <dl>
        <div><dt><i className="vx-key ice"/>Ice</dt><dd>{cm2(p.iceAreaM2)} cm² · {pct(p.iceAreaM2/p.boreM2)} %</dd></div>
        <div><dt><i className="vx-key liquid"/>Liquid</dt><dd>{cm2(p.liquidAreaM2)} cm² · {pct(p.liquidAreaM2/p.boreM2)} %</dd></div>
        <div><dt><i className="vx-key gas"/>Open gas</dt><dd>{cm2(p.openAreaM2)} cm² · {pct(p.openAreaM2/p.boreM2)} %</dd></div>
        <div><dt>Bore</dt><dd>{cm2(p.boreM2)} cm² · ID {(c.diameterM*1000).toFixed(0)} mm</dd></div>
        <div><dt>Passage</dt><dd>{gas}</dd></div>
      </dl>
    </div>
    {p.status==='conflict'&&<p className="vx-flag" role="status" data-testid="overfill">
      ⚠ Inventory conflict: ice + liquid volume is {pct(p.inventoryRatio)} % of this cell's bore volume (raw solver inventory, unclamped).
      The solver saturates the bore (open area {cm2(p.openAreaM2)} cm²). Physically impossible geometry is not drawn and no passage is shown.</p>}
    {p.status==='unknown'&&<p className="vx-flag muted" role="status">Inputs unavailable for this cell. Nothing is inferred.</p>}
    <small>Areas from simulated mass fields m/(ρ·Δs), Δs {(run.dx*100).toFixed(1)} cm · assumed {c.wallDeposit?'wall':'bottom'} ice · normal section, not to scale with site display</small>
  </figure>
}
