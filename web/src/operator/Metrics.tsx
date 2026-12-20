import { useEffect, useRef } from 'react';
import { Activity, ArrowUpRight, Droplets, Gauge, RadioTower, Thermometer, Waves, Wind } from 'lucide-react';
import { init, use } from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { GridComponent, TooltipComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import replay from './replay.json';

use([LineChart, GridComponent, TooltipComponent, SVGRenderer]);
const observation = replay.observation;
const clock = (utc: string) => utc.slice(11, 16);
const sectors = [...new Set(Object.values(replay.registry).flatMap(asset => asset.sectors))].sort();
const incidentAssets = new Set(replay.alerts.map(item => item.asset));
const missing = replay.history.filter(item => item.value === null);
const pump = replay.history.filter(sample => sample.field === 'pump_running').at(-1);

function Dial({ value, label, unit, color }: {
  value: number | null; label: string; unit: string; color: string;
}) {
  return <div className="instrument">
    <svg viewBox="0 0 174 110" aria-hidden="true">
      <path d="M 15 91 A 72 72 0 0 1 159 91" stroke="#35485b" strokeWidth="10" fill="none" />
      {value != null && <path d="M 15 91 A 72 72 0 0 1 159 91" pathLength="1"
        stroke={color} strokeWidth="10" fill="none" strokeDasharray={`${value} 1`} />}
      {Array.from({length:21},(_,i) => <line key={i} x1="87" x2="87" y1="29" y2={i % 5 ? 32 : 36}
        stroke="#92a3b7" transform={`rotate(${i*9-90} 87 91)`} />)}
      <text x="15" y="106">0</text><text x="159" y="106">100</text>
    </svg>
    <b>{value == null ? '—' : `${Number((value * 100).toFixed(1))}${unit}`}</b>
    <span>{label}</span>
  </div>;
}

function PressurePlot({review}: {review:boolean}) {
  const host = useRef<HTMLDivElement>(null);
  const series = [...replay.history, ...(review ? replay.reviewExample.samples : [])]
    .filter(s => s.sensor === 'header-pressure_gauge_pa');
  const latest = series.at(-1)!;
  const value = latest.value;
  const lastChange = latest.delta;
  useEffect(() => {
    if (!host.current) return;
    const chart = init(host.current, undefined, {renderer: 'svg'});
    const end = review ? latest.at : replay.clear;
    const start = Date.parse(series[0].at);
    const minutes = Array.from({length:1+(Date.parse(end)-start)/60000}, (_,i) =>
      new Date(start+i*60000).toISOString().slice(11,16));
    const coordinates = minutes.map(t => series.find(item => clock(item.at) === t)?.value ?? null);
    const labels = { color: '#acbacb', fontFamily: 'IBM Plex Mono', fontSize: 11 };
    chart.setOption({
      animation:false,
      grid:{top:24, bottom:29, left:49, right:27},
      tooltip:{trigger:'axis', confine:true, backgroundColor:'#10202f', borderColor:'#3a516a',
        textStyle:{color:'#fff'}, valueFormatter:(v: number | null) => v == null ? 'Unavailable' : `${v} Pa`},
      xAxis:{type:'category', data:minutes, boundaryGap:false, axisTick:{show:false}, axisLabel:labels,
        splitLine:{show:true,lineStyle:{color:'#2a3948',type:'dashed'}}},
      yAxis:{type:'value', axisLabel:labels, splitNumber:4, splitLine:{lineStyle:{color:'#2a3948'}}},
      series:[{type:'line', name:'Gauge pressure', data:coordinates, connectNulls:false,
        lineStyle:{width:2.5}, symbol:'circle', symbolSize:9, itemStyle:{color:'#69b9ff',borderColor:'#d4ecff'},
        areaStyle:{color:'rgba(69,154,221,0.19)'}}]
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(host.current);
    return () => { observer.disconnect(); chart.dispose(); };
  }, [review]);
  return <section className="pressure-panel">
    <div className="section-head"><h2>Header pressure</h2><small>Pa gauge · UTC</small></div>
    <div className="reading"><strong>{value ?? '—'}</strong> Pa
      {lastChange != null && <small>{lastChange > 0 ? '+' : ''}{lastChange} Pa vs previous sample</small>}
    </div>
    <div ref={host} className="trend" role="img" aria-label={'Gauge pressure: ' + series.map(s =>
      `${clock(s.at)} UTC: ${s.value == null ? 'unavailable' : s.value + ' Pa'}`).join('; ')} />
    <small>Last sample {clock(latest.at)} UTC · Gaps mean no reading.</small>
  </section>;
}

function BranchReadings() {
  const {dry_flow_actual_m3h: flow, methane_dry_fraction: methane, pool_depth_m: depth} = observation;
  const delivery = flow == null || methane == null ? null : Number((flow * methane).toFixed(2));
  const metrics = [
    {icon:Wind, label:'Dry gas flow', value:flow, unit:'m³/h'},
    {icon:Waves, label:'Methane delivery', value:delivery, unit:'m³/h'},
    {icon:Thermometer, label:'Pipe wall', value:observation.wall_c, unit:'°C'},
    {icon:Droplets, label:'Pool depth', value:depth == null ? null : Number((depth*1000).toFixed(2)), unit:'mm'}
  ];
  return <section className="gas-panel">
    <div className="section-head"><h2>Branch A · Gas performance</h2><small>Separate synthetic snapshot</small></div>
    <div className="gas-body">
      <Dial value={methane} unit="%" label="Dry methane" color="#62c9c7" />
      <div className="gas-numbers">{metrics.map(({icon: Icon, label, value, unit}) =>
        <div key={label}><small><Icon size={15}/>{label}</small>
          <strong>{value ?? '—'}</strong> {unit}</div>)}</div>
    </div>
    <small>{observation.run_id} · {observation.observed_at.slice(0,10)} {clock(observation.observed_at)} UTC
      <br/>Actual dry volume · methane delivery calculated from flow and dry fraction.</small>
  </section>;
}

export default function Metrics({review, go, acked}: {review:boolean; go:(tab:number) => void; acked:string[]}) {
  const count = Object.keys(replay.registry).length;
  const acknowledged = replay.alerts.filter(item => acked.includes(item.id)).length;
  return <div className="metrics">
    <div className="kpi-strip">
      <div><span><RadioTower size={16}/>Registered assets</span><strong>{count}</strong><small>{sectors.length} sectors</small></div>
      <button onClick={() => go(3)}><span><Activity size={16}/>Affected assets</span><strong>{incidentAssets.size}</strong>
        <small>With open incidents <ArrowUpRight size={13}/></small></button>
      <button onClick={() => go(2)}><span><Thermometer size={16}/>Missing readings</span><strong>{missing.length}</strong>
        <small>Branch B · pipe wall <ArrowUpRight size={13}/></small></button>
      <div><span><Gauge size={16}/>Trap pump</span><strong>{pump?.value == null ? '—' : pump.value ? 'ON' : 'OFF'}</strong>
        <small>{pump ? `${clock(pump.at)} UTC · reported` : 'Unavailable'}</small></div>
    </div>
    <div className="metrics-row">
      <PressurePlot review={review}/>
      <section className="sector-panel">
        <h2>Incident workload</h2>
        <Dial value={replay.alerts.length ? acknowledged/replay.alerts.length : null}
          unit="%" label="Acknowledged" color="#83bfff" />
        {sectors.map(sector => {
          const cases = replay.alerts.filter(alert => alert.sectors.includes(sector));
          const lead = cases.filter(item => replay.registry[item.asset as keyof typeof replay.registry].lead === sector).length;
          return <div className="bar-row" key={sector}>
            <span>Sector {sector}</span>
            <div className="bar-track" aria-hidden="true">
              <i style={{width:`${100*lead/replay.alerts.length}%`}} />
              <i style={{width:`${100*(cases.length-lead)/replay.alerts.length}%`}} />
            </div><span>{lead} lead · {cases.length-lead} shared</span>
          </div>;
        })}
      </section>
    </div>
    <BranchReadings />
  </div>;
}
