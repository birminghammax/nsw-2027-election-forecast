"use client";

import { useMemo, useState } from "react";
import { PARTY_META, formatSignedPct } from "@/lib/parties";
import type { SeatProjection } from "@/lib/schema";

type FilterMode = "all" | "changed" | "classic" | "retained";
type SortKey = "district" | "margin_2023_pct" | "projected_margin_pct" | "applied_swing_to_alp";

export function SeatSwingTable({ seats }: { seats: SeatProjection[] }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<FilterMode>("all");
  const [sortKey, setSortKey] = useState<SortKey>("margin_2023_pct");
  const [asc, setAsc] = useState(true);

  const changedCount = useMemo(() => seats.filter((s) => s.projected_change).length, [seats]);
  const retainedCount = useMemo(() => seats.filter((s) => s.method === "retained_non_classic").length, [seats]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return seats
      .filter((s) => {
        if (filter === "changed" && !s.projected_change) return false;
        if (filter === "classic" && s.method !== "swing_applied") return false;
        if (filter === "retained" && s.method !== "retained_non_classic") return false;
        if (!q) return true;
        return (
          s.district.toLowerCase().includes(q) ||
          s.current_holder_name.toLowerCase().includes(q) ||
          s.projected_winner.toLowerCase().includes(q) ||
          (s.region?.toLowerCase().includes(q) ?? false)
        );
      })
      .sort((a, b) => {
        const dir = asc ? 1 : -1;
        if (sortKey === "district") return a.district.localeCompare(b.district) * dir;
        const av = a[sortKey] ?? Number.POSITIVE_INFINITY;
        const bv = b[sortKey] ?? Number.POSITIVE_INFINITY;
        return (av - bv) * dir;
      });
  }, [seats, query, filter, sortKey, asc]);

  function toggleSort(key: SortKey) {
    if (sortKey === key) {
      setAsc((prev) => !prev);
    } else {
      setSortKey(key);
      setAsc(true);
    }
  }

  return (
    <section id="electorates" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-stone-500">Electorate Breakdown</p>
          <h2 className="text-xl font-bold tracking-tight text-stone-950">Seat-by-Seat Swing Table (93 Seats)</h2>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search electorate, member, party..."
            className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm text-stone-900 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none"
          />
          <div className="inline-flex rounded-md border border-stone-200 bg-white p-0.5 text-xs">
            {(
              [
                ["all", `All (${seats.length})`],
                ["changed", `Projected Gains (${changedCount})`],
                ["classic", `Swing Modelled (${seats.length - retainedCount})`],
                ["retained", `Retained (${retainedCount})`],
              ] as [FilterMode, string][]
            ).map(([mode, label]) => (
              <button
                key={mode}
                type="button"
                onClick={() => setFilter(mode)}
                className={`rounded px-2.5 py-1 font-medium transition-colors ${
                  filter === mode ? "bg-stone-900 text-white" : "text-stone-600 hover:text-stone-950"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-stone-200 bg-white overflow-x-auto">
        <table className="w-full text-left text-sm border-collapse">
          <thead className="border-b border-stone-200 bg-stone-50 text-xs uppercase tracking-wider text-stone-600">
            <tr>
              <th className="px-4 py-3">
                <button type="button" onClick={() => toggleSort("district")} className="font-semibold hover:text-stone-950">
                  Electorate {sortKey === "district" ? (asc ? "↑" : "↓") : ""}
                </button>
              </th>
              <th className="px-4 py-3">Current Holder</th>
              <th className="px-4 py-3 text-right">
                <button
                  type="button"
                  onClick={() => toggleSort("margin_2023_pct")}
                  className="font-semibold hover:text-stone-950"
                >
                  2023 Margin {sortKey === "margin_2023_pct" ? (asc ? "↑" : "↓") : ""}
                </button>
              </th>
              <th className="px-4 py-3 text-right">
                <button
                  type="button"
                  onClick={() => toggleSort("applied_swing_to_alp")}
                  className="font-semibold hover:text-stone-950"
                >
                  Swing to ALP {sortKey === "applied_swing_to_alp" ? (asc ? "↑" : "↓") : ""}
                </button>
              </th>
              <th className="px-4 py-3 text-right">Proj. ALP 2CP</th>
              <th className="px-4 py-3">Projected Winner</th>
              <th className="px-4 py-3 text-right">
                <button
                  type="button"
                  onClick={() => toggleSort("projected_margin_pct")}
                  className="font-semibold hover:text-stone-950"
                >
                  Proj. Margin {sortKey === "projected_margin_pct" ? (asc ? "↑" : "↓") : ""}
                </button>
              </th>
              <th className="px-4 py-3">Method</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {filtered.map((seat) => {
              const holderMeta = PARTY_META[seat.current_holder_party];
              const winnerMeta = PARTY_META[seat.projected_winner];
              return (
                <tr key={seat.district} className={seat.projected_change ? "bg-amber-50/60" : "hover:bg-stone-50"}>
                  <td className="px-4 py-2.5 font-medium text-stone-950">
                    <div>{seat.district}</div>
                    {seat.region && <div className="text-xs text-stone-500">{seat.region}</div>}
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`inline-block rounded border px-1.5 py-0.5 text-xs font-medium ${holderMeta.badge}`}>
                      {holderMeta.short}
                    </span>{" "}
                    <span className="text-stone-700">{seat.current_holder_name}</span>
                    {seat.holder_change_source && (
                      <a
                        href={seat.holder_change_source}
                        target="_blank"
                        rel="noreferrer"
                        className="ml-1.5 text-xs underline text-stone-500 hover:text-stone-900"
                      >
                        (changed)
                      </a>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-stone-700">
                    {seat.margin_2023_pct.toFixed(2)}%
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-stone-700">
                    {formatSignedPct(seat.applied_swing_to_alp)}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-stone-700">
                    {seat.alp_tcp_projected !== null ? `${seat.alp_tcp_projected.toFixed(2)}%` : "—"}
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`inline-block rounded border px-1.5 py-0.5 text-xs font-semibold ${winnerMeta.badge}`}>
                      {winnerMeta.name}
                    </span>
                    {seat.projected_change && (
                      <span className="ml-1.5 text-xs font-semibold text-amber-800">GAIN</span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums font-medium text-stone-900">
                    {seat.projected_margin_pct !== null ? `${seat.projected_margin_pct.toFixed(2)}%` : "—"}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-stone-500">
                    {seat.method === "swing_applied" ? `${seat.swing_basis} swing` : "retained (non-classic)"}
                  </td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={8} className="px-4 py-8 text-center text-sm text-stone-500">
                  No electorates match your current filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
