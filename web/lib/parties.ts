import type { Bloc, Party } from "./schema";

export const PARTY_META: Record<Party, { name: string; short: string; badge: string; bar: string; stroke: string }> = {
  ALP: {
    name: "Labor",
    short: "ALP",
    badge: "bg-red-100 text-red-900 border-red-300",
    bar: "bg-[#dc2626]",
    stroke: "#dc2626",
  },
  LIB: {
    name: "Liberal",
    short: "LIB",
    badge: "bg-blue-100 text-blue-900 border-blue-300",
    bar: "bg-[#1d4ed8]",
    stroke: "#1d4ed8",
  },
  NAT: {
    name: "Nationals",
    short: "NAT",
    badge: "bg-[#004d40] text-amber-100 border-amber-400",
    bar: "bg-[#004d40] ring-1 ring-inset ring-amber-400/70",
    stroke: "#004d40",
  },
  COALITION: {
    name: "Coalition",
    short: "L/NP",
    badge: "bg-blue-100 text-blue-900 border-blue-300",
    bar: "bg-[#1d4ed8]",
    stroke: "#1d4ed8",
  },
  GRN: {
    name: "Greens",
    short: "GRN",
    badge: "bg-lime-100 text-green-950 border-green-400",
    bar: "bg-[#22c55e]",
    stroke: "#22c55e",
  },
  ONP: {
    name: "One Nation",
    short: "ONP",
    badge: "bg-orange-100 text-orange-950 border-orange-400",
    bar: "bg-[#ea580c]",
    stroke: "#ea580c",
  },
  SFF: {
    name: "Shooters, Fishers & Farmers",
    short: "SFF",
    badge: "bg-amber-100 text-amber-950 border-amber-300",
    bar: "bg-[#b45309]",
    stroke: "#b45309",
  },
  IND: {
    name: "Independent",
    short: "IND",
    badge: "bg-slate-100 text-slate-900 border-slate-300",
    bar: "bg-[#64748b]",
    stroke: "#64748b",
  },
  OTH: {
    name: "Other",
    short: "OTH",
    badge: "bg-zinc-100 text-zinc-900 border-zinc-300",
    bar: "bg-[#71717a]",
    stroke: "#71717a",
  },
};

export const BLOC_META: Record<Bloc, { label: string; bar: string; text: string }> = {
  ALP: { label: "Labor (ALP)", bar: "bg-[#dc2626]", text: "text-red-700" },
  COALITION: { label: "Coalition (LIB + NAT)", bar: "bg-[#1d4ed8]", text: "text-blue-700" },
  OTHERS: { label: "Crossbench (ONP / IND / GRN)", bar: "bg-[#64748b]", text: "text-slate-700" },
};

export function formatSignedPct(value: number | null): string {
  if (value === null) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(2)}%`;
}
