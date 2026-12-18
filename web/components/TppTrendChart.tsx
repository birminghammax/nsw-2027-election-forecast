"use client";

import { useState } from "react";
import { formatDateAU } from "@/lib/format";
import { PARTY_META } from "@/lib/parties";
import type { Party, Poll, Predictions } from "@/lib/schema";

interface Props {
  predictions: Predictions;
  polls: Poll[];
}

type ChartMode = "tpp" | "primary";

function toEpoch(iso: string): number {
  return Date.parse(`${iso}T00:00:00Z`);
}

const PRIMARY_SERIES: { party: Party; label: string }[] = [
  { party: "ALP", label: "ALP" },
  { party: "COALITION", label: "L/NP" },
  { party: "ONP", label: "ONP" },
  { party: "GRN", label: "GRN" },
];

export function TppTrendChart({ predictions, polls }: Props) {
  const [mode, setMode] = useState<ChartMode>("tpp");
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

  const allY =
    mode === "tpp"
      ? [
          50,
          swing.baseline_alp_tpp,
          ...trend.flatMap((t) => [t.alp_pct, t.coalition_pct]),
          ...polls.flatMap((p) => [p.tpp_alp, p.tpp_coalition]),
        ]
      : [
          0,
          45,
          ...polls.flatMap((p) =>
            PRIMARY_SERIES.map((s) => p.primary[s.party]).filter((v): v is number => v !== undefined),
          ),
        ];

  const minY = mode === "tpp" ? Math.max(30, Math.floor((Math.min(...allY) - 2) / 5) * 5) : 0;
  const maxY =
    mode === "tpp"
      ? Math.min(70, Math.ceil((Math.max(...allY) + 2) / 5) * 5)
      : Math.min(60, Math.ceil((Math.max(...allY) + 3) / 5) * 5);
  const spanY = Math.max(maxY - minY, 10);

  const x = (iso: string) => pad.left + ((toEpoch(iso) - minT) / spanT) * innerW;
  const y = (pct: number) => pad.top + ((maxY - pct) / spanY) * innerH;

  const linePath = (pts: { date: string; val: number }[]) =>
    pts.map((pt, i) => `${i === 0 ? "M" : "L"}${x(pt.date).toFixed(1)},${y(pt.val).toFixed(1)}`).join(" ");

  const alpLine = linePath(trend.map((t) => ({ date: t.date, val: t.alp_pct })));
  const coalLine = linePath(trend.map((t) => ({ date: t.date, val: t.coalition_pct })));

  const yStep = mode === "tpp" ? 5 : 10;
  const yTicks: number[] = [];
  for (let v = minY; v <= maxY; v += yStep) yTicks.push(v);

  const xTicks =
    trend.length <= 5
      ? trend.map((t) => t.date)
      : [0, 0.25, 0.5, 0.75, 1].map((f) => {
          const d = new Date(minT + f * spanT);
          return d.toISOString().slice(0, 10);
        });

  return (
    <section id="trend" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-stone-500">
            {mode === "tpp" ? "Two-Party-Preferred Polling" : "Primary Vote Polling (incl. One Nation)"}
          </p>
          <h2 className="text-xl font-bold tracking-tight text-stone-950">
            {mode === "tpp" ? "2PP Trend" : "Primary Vote Trend"} ({polls.length} verified polls)
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <div className="inline-flex rounded-md border border-stone-200 bg-white p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setMode("tpp")}
              className={`rounded px-2.5 py-1 font-medium transition-colors ${
                mode === "tpp" ? "bg-stone-900 text-white" : "text-stone-600 hover:text-stone-950"
              }`}
            >
              2PP
            </button>
            <button
              type="button"
              onClick={() => setMode("primary")}
              className={`rounded px-2.5 py-1 font-medium transition-colors ${
                mode === "primary" ? "bg-stone-900 text-white" : "text-stone-600 hover:text-stone-950"
              }`}
            >
              Primary Votes
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs text-stone-600">
            {mode === "tpp" ? (
              <>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-[#dc2626]" /> ALP 2PP
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-[#1d4ed8]" /> Coalition 2PP
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-0.5 w-4 border-t border-dashed border-stone-500" /> 50% line
                </span>
              </>
            ) : (
              PRIMARY_SERIES.map((s) => (
                <span key={s.party} className="inline-flex items-center gap-1.5">
                  <span className={`h-2.5 w-2.5 rounded-full ${PARTY_META[s.party].bar}`} /> {s.label}
                </span>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-stone-200 bg-white p-4 overflow-x-auto">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full min-w-[600px] h-auto"
          role="img"
          aria-label={
            mode === "tpp"
              ? "Two-party-preferred polling trend chart showing ALP and Coalition percentages over time"
              : "Primary vote polling chart showing ALP, Coalition, One Nation, and Greens percentages over time"
          }
        >
          {/* Horizontal grid + Y labels */}
          {yTicks.map((tick) => {
            const py = y(tick);
            const isFifty = mode === "tpp" && tick === 50;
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

          {mode === "tpp" ? (
            <>
              {polls.map((poll) => (
                <g key={poll.poll_id}>
                  <circle cx={x(poll.fieldwork_end)} cy={y(poll.tpp_alp)} r={3.5} fill={PARTY_META.ALP.stroke} fillOpacity={0.35}>
                    <title>{`${poll.pollster} (${formatDateAU(poll.fieldwork_end)}, n=${poll.sample_size}): ALP ${poll.tpp_alp}%`}</title>
                  </circle>
                  <circle cx={x(poll.fieldwork_end)} cy={y(poll.tpp_coalition)} r={3.5} fill={PARTY_META.COALITION.stroke} fillOpacity={0.35}>
                    <title>{`${poll.pollster} (${formatDateAU(poll.fieldwork_end)}, n=${poll.sample_size}): Coalition ${poll.tpp_coalition}%`}</title>
                  </circle>
                </g>
              ))}
              <path d={alpLine} fill="none" stroke={PARTY_META.ALP.stroke} strokeWidth={2.5} strokeLinejoin="round" />
              <path d={coalLine} fill="none" stroke={PARTY_META.COALITION.stroke} strokeWidth={2.5} strokeLinejoin="round" />
            </>
          ) : (
            <>
              {PRIMARY_SERIES.map(({ party, label }) => {
                const pts = polls
                  .filter((p) => p.primary[party] !== undefined)
                  .map((p) => ({ date: p.fieldwork_end, val: p.primary[party] as number, poll: p }));
                const stroke = PARTY_META[party].stroke;
                return (
                  <g key={party}>
                    <path
                      d={linePath(pts.map((pt) => ({ date: pt.date, val: pt.val })))}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={2.25}
                      strokeLinejoin="round"
                    />
                    {pts.map((pt) => (
                      <circle key={`${party}-${pt.poll.poll_id}`} cx={x(pt.date)} cy={y(pt.val)} r={3.5} fill={stroke} fillOpacity={0.8}>
                        <title>{`${pt.poll.pollster} (${formatDateAU(pt.date)}, n=${pt.poll.sample_size}): ${label} ${pt.val}%`}</title>
                      </circle>
                    ))}
                  </g>
                );
              })}
            </>
          )}
        </svg>
      </div>
    </section>
  );
}
