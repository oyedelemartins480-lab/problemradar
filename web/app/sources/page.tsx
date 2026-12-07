import type { Metadata } from "next";
import { getSnapshot } from "@/lib/data";
import { REGION_LABEL, timeAgo, TIER_LABEL } from "@/lib/format";

export const metadata: Metadata = { title: "Sources" };

const STATE_LABEL = { healthy: "Healthy", degraded: "Degraded", failing: "Failing", never_run: "Not run yet", disabled: "Off" };

export default function SourcesPage() {
  const snap = getSnapshot();
  const now = new Date(snap.generated_at).getTime();
  const failing = snap.sources.filter((s) => s.state === "failing").length;
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Pipeline health</span>
        <h1 className="page-title">Sources</h1>
        <p className="page-lede">
          {snap.stats.sources_healthy} of {snap.stats.sources_total} sources are healthy.
          {failing > 0 ? ` ${failing} ${failing === 1 ? "is" : "are"} failing: fix the URL or link pattern in config/sources.yaml.` : " Nothing is failing."}
        </p>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Status</th>
              <th scope="col">Tier</th>
              <th scope="col">Region</th>
              <th scope="col" className="num">Items</th>
              <th scope="col">Last success</th>
            </tr>
          </thead>
          <tbody>
            {snap.sources.map((s) => (
              <tr key={s.id}>
                <td>
                  <a href={s.url.startsWith("http") ? s.url : undefined} target="_blank" rel="noopener noreferrer" style={{ fontWeight: 600 }}>{s.name}</a>
                  {s.last_error && <div className="err">{s.last_error}</div>}
                  {s.verify && s.state === "never_run" && <div className="subtle" style={{ fontSize: 12 }}>URL not yet verified</div>}
                </td>
                <td><span className={`state state-${s.state}`}><span className="dot" />{STATE_LABEL[s.state]}</span></td>
                <td>{TIER_LABEL[s.tier] ?? s.tier}</td>
                <td>{REGION_LABEL[s.region] ?? s.region}</td>
                <td className="num">{s.items_total}</td>
                <td className="subtle num">{s.last_ok ? timeAgo(s.last_ok, now) : "never"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
