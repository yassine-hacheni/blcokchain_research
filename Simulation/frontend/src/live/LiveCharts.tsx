import { useMemo } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Card } from '../components/Common';
import type { LiveSnapshot, LiveTimeseries } from '../types';
import { CHART_COLORS, fmtNum } from '../utils';

interface Props {
  timeseries: LiveTimeseries | null;
  snapshot: LiveSnapshot | null;
}

const AXIS_STYLE = { fontSize: 11, fill: '#64748b' };
const TOOLTIP_STYLE = { fontSize: 12, borderRadius: 8, border: '1px solid #d7e0ec' };

function ChartEmpty({ text }: { text: string }) {
  return <div className="chart-empty">{text}</div>;
}

export function LiveCharts({ timeseries, snapshot }: Props) {
  const queueData = useMemo(() => {
    const q = timeseries?.queue ?? [];
    if (!q.length) return [{ t: 0, queue: 0 }];
    return q.map(([t, v]) => ({ t, queue: v }));
  }, [timeseries]);

  const throughputData = useMemo(() => {
    const tp = timeseries?.throughput ?? [];
    if (!tp.length) return [{ t: 0, rate: 0 }];
    return tp.map(([t, v]) => ({ t, rate: v }));
  }, [timeseries]);

  const rep = useMemo(() => {
    const series = (timeseries?.reputation ?? [])
      .filter((r) => r && Array.isArray(r.points) && r.points.length > 0)
      .slice(0, 8);
    if (!series.length) return { devices: [] as string[], data: [] as Record<string, any>[] };
    const timeSet = new Set<number>();
    series.forEach((r) => r.points.forEach(([t]) => timeSet.add(t)));
    const times = Array.from(timeSet).sort((a, b) => a - b);
    const maps = series.map((r) => new Map(r.points.map(([t, s]) => [t, s])));
    const data = times.map((t) => {
      const row: Record<string, any> = { t };
      series.forEach((r, i) => {
        const v = maps[i].get(t);
        if (v !== undefined) row[r.device_id] = v;
      });
      return row;
    });
    return { devices: series.map((r) => r.device_id), data };
  }, [timeseries]);

  const capacity = snapshot?.gateway.queue_capacity ?? null;
  const hasQueueData = (timeseries?.queue?.length ?? 0) > 0;
  const hasThroughputData = (timeseries?.throughput?.length ?? 0) > 0;

  return (
    <div className="charts-grid">
      <Card
        title="Queue length over time"
        subtitle="Gateway input queue (records) vs simulated time"
        className="chart-card"
      >
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={210}>
            <AreaChart data={queueData} margin={{ top: 8, right: 14, left: -8, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5eaf1" />
              <XAxis
                dataKey="t"
                type="number"
                domain={[0, 'auto']}
                tick={AXIS_STYLE}
                tickFormatter={(v) => fmtNum(v, 0)}
                tickLine={false}
              />
              <YAxis allowDecimals={false} tick={AXIS_STYLE} tickLine={false} width={44} />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                labelFormatter={(v) => `t = ${fmtNum(v, 2)} s`}
                formatter={(value) => [fmtNum(value, 0), 'queue length']}
              />
              {capacity !== null && capacity > 0 && (
                <ReferenceLine
                  y={capacity}
                  stroke="#dc2626"
                  strokeDasharray="4 4"
                  label={{ value: `capacity ${capacity}`, position: 'insideTopRight', fontSize: 10, fill: '#b91c1c' }}
                />
              )}
              <Area
                type="stepAfter"
                dataKey="queue"
                stroke="#2563eb"
                fill="#bfdbfe"
                fillOpacity={0.45}
                strokeWidth={2}
                isAnimationActive={false}
                dot={false}
              />
            </AreaChart>
          </ResponsiveContainer>
          {!hasQueueData && <ChartEmpty text="0 points yet — queue length is 0" />}
        </div>
      </Card>

      <Card
        title="Throughput"
        subtitle="Accepted records per second (1 s bins)"
        className="chart-card"
      >
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={210}>
            <AreaChart data={throughputData} margin={{ top: 8, right: 14, left: -8, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5eaf1" />
              <XAxis
                dataKey="t"
                type="number"
                domain={[0, 'auto']}
                tick={AXIS_STYLE}
                tickFormatter={(v) => fmtNum(v, 0)}
                tickLine={false}
              />
              <YAxis tick={AXIS_STYLE} tickLine={false} width={44} />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                labelFormatter={(v) => `t = ${fmtNum(v, 2)} s`}
                formatter={(value) => [`${fmtNum(value, 2)} rec/s`, 'throughput']}
              />
              <Area
                type="monotone"
                dataKey="rate"
                stroke="#16a34a"
                fill="#bbf7d0"
                fillOpacity={0.45}
                strokeWidth={2}
                isAnimationActive={false}
                dot={false}
              />
            </AreaChart>
          </ResponsiveContainer>
          {!hasThroughputData && <ChartEmpty text="0 accepted records yet" />}
        </div>
      </Card>

      <Card
        title="Reputation trajectories"
        subtitle="Compromised / revoked devices (S2 / S3)"
        className="chart-card"
      >
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={210}>
            <LineChart data={rep.data} margin={{ top: 8, right: 14, left: -8, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5eaf1" />
              <XAxis
                dataKey="t"
                type="number"
                domain={[0, 'auto']}
                tick={AXIS_STYLE}
                tickFormatter={(v) => fmtNum(v, 0)}
                tickLine={false}
              />
              <YAxis domain={[0, 1]} tick={AXIS_STYLE} tickLine={false} width={44} />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                labelFormatter={(v) => `t = ${fmtNum(v, 2)} s`}
                formatter={(value, name) => [fmtNum(value, 3), String(name)]}
              />
              {rep.devices.map((id, i) => (
                <Line
                  key={id}
                  type="monotone"
                  dataKey={id}
                  name={id}
                  stroke={CHART_COLORS[i % CHART_COLORS.length]}
                  strokeWidth={2}
                  dot={false}
                  connectNulls
                  isAnimationActive={false}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
          {!rep.devices.length && (
            <ChartEmpty text="0 trajectories yet — compromised or revoked devices appear in S2 / S3" />
          )}
        </div>
        {rep.devices.length > 0 && (
          <div className="chart-legend">
            {rep.devices.map((id, i) => (
              <span key={id} className="legend-item">
                <span className="legend-swatch" style={{ background: CHART_COLORS[i % CHART_COLORS.length] }} />
                {id}
              </span>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
