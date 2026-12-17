import type { Bloc, Party } from "./schema";

export const PARTY_META: Record<Party, { name: string; short: string; badge: string; bar: string; stroke: string }> = {
  ALP: {
    name: "Labor",
    short: "ALP",
    badge: "bg-red-100 text-red-900 border-red-200",
    bar: "bg-red-600",
    stroke: "#dc2626",
  },
  LIB: {
    name: "Liberal",
    short: "LIB",
    badge: "bg-blue-100 text-blue-900 border-blue-200",
    bar: "bg-blue-600",
    stroke: "#2563eb",
  },
  NAT: {
    name: "Nationals",
    short: "NAT",
    badge: "bg-emerald-100 text-emerald-900 border-emerald-200",
    bar: "bg-emerald-700",
    stroke: "#047857",
  },
  COALITION: {
    name: "Coalition",
    short: "L/NP",
    badge: "bg-blue-100 text-blue-900 border-blue-200",
    bar: "bg-blue-700",
    stroke: "#1d4ed8",
  },
  GRN: {
    name: "Greens",
    short: "GRN",
    badge: "bg-green-100 text-green-900 border-green-200",
    bar: "bg-green-600",
    stroke: "#16a34a",
  },
  ONP: {
    name: "One Nation",
    short: "ONP",
    badge: "bg-orange-100 text-orange-900 border-orange-200",
    bar: "bg-orange-500",
    stroke: "#f97316",
  },
  SFF: {
    name: "Shooters, Fishers & Farmers",
    short: "SFF",
    badge: "bg-amber-100 text-amber-900 border-amber-200",
    bar: "bg-amber-700",
    stroke: "#b45309",
  },
  IND: {
    name: "Independent",
    short: "IND",
    badge: "bg-slate-100 text-slate-800 border-slate-300",
    bar: "bg-slate-500",
    stroke: "#64748b",
  },
  OTH: {
    name: "Other",
    short: "OTH",
    badge: "bg-zinc-100 text-zinc-800 border-zinc-300",
    bar: "bg-zinc-400",
    stroke: "#71717a",
  },
};

export const BLOC_META: Record<Bloc, { label: string; bar: string; text: string }> = {
  ALP: { label: "Labor (ALP)", bar: "bg-red-600", text: "text-red-700" },
  COALITION: { label: "Coalition (LIB + NAT)", bar: "bg-blue-700", text: "text-blue-700" },
  OTHERS: { label: "Crossbench (GRN / IND / OTH)", bar: "bg-slate-500", text: "text-slate-700" },
};

export function formatSignedPct(value: number | null): string {
  if (value === null) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(2)}%`;
}
