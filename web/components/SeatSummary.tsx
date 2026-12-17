import { formatDateAU } from "@/lib/format";
import { BLOC_META, PARTY_META, formatSignedPct } from "@/lib/parties";
import type { Bloc, Party, Predictions } from "@/lib/schema";

const BLOC_ORDER: Bloc[] = ["ALP", "COALITION", "OTHERS"];

export function SeatSummary({ predictions }: { predictions: Predictions }) {
  const { total_seats, majority_threshold, bloc_totals, bloc_ranges, majority, aggregate, swing, seat_totals } =
    predictions;

  const partyBreakdown = (Object.entries(seat_totals) as [Party, number][])
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1]);

  return (
    <section id="seats" className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-stone-500">Projected Seat Count</p>
          <h2 className="text-2xl font-bold tracking-tight text-stone-950">{majority.outcome}</h2>
          <p className="mt-1 text-sm text-stone-600">
            Weighted 2PP as of <time dateTime={aggregate.as_of}>{formatDateAU(aggregate.as_of)}</time>:{" "}
            <strong className="text-red-700">ALP {aggregate.alp_pct.toFixed(2)}%</strong> vs{" "}
            <strong className="text-blue-700">Coalition {aggregate.coalition_pct.toFixed(2)}%</strong>{" "}
            (±{aggregate.standard_error.toFixed(2)}% SE across {aggregate.n_polls} polls; statewide swing to ALP{" "}
            {formatSignedPct(swing.statewide_swing_to_alp)} from {swing.baseline_alp_tpp.toFixed(2)}% baseline).
          </p>
        </div>
        <div className="rounded-lg border border-stone-200 bg-white px-4 py-2 text-right">
          <div className="text-xs text-stone-500">Majority threshold</div>
          <div className="text-lg font-bold tabular-nums text-stone-950">
            {majority_threshold} <span className="text-sm font-normal text-stone-500">of {total_seats} seats</span>
          </div>
        </div>
      </div>

      {/* Stacked majority bar */}
      <div className="rounded-xl border border-stone-200 bg-white p-5 space-y-4">
        <div className="relative pt-5">
          <div
            className="absolute top-0 bottom-0 w-px bg-stone-900 z-10"
            style={{ left: `${(majority_threshold / total_seats) * 100}%` }}
            aria-hidden="true"
          >
            <span className="absolute -top-0.5 -translate-x-1/2 whitespace-nowrap text-[11px] font-semibold text-stone-900">
              {majority_threshold} for majority
            </span>
          </div>
          <div className="flex h-9 w-full overflow-hidden rounded-md bg-stone-100">
            {BLOC_ORDER.map((bloc) => {
              const seats = bloc_totals[bloc];
              if (seats <= 0) return null;
              const width = (seats / total_seats) * 100;
              return (
                <div
                  key={bloc}
                  style={{ width: `${width}%` }}
                  className={`${BLOC_META[bloc].bar} flex items-center justify-center text-xs font-semibold text-white tabular-nums`}
                  title={`${BLOC_META[bloc].label}: ${seats} seats`}
                >
                  {seats >= 6 ? seats : ""}
                </div>
              );
            })}
          </div>
        </div>

        {/* Bloc cards */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {BLOC_ORDER.map((bloc) => {
            const seats = bloc_totals[bloc];
            const range = bloc_ranges[bloc];
            const meta = BLOC_META[bloc];
            return (
              <div key={bloc} className="rounded-lg border border-stone-200 bg-stone-50 p-4">
                <div className="text-xs font-medium text-stone-600">{meta.label}</div>
                <div className={`mt-1 text-3xl font-bold tabular-nums ${meta.text}`}>{seats}</div>
                <div className="mt-1 text-xs text-stone-600 tabular-nums">
                  ±1 SE range: {range.low}–{range.high} seats
                </div>
              </div>
            );
          })}
        </div>

        {/* Party breakdown */}
        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-stone-100">
          <span className="text-xs font-medium text-stone-500 mr-1">By party:</span>
          {partyBreakdown.map(([party, count]) => (
            <span
              key={party}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium tabular-nums ${PARTY_META[party].badge}`}
            >
              <span>{PARTY_META[party].name}</span>
              <span className="font-bold">{count}</span>
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}
