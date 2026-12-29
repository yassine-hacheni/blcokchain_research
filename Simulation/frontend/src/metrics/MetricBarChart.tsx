import {
  Bar,
  BarChart,
  CartesianGrid,
  ErrorBar,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { fmtInt, fmtNum } from '../utils';

export interface BarDatum {
  /** Short label shown on the X axis. */
  name: string;
  /** Full backend group label shown in the tooltip. */
  full: string;
  /** Mean value (null entries should be filtered out before rendering). */
  mean: number;
  std: number;
  n: number;
  median: number | null;
  p95: number | null;
}

interface TooltipProps {
  active?: boolean;
  payload?: Array<{ payload?: BarDatum }>;
}

function BarTooltip({ active, payload }: TooltipProps) {
  if (!active || !payload || !payload.length) return null;
  const d = payload[0]?.payload;
  if (!d) return null;
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-title">{d.full}</div>
      <div>
        mean: <strong>{fmtNum(d.mean, 4)}</strong>
        {d.std ? ` ± ${fmtNum(d.std, 4)}` : ''}
      </div>
      {d.median !== null && d.median !== undefined && <div>median: {fmtNum(d.median, 4)}</div>}
      {d.p95 !== null && d.p95 !== undefined && <div>p95: {fmtNum(d.p95, 4)}</div>}
      <div>n = {fmtInt(d.n)} run(s)</div>
    </div>
  );
}

function shortTick(v: string): string {
  const s = String(v ?? '');
  return s.length > 18 ? `${s.slice(0, 16)}…` : s;
}

export function MetricBarChart({
  data,
  color = '#2563eb',
  height = 270,
  unit,
}: {
  data: BarDatum[];
  color?: string;
  height?: number;
  unit?: string;
}) {
  const angled = data.length > 5 || data.some((d) => d.name.length > 10);
  return (
    <div className="metric-chart" style={{ width: '100%', height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 12, right: 16, left: 0, bottom: angled ? 46 : 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#e5eaf1" vertical={false} />
          <XAxis
            dataKey="name"
            interval={0}
            tick={{ fontSize: 10, fill: '#475569' }}
            tickFormatter={shortTick}
            angle={angled ? -32 : 0}
            textAnchor={angled ? 'end' : 'middle'}
            height={angled ? 64 : 30}
            tickLine={false}
          />
          <YAxis
            tick={{ fontSize: 11, fill: '#64748b' }}
            tickFormatter={(v) => fmtNum(v, Math.abs(Number(v)) < 10 && Number(v) !== 0 ? 2 : 0)}
            width={58}
            tickLine={false}
            label={
              unit
                ? { value: unit, angle: -90, position: 'insideLeft', style: { fontSize: 10, fill: '#64748b' } }
                : undefined
            }
          />
          <Tooltip content={<BarTooltip />} cursor={{ fill: 'rgba(37, 99, 235, 0.06)' }} />
          <Bar dataKey="mean" fill={color} radius={[4, 4, 0, 0]} maxBarSize={48} isAnimationActive={false}>
            <ErrorBar dataKey="std" width={4} strokeWidth={1.2} stroke="#334155" />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
