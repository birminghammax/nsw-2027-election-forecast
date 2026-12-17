import { formatDateAU } from "@/lib/format";
import type { Poll, Predictions } from "@/lib/schema";

interface Props {
  predictions: Predictions;
  polls: Poll[];
}

function toEpoch(iso: string): number {
  return Date.parse(`${iso}T00:00:00Z`);
}

export function TppTrendChart({ predictions, polls }: Props) {
  const { trend, swing } = predictions;

  const width = 820;
  const height = 300;
  const pad = { top: 20, right: 24, bottom: 38, left: 48 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;

  const allDates = [...trend.map((t) => toEpoch(t.date)), ...polls.map((p) => toEpoch(p.fieldwork_end))];
  const minT = Math.min(...allDates);
  const maxT = Math.max(...allDates);
  const spanT = Math.max(maxT - minT, 86_400_000);

  const allY = [
    50,
    swing.baseline_alp_tpp,
    ...trend.flatMap((t) => [t.alp_pct, t.coalition_pct]),
    ...polls.flatMap((p) => [p.tpp_alp, p.tpp_coalition]),
  ];
  const minY = Math.max(30, Math.floor((Math.min(...allY) - 2) / 5) * 5);
  const maxY = Math.min(70, Math.ceil((Math.max(...allY) + 2) / 5) * 5);
  const spanY = Math.max(maxY - minY, 10);

  const x = (iso: string) => pad.left + ((toEpoch(iso) - minT) / spanT) * innerW;
  const y = (pct: number) => pad.top + ((maxY - pct) / spanY) * innerH;

  const linePath = (pts: { date: string; val: number }[]) =>
    pts.map((pt, i) => `${i === 0 ? "M" : "L"}${x(pt.date).toFixed(1)},${y(pt.val).toFixed(1)}`).join(" ");

  const alpLine = linePath(trend.map((t) => ({ date: t.date, val: t.alp_pct })));
  const coalLine = linePath(trend.map((t) => ({ date: t.date, val: t.coalition_pct })));

  const yTicks: number[] = [];
  for (let v = minY; v <= maxY; v += 5) yTicks.push(v);

  const xTicks =
    trend.length <= 5
      ? trend.map((t) => t.date)
      : [0, 0.25, 0.5, 0.75, 1].map((f) => {
          const d = new Date(minT + f * spanT);
          return d.toISOString().slice(0, 10);
        });

  return (
    <section id="trend" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-stone-500">
            Two-Party-Preferred Polling
          </p>
          <h2 className="text-xl font-bold tracking-tight text-stone-950">2PP Trend ({polls.length} verified polls)</h2>
        </div>
        <div className="flex items-center gap-4 text-xs text-stone-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-red-600" /> ALP 2PP
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-blue-700" /> Coalition 2PP
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 border-t border-dashed border-stone-500" /> 50% line
          </span>
        </div>
      </div>

      <div className="rounded-xl border border-stone-200 bg-white p-4 overflow-x-auto">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full min-w-[600px] h-auto"
          role="img"
          aria-label="Two-party-preferred polling trend chart showing ALP and Coalition percentages over time"
        >
          {/* Horizontal grid + Y labels */}
          {yTicks.map((tick) => {
            const py = y(tick);
            const isFifty = tick === 50;
            return (
              <g key={tick}>
                <line
                  x1={pad.left}
                  x2={width - pad.right}
                  y1={py}
                  y2={py}
                  stroke={isFifty ? "#57534e" : "#e7e5e4"}
                  strokeWidth={isFifty ? 1.25 : 1}
                  strokeDasharray={isFifty ? "4 4" : undefined}
                />
                <text x={pad.left - 8} y={py + 4} textAnchor="end" className="fill-stone-500 text-[11px]">
                  {tick}%
                </text>
              </g>
            );
          })}

          {/* X labels */}
          {xTicks.map((iso, idx) => (
            <text
              key={`${iso}-${idx}`}
              x={x(iso)}
              y={height - 10}
              textAnchor="middle"
              className="fill-stone-500 text-[11px]"
            >
              {formatDateAU(iso)}
            </text>
          ))}

          {/* Individual verified polls */}
          {polls.map((poll) => (
            <g key={poll.poll_id}>
              <circle cx={x(poll.fieldwork_end)} cy={y(poll.tpp_alp)} r={3.5} fill="#dc2626" fillOpacity={0.35}>
                <title>{`${poll.pollster} (${formatDateAU(poll.fieldwork_end)}, n=${poll.sample_size}): ALP ${poll.tpp_alp}%`}</title>
              </circle>
              <circle cx={x(poll.fieldwork_end)} cy={y(poll.tpp_coalition)} r={3.5} fill="#1d4ed8" fillOpacity={0.35}>
                <title>{`${poll.pollster} (${formatDateAU(poll.fieldwork_end)}, n=${poll.sample_size}): Coalition ${poll.tpp_coalition}%`}</title>
              </circle>
            </g>
          ))}

          {/* Weighted aggregate lines */}
          <path d={alpLine} fill="none" stroke="#dc2626" strokeWidth={2.5} strokeLinejoin="round" />
          <path d={coalLine} fill="none" stroke="#1d4ed8" strokeWidth={2.5} strokeLinejoin="round" />
        </svg>
      </div>
    </section>
  );
}
