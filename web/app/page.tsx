import { AuditLog } from "@/components/AuditLog";
import { SeatSummary } from "@/components/SeatSummary";
import { SeatSwingTable } from "@/components/SeatSwingTable";
import { TppTrendChart } from "@/components/TppTrendChart";
import { loadVerifiedData } from "@/lib/data";

export default function HomePage() {
  const state = loadVerifiedData();

  if (state.status === "awaiting_data") {
    return (
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-6 space-y-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-amber-800">Zero Synthetic Data Policy</p>
          <h2 className="mt-1 text-xl font-bold text-stone-950">Awaiting Verified Electoral Data</h2>
          <p className="mt-2 text-sm text-stone-700">
            This dashboard refuses to display placeholder or fabricated numbers. The following verified datasets have
            not yet been generated:
          </p>
        </div>
        <ul className="list-disc pl-5 text-sm font-mono text-stone-800 space-y-1">
          {state.missing.map((file) => (
            <li key={file}>{file}</li>
          ))}
        </ul>
        <div className="rounded-lg border border-amber-200 bg-white p-4 text-xs text-stone-700 space-y-2">
          <p className="font-semibold text-stone-900">To populate verified data:</p>
          <ol className="list-decimal pl-5 space-y-1">
            <li>
              Confirm the official NSWEC 2023 CSV/XLSX URLs and Wikipedia poll index in{" "}
              <code>pipeline/sources.toml</code>.
            </li>
            <li>
              Run <code>python -m pipeline.fetch_baseline</code> to generate <code>data/verified/baseline_2023.json</code>.
            </li>
            <li>
              Run <code>python -m pipeline.scrape_polls</code> to generate <code>data/verified/polls.json</code>.
            </li>
            <li>
              Run <code>python -m pipeline.model</code> and <code>python -m pipeline.validate</code> to produce{" "}
              <code>data/verified/predictions.json</code>.
            </li>
          </ol>
        </div>
      </div>
    );
  }

  if (state.status === "invalid") {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 p-6 space-y-3">
        <h2 className="text-xl font-bold text-red-900">Verified Data Failed Schema Validation</h2>
        <p className="text-sm text-red-800">
          The files in <code>data/verified/</code> did not pass runtime validation. Run{" "}
          <code>python -m pipeline.validate</code> to inspect and resolve the mismatch.
        </p>
        <ul className="list-disc pl-5 text-xs font-mono text-red-900 space-y-1">
          {state.errors.map((err, i) => (
            <li key={i}>{err}</li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className="space-y-12">
      <SeatSummary predictions={state.predictions} />
      <TppTrendChart predictions={state.predictions} polls={state.polls.polls} />
      <SeatSwingTable seats={state.predictions.seats} />
      <AuditLog predictions={state.predictions} polls={state.polls} />
    </div>
  );
}
