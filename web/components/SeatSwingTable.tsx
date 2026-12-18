"use client";

import { useMemo, useState } from "react";
import { PARTY_META } from "@/lib/parties";
import type { Party, SeatProjection } from "@/lib/schema";

type FilterMode = "all" | "changed";
type PartyFilter = "ALL" | "ALP" | "LIB" | "NAT" | "ONP" | "GRN" | "IND";
type SortKey = "district" | "margin_2023_pct" | "projected_margin_pct" | "projected_winner_tcp_pct";

const PARTY_FILTERS: PartyFilter[] = ["ALL", "ALP", "LIB", "NAT", "ONP", "GRN", "IND"];

export function SeatSwingTable({ seats }: { seats: SeatProjection[] }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<FilterMode>("all");
  const [partyFilter, setPartyFilter] = useState<PartyFilter>("ALL");
  const [marginalOnly, setMarginalOnly] = useState(false);
  const [sortKey, setSortKey] = useState<SortKey>("projected_margin_pct");
  const [asc, setAsc] = useState(true);

  const changedCount = useMemo(() => seats.filter((s) => s.projected_change).length, [seats]);
  const marginalCount = useMemo(() => seats.filter((s) => s.projected_margin_pct < 5.0).length, [seats]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return seats
      .filter((s) => {
        if (filter === "changed" && !s.projected_change) return false;
        if (partyFilter !== "ALL" && s.projected_winner !== partyFilter) return false;
        if (marginalOnly && s.projected_margin_pct >= 5.0) return false;
        if (!q) return true;
        return (
          s.district.toLowerCase().includes(q) ||
          s.current_holder_name.toLowerCase().includes(q) ||
          s.projected_winner.toLowerCase().includes(q) ||
          s.projected_tcp_pair.toLowerCase().includes(q) ||
          (s.holder_role?.toLowerCase().includes(q) ?? false) ||
          (s.region?.toLowerCase().includes(q) ?? false)
        );
      })
      .sort((a, b) => {
        const dir = asc ? 1 : -1;
        if (sortKey === "district") return a.district.localeCompare(b.district) * dir;
        return (a[sortKey] - b[sortKey]) * dir;
      });
  }, [seats, query, filter, partyFilter, marginalOnly, sortKey, asc]);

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
          <h2 className="text-xl font-bold tracking-tight text-stone-950">Seat-by-Seat 2CP Projection Table (93 Seats)</h2>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search electorate, MP, matchup..."
            className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm text-stone-900 placeholder:text-stone-400 focus:border-stone-500 focus:outline-none"
          />
          <div className="inline-flex rounded-md border border-stone-200 bg-white p-0.5 text-xs">
            {(
              [
                ["all", `All (${seats.length})`],
                ["changed", `Projected Gains (${changedCount})`],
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
          <button
            type="button"
            onClick={() => setMarginalOnly((prev) => !prev)}
            aria-pressed={marginalOnly}
            className={`rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors ${
              marginalOnly
                ? "border-amber-600 bg-amber-100 text-amber-950"
                : "border-stone-200 bg-white text-stone-700 hover:text-stone-950"
            }`}
          >
            Marginal (&lt;5%) · {marginalCount}
          </button>
        </div>
      </div>

      {/* Party Filter Pill Bar */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-medium text-stone-500 mr-1">Projected Winner:</span>
        {PARTY_FILTERS.map((pf) => {
          const active = partyFilter === pf;
          const count = pf === "ALL" ? seats.length : seats.filter((s) => s.projected_winner === pf).length;
          const meta = pf === "ALL" ? null : PARTY_META[pf as Party];
          return (
            <button
              key={pf}
              type="button"
              onClick={() => setPartyFilter(pf)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors tabular-nums ${
                active
                  ? "border-stone-900 bg-stone-900 text-white"
                  : meta
                    ? `${meta.badge} opacity-85 hover:opacity-100`
                    : "border-stone-200 bg-white text-stone-700 hover:text-stone-950"
              }`}
            >
              <span>{pf === "ALL" ? "All Parties" : meta?.short}</span>
              <span className="font-bold">{count}</span>
            </button>
          );
        })}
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
              <th className="px-4 py-3">Current Holder (Dec 2026)</th>
              <th className="px-4 py-3 text-right">
                <button
                  type="button"
                  onClick={() => toggleSort("margin_2023_pct")}
                  className="font-semibold hover:text-stone-950"
                >
                  Baseline Margin {sortKey === "margin_2023_pct" ? (asc ? "↑" : "↓") : ""}
                </button>
              </th>
              <th className="px-4 py-3">Proj. 2CP Matchup</th>
              <th className="px-4 py-3 text-right">
                <button
                  type="button"
                  onClick={() => toggleSort("projected_winner_tcp_pct")}
                  className="font-semibold hover:text-stone-950"
                >
                  Winner 2CP {sortKey === "projected_winner_tcp_pct" ? (asc ? "↑" : "↓") : ""}
                </button>
              </th>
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
              <th className="px-4 py-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {filtered.map((seat) => {
              const holderMeta = PARTY_META[seat.current_holder_party];
              const winnerMeta = PARTY_META[seat.projected_winner];
              const runnerUpMeta = PARTY_META[seat.projected_runner_up];
              return (
                <tr key={seat.district} className={seat.projected_change ? "bg-amber-50/60" : "hover:bg-stone-50"}>
                  <td className="px-4 py-2.5 font-medium text-stone-950">
                    <div>{seat.district}</div>
                    {seat.region && <div className="text-xs text-stone-500">{seat.region}</div>}
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`inline-block rounded border px-1.5 py-0.5 text-xs font-semibold ${holderMeta.badge}`}>
                      {holderMeta.short}
                    </span>{" "}
                    <span className="text-stone-800">{seat.current_holder_name}</span>
                    {seat.holder_role && (
                      <span className="ml-1.5 inline-block rounded bg-stone-200 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-stone-800">
                        {seat.holder_role}
                      </span>
                    )}
                    {seat.holder_change_source && (
                      <a
                        href={seat.holder_change_source}
                        target="_blank"
                        rel="noreferrer"
                        className="ml-1.5 text-xs underline text-stone-500 hover:text-stone-900"
                      >
                        (by-election)
                      </a>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-stone-700">
                    {seat.margin_2023_pct.toFixed(2)}%
                  </td>
                  <td className="px-4 py-2.5 whitespace-nowrap">
                    <span className={`inline-block rounded border px-1.5 py-0.5 text-[11px] font-semibold ${winnerMeta.badge}`}>
                      {winnerMeta.short}
                    </span>
                    <span className="mx-1 text-xs text-stone-400">v</span>
                    <span className={`inline-block rounded border px-1.5 py-0.5 text-[11px] font-medium ${runnerUpMeta.badge}`}>
                      {runnerUpMeta.short}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums text-stone-800">
                    {seat.projected_winner_tcp_pct.toFixed(2)}%
                  </td>
                  <td className="px-4 py-2.5 whitespace-nowrap">
                    <span className={`inline-block rounded border px-1.5 py-0.5 text-xs font-semibold ${winnerMeta.badge}`}>
                      {winnerMeta.name}
                    </span>
                    {seat.projected_change && (
                      <span className="ml-1.5 text-xs font-semibold text-amber-800">GAIN</span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums font-medium text-stone-900">
                    {seat.projected_margin_pct.toFixed(2)}%
                  </td>
                  <td className="px-4 py-2.5 whitespace-nowrap">
                    <span className="inline-block rounded-full border border-stone-200 bg-stone-100 px-2 py-0.5 text-[11px] font-medium text-stone-700">
                      {seat.holder_change_source ? "By-election + 2CP" : "2CP Projected"}
                    </span>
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
