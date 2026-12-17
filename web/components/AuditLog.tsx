import { formatDateAU, formatDateTimeAU } from "@/lib/format";
import type { PollsFile, Predictions } from "@/lib/schema";

interface Props {
  predictions: Predictions;
  polls: PollsFile;
}

function fmtPct(v: number | undefined): string {
  return v !== undefined ? `${v}%` : "—";
}

export function AuditLog({ predictions, polls }: Props) {
  const { provenance, parameters, limitations } = predictions;

  return (
    <section id="audit" className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wider text-stone-500">Provenance &amp; Verification</p>
        <h2 className="text-xl font-bold tracking-tight text-stone-950">Data Sources &amp; Last Verified Run</h2>
      </div>

      {/* Last Verified Run metadata */}
      <div className="rounded-xl border border-stone-200 bg-white p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm">
        <div>
          <div className="text-xs text-stone-500">Last Verified Model Run (UTC)</div>
          <div className="mt-1 font-mono text-xs text-stone-900" title={provenance.generated_at}>
            {formatDateTimeAU(provenance.generated_at)}
          </div>
        </div>
        <div>
          <div className="text-xs text-stone-500">Latest Poll Fieldwork End</div>
          <div className="mt-1 font-mono text-xs text-stone-900" title={predictions.aggregate.as_of}>
            {formatDateAU(predictions.aggregate.as_of)}
          </div>
        </div>
        <div>
          <div className="text-xs text-stone-500">Pipeline Version &amp; Commit</div>
          <div className="mt-1 font-mono text-xs text-stone-900">
            v{provenance.pipeline_version} {provenance.git_commit ? `(${provenance.git_commit.slice(0, 7)})` : ""}
          </div>
        </div>
        <div>
          <div className="text-xs text-stone-500">Model Method &amp; Half-Life</div>
          <div className="mt-1 font-mono text-xs text-stone-900">
            {parameters.swing_method} · {parameters.half_life_days}d half-life · {parameters.lookback_days}d window
          </div>
        </div>
      </div>

      {/* Upstream source snapshots */}
      <div className="rounded-xl border border-stone-200 bg-white overflow-x-auto">
        <div className="border-b border-stone-200 bg-stone-50 px-4 py-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-600">
            Verified Source Snapshots ({provenance.sources.length})
          </h3>
        </div>
        <table className="w-full text-left text-xs border-collapse">
          <thead className="border-b border-stone-200 text-stone-500">
            <tr>
              <th className="px-4 py-2.5">Publisher &amp; Description</th>
              <th className="px-4 py-2.5">Source URL</th>
              <th className="px-4 py-2.5">Retrieved (UTC)</th>
              <th className="px-4 py-2.5">SHA-256 (prefix)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {provenance.sources.map((src) => (
              <tr key={src.source_id}>
                <td className="px-4 py-2.5">
                  <div className="font-medium text-stone-900">{src.publisher}</div>
                  <div className="text-stone-600">{src.description}</div>
                </td>
                <td className="px-4 py-2.5 max-w-xs truncate">
                  <a
                    href={src.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-blue-700 underline hover:text-blue-900"
                  >
                    {src.url}
                  </a>
                </td>
                <td className="px-4 py-2.5 font-mono text-stone-700 whitespace-nowrap" title={src.retrieved_at}>
                  {formatDateTimeAU(src.retrieved_at)}
                </td>
                <td className="px-4 py-2.5 font-mono text-stone-600" title={src.sha256}>
                  {src.sha256.slice(0, 12)}…
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Verified pollster citations */}
      <div className="rounded-xl border border-stone-200 bg-white overflow-x-auto">
        <div className="border-b border-stone-200 bg-stone-50 px-4 py-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-600">
            Verified Poll Citations ({polls.polls.length} unique releases)
          </h3>
        </div>
        <table className="w-full text-left text-xs border-collapse">
          <thead className="border-b border-stone-200 text-stone-500">
            <tr>
              <th className="px-4 py-2.5">Fieldwork</th>
              <th className="px-4 py-2.5">Pollster</th>
              <th className="px-4 py-2.5 text-right">Sample</th>
              <th className="px-4 py-2.5 text-right">ALP</th>
              <th className="px-4 py-2.5 text-right">L/NP</th>
              <th className="px-4 py-2.5 text-right">ONP</th>
              <th className="px-4 py-2.5 text-right">GRN</th>
              <th className="px-4 py-2.5 text-right">ALP 2PP</th>
              <th className="px-4 py-2.5 text-right">L/NP 2PP</th>
              <th className="px-4 py-2.5">Original Citation</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {[...polls.polls].reverse().map((p) => (
              <tr key={p.poll_id}>
                <td className="px-4 py-2 font-mono text-stone-700 whitespace-nowrap">
                  {p.fieldwork_start === p.fieldwork_end
                    ? formatDateAU(p.fieldwork_end)
                    : `${formatDateAU(p.fieldwork_start)} – ${formatDateAU(p.fieldwork_end)}`}
                </td>
                <td className="px-4 py-2 font-medium text-stone-900">{p.pollster}</td>
                <td className="px-4 py-2 text-right tabular-nums text-stone-700">{p.sample_size.toLocaleString()}</td>
                <td className="px-4 py-2 text-right tabular-nums text-stone-700">{fmtPct(p.primary.ALP)}</td>
                <td className="px-4 py-2 text-right tabular-nums text-stone-700">{fmtPct(p.primary.COALITION)}</td>
                <td className="px-4 py-2 text-right tabular-nums text-orange-700 font-medium">{fmtPct(p.primary.ONP)}</td>
                <td className="px-4 py-2 text-right tabular-nums text-green-700">{fmtPct(p.primary.GRN)}</td>
                <td className="px-4 py-2 text-right tabular-nums text-red-700 font-medium">{p.tpp_alp}%</td>
                <td className="px-4 py-2 text-right tabular-nums text-blue-700 font-medium">{p.tpp_coalition}%</td>
                <td className="px-4 py-2 max-w-xs truncate">
                  <a
                    href={p.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-blue-700 underline hover:text-blue-900"
                  >
                    {p.source_url}
                  </a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Explicit methodology limitations */}
      <div className="rounded-xl border border-stone-200 bg-stone-100/70 p-5">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-700">Model Limitations</h3>
        <ul className="mt-2 list-disc pl-5 space-y-1 text-xs text-stone-700">
          {limitations.map((item, idx) => (
            <li key={idx}>{item}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
