import { useEffect, useMemo, useRef } from 'react';
import { LineChart } from 'echarts/charts';
import { GridComponent, MarkLineComponent, TooltipComponent } from 'echarts/components';
import { init, use, type EChartsCoreOption } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { clock, type PipeFrame } from './scenario';

use([LineChart, GridComponent, MarkLineComponent, TooltipComponent, CanvasRenderer]);

interface Series {
  name: string;
  color: string;
  values: [number, number | null][];
}

function Chart({ name, unit, series, time }: { name: string; unit: string; series: Series[]; time: number }) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<ReturnType<typeof init> | null>(null);

  useEffect(() => {
    if (!host.current) return;
    const instance = init(host.current);
    chart.current = instance;
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(host.current);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const option: EChartsCoreOption = {
      animation: false,
      textStyle: { fontFamily: 'system-ui, sans-serif' },
      grid: { left: 42, right: 19, top: 13, bottom: 24 },
      xAxis: {
        type: 'value', min: 0, max: 120, interval: 30,
        axisLabel: { formatter: clock, color: '#a5b6c7', fontSize: 10 },
        axisLine: { lineStyle: { color: '#4c6073' } },
        axisTick: { show: false }, splitLine: { show: true, lineStyle: { color: '#2b3b4c' } },
      },
      yAxis: {
        type: 'value', min: name === 'Gas flow' ? 0 : undefined, splitNumber: 4,
        axisLabel: { color: '#a5b6c7', fontSize: 10 },
        splitLine: { lineStyle: { color: '#2b3b4c' } },
      },
      tooltip: { trigger: 'axis', valueFormatter: (value: unknown) => value === null ? 'Unavailable' : `${value} ${unit}` },
      series: series.map((line) => ({
        type: 'line', name: line.name, data: line.values, connectNulls: false,
        showSymbol: false, lineStyle: { color: line.color, width: 2 },
        itemStyle: { color: line.color },
        areaStyle: { color: line.color, opacity: .075 },
      })),
    };
    chart.current?.setOption(option, true);
  }, [name, unit, series]);

  useEffect(() => {
    chart.current?.setOption({ series: [{ markLine: {
      animation: false, silent: true, symbol: 'none', label: { show: false },
      lineStyle: { color: '#c8d6e2', opacity: .65, type: 'dashed' },
      data: [{ xAxis: time }],
    } }] });
  }, [time, series]);

  return <section className="wg-chart" aria-label={`${name} chart`}>
    <header><h3>{name} <span>({unit})</span></h3>
      {series.length > 1 && <div className="wg-chart-key">
        {series.map(({ name, color }) => <span key={name}><i style={{ background: color }} />{name}</span>)}
      </div>}
    </header>
    <div ref={host} className="wg-chart-plot" />
  </section>;
}

export function Analytics({ frames, time }: { frames: readonly PipeFrame[]; time: number }) {
  const [flow, thermal, liquid] = useMemo(() => [
    [{ name: 'Actual dry flow', color: '#56b9ff', values: frames.map(({ elapsedS, observation }): [number, number | null] =>
      [elapsedS, observation.dry_flow_actual_m3h]) }],
    [{ name: 'Pipe wall', color: '#58d9df', values: frames.map(({ elapsedS, observation }): [number, number | null] =>
      [elapsedS, observation.wall_c]) }],
    [{ name: 'Low-point depth', color: '#80bdf3', values: frames.map(({ elapsedS, observation }): [number, number | null] =>
      [elapsedS, observation.pool_depth_m === null ? null : observation.pool_depth_m * 1000]) }],
  ], [frames]);

  return <div className="wg-analytics">
    <Chart name="Gas flow" unit="m³/h" series={flow} time={time} />
    <Chart name="Pipe wall temperature" unit="°C" series={thermal} time={time} />
    <Chart name="Condensate depth" unit="mm" series={liquid} time={time} />
  </div>;
}
