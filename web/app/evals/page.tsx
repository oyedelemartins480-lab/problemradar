import type { Metadata } from "next";
import { getSnapshot } from "@/lib/data";
import { pct, shortDate } from "@/lib/format";

export const metadata: Metadata = { title: "Evals" };

export default function EvalsPage() {
  const snap = getSnapshot();
  const runs = [...snap.evals].sort((a, b) => b.run_at.localeCompare(a.run_at));
  const best = [...runs].sort((a, b) => b.f1 - a.f1)[0];
  const tokens = snap.spend.reduce((s, d) => s + d.tokens, 0);
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Quality and cost</span>
        <h1 className="page-title">How good is the extractor?</h1>
        <p className="page-lede">
          Every prompt and model is scored against items labelled by hand. Precision: of the things it called problems, how many really
          were. Recall: of the real problems, how many it caught.
        </p>
      </div>

      {!best ? (
        <div className="empty">
          <h2>No eval runs yet</h2>
          <p>Label real items with <span className="mono">radar label</span>, then run <span className="mono">radar eval</span>.</p>
        </div>
      ) : (
        <>
          {best.labels.synthetic > 0 && (
            <p className="callout" style={{ marginBottom: 16 }}>
              {best.labels.synthetic} of {best.labels.total} labels are synthetic seed examples. Replace them with 200+ real labelled items before
              you quote these numbers anywhere.
            </p>
          )}
          <section className="metric-grid" aria-label={`Best run: ${best.model}, prompt ${best.prompt_version}`}>
            <div className="stat"><div className="stat-value">{pct(best.precision)}</div><div className="stat-label">Precision</div></div>
            <div className="stat"><div className="stat-value">{pct(best.recall)}</div><div className="stat-label">Recall</div></div>
            <div className="stat"><div className="stat-value">{best.f1.toFixed(2)}</div><div className="stat-label">F1</div></div>
            <div className="stat"><div className="stat-value">{best.n}</div><div className="stat-label">Labelled items</div></div>
          </section>

          <section className="section">
            <h2 className="section-title">All runs</h2>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Date</th><th scope="col">Model</th><th scope="col">Prompt</th>
                    <th scope="col" className="num">Precision</th><th scope="col" className="num">Recall</th>
                    <th scope="col" className="num">F1</th><th scope="col" className="num">Sector acc.</th><th scope="col" className="num">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.run_at + r.model + r.prompt_version}>
                      <td style={{ fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}>{shortDate(r.run_at)}</td>
                      <td className="mono">{r.model}</td>
                      <td>{r.prompt_version}</td>
                      <td className="num">{pct(r.precision)}</td>
                      <td className="num">{pct(r.recall)}</td>
                      <td className="num" style={{ fontWeight: 700 }}>{r.f1.toFixed(2)}</td>
                      <td className="num">{r.sector_accuracy === null ? "-" : pct(r.sector_accuracy)}</td>
                      <td className="num">${r.cost_usd.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {best.errors.length > 0 && (
            <section className="section">
              <h2 className="section-title">Where the best run is wrong</h2>
              <div className="table-wrap">
                <table>
                  <thead><tr><th scope="col">Type</th><th scope="col">Item</th></tr></thead>
                  <tbody>
                    {best.errors.map((e) => (
                      <tr key={e.id}>
                        <td><span className={`tag ${e.expected ? "tag-stage-killed" : ""}`}>{e.expected ? "Missed problem" : "False alarm"}</span></td>
                        <td>{e.title}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}

      <section className="section">
        <h2 className="section-title">LLM spend, last 30 days</h2>
        <div className="metric-grid">
          <div className="stat"><div className="stat-value">${snap.stats.spend_30d_usd.toFixed(2)}</div><div className="stat-label">Total cost</div></div>
          <div className="stat"><div className="stat-value">{(tokens / 1000).toFixed(0)}k</div><div className="stat-label">Tokens</div></div>
          <div className="stat"><div className="stat-value">{snap.stats.extractions}</div><div className="stat-label">Items analysed</div></div>
          <div className="stat"><div className="stat-value">{snap.stats.problems}</div><div className="stat-label">Problems found</div></div>
        </div>
      </section>
    </>
  );
}
