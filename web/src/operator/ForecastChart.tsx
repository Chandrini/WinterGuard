// Plots only the backend's own per-step solver output (runs/{id}.result.series, backend/phase4/twin.py
// physics()). No interpolation, no extrapolation and no t = 0 point: the first point is the first solver step.
import { useEffect, useRef } from 'react';
import { LineChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { init, use, type EChartsCoreOption } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import type { ComponentState } from '../api/client';

use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

export type SeriesPoint = {time_s: number; trial: ComponentState; baseline: ComponentState};

const COLD = '#7cc4ff', BASE = '#c4cfdb', ICE = '#e8f4ff', LIQUID = '#4fa3e0';
const axis = {axisLine: {lineStyle: {color: '#445263'}}, axisLabel: {color: '#acbacb', fontSize: 11},
  splitLine: {lineStyle: {color: '#2b3746'}}, nameTextStyle: {color: '#acbacb', fontSize: 11}};

function Plot({label, option}: {label: string; option: EChartsCoreOption}) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!host.current) return;
    const chart = init(host.current);
    chart.setOption(option);
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(host.current);
    return () => { observer.disconnect(); chart.dispose(); };
  }, [option]);
  return <div ref={host} className="forecast-plot" role="img" aria-label={label}/>;
}

export default function ForecastChart({series}: {series: SeriesPoint[]}) {
  const minutes = (s: SeriesPoint) => s.time_s / 60;
  const line = (name: string, color: string, dashed: boolean, pick: (s: SeriesPoint) => number) => ({
    name, type: 'line', showSymbol: true, symbolSize: 4, animation: false,
    lineStyle: {color, width: 2, type: dashed ? 'dashed' : 'solid'}, itemStyle: {color},
    data: series.map(s => [minutes(s), +pick(s).toFixed(4)])});
  const base = (yName: string) => ({
    animation: false, backgroundColor: 'transparent',
    grid: {left: 52, right: 14, top: 62, bottom: 34},
    legend: {top: 0, left: 8, right: 8, textStyle: {color: '#c4d1de', fontSize: 11}, itemWidth: 18, itemGap: 10},
    tooltip: {trigger: 'axis', valueFormatter: (v: number) => v.toFixed(3)},
    xAxis: {type: 'value', name: 'min', nameLocation: 'end', min: 0, max: minutes(series.at(-1)!), ...axis},
    yAxis: {type: 'value', name: yName, scale: true, ...axis},
  });
  const mass = {...base('kg'), series: [
    line('Ice · cold forcing', ICE, false, s => s.trial.ice_kg),
    line('Liquid · cold forcing', LIQUID, false, s => s.trial.liquid_kg),
    line('Ice · current inputs', ICE, true, s => s.baseline.ice_kg),
    line('Liquid · current inputs', LIQUID, true, s => s.baseline.liquid_kg),
  ]};
  const temperature = {...base('°C'), series: [
    line('Pool · cold forcing', COLD, false, s => s.trial.end_temp_k - 273.15),
    line('Pool · current inputs', BASE, true, s => s.baseline.end_temp_k - 273.15),
  ]};
  const residual = Math.max(...series.flatMap(s => [s.trial.max_mass_residual_kg ?? 0, s.baseline.max_mass_residual_kg ?? 0]));
  const energy = Math.max(...series.flatMap(s => [s.trial.max_energy_residual_j ?? 0, s.baseline.max_energy_residual_j ?? 0]));
  return <figure className="forecast-chart" data-points={series.length}>
    <div className="forecast-plots">
      <Plot label="Ice and liquid mass per solver step, cold forcing against current inputs" option={mass}/>
      <Plot label="Pool temperature per solver step, cold forcing against current inputs" option={temperature}/>
    </div>
    <figcaption>Backend solver steps 1–{series.length} ({series[0].time_s / 60}-min interval), no interpolation.
      Solid = cold forcing, dashed = current inputs. Conservation check: max mass residual {residual.toExponential(1)} kg,
      max energy residual {energy.toExponential(1)} J.
      {series.every(s => Math.abs(s.trial.end_temp_k - 273.15) < 1e-9) && ' Under cold forcing the pool stays at 0 °C while water turns to ice (latent plateau).'}</figcaption>
  </figure>;
}
