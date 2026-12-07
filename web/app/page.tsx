import { Board } from "@/components/Board";
import { getSnapshot } from "@/lib/data";

export default function Home() {
  const snap = getSnapshot();
  const { stats } = snap;
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Problems worth building for</span>
        <h1 className="page-title">{snap.site.tagline}</h1>
        <p className="page-lede">
          Every day the radar reads investors, AI labs, big-tech engineering blogs, African tech press, regulators and real user
          complaints, then groups what it finds into problems, ranked by an explainable score.
        </p>
      </div>

      <section className="stats" aria-label="Today at a glance">
        <div className="stat"><div className="stat-value">{stats.clusters}</div><div className="stat-label">Problems tracked</div></div>
        <div className="stat"><div className="stat-value">{stats.bridges}</div><div className="stat-label">Global signal × local gap</div></div>
        <div className="stat"><div className="stat-value">{stats.items.toLocaleString()}</div><div className="stat-label">Items read</div></div>
        <div className="stat"><div className="stat-value">{stats.sources_healthy}/{stats.sources_total}</div><div className="stat-label">Sources healthy</div></div>
      </section>

      {snap.clusters.length === 0 ? (
        <div className="empty">
          <h2>The radar is warming up</h2>
          <p>No problems yet. Run <span className="mono">radar run</span> (or <span className="mono">radar demo</span>) to fill this board.</p>
        </div>
      ) : (
        <Board clusters={snap.clusters} generatedAt={snap.generated_at} />
      )}
    </>
  );
}
