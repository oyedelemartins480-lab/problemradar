import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Delta, Dial, Sparkline, StageTag } from "@/components/Bits";
import { IconArrowLeft, IconExternal } from "@/components/icons";
import { getSnapshot } from "@/lib/data";
import { COMPONENT_LABEL, delta, REGION_LABEL, SECTOR_LABEL, shortDate, TIER_LABEL } from "@/lib/format";

type Params = { params: Promise<{ id: string }> };

export function generateStaticParams() {
  const ids = getSnapshot().clusters.map((c) => ({ id: c.id }));
  return ids.length ? ids : [{ id: "none" }];
}

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { id } = await params;
  const c = getSnapshot().clusters.find((x) => x.id === id);
  return { title: c?.title ?? "Problem", description: c?.brief?.problem ?? c?.statement };
}

export default async function ProblemPage({ params }: Params) {
  const { id } = await params;
  const snap = getSnapshot();
  const c = snap.clusters.find((x) => x.id === id);
  if (!c) notFound();
  const b = c.brief;
  const related = snap.edges
    .filter((e) => e.a === c.id || e.b === c.id)
    .map((e) => ({ sim: e.similarity, cl: snap.clusters.find((x) => x.id === (e.a === c.id ? e.b : e.a)) }))
    .filter((r) => r.cl)
    .sort((a, b2) => b2.sim - a.sim);
  const order = ["severity", "frequency", "trend", "global_signal", "local_gap", "buildability"] as const;

  return (
    <article>
      <Link href="/" className="back"><IconArrowLeft /> All problems</Link>

      <header className="brief-hero">
        <div className="brief-hero-top">
          <Dial score={c.score} size="lg" />
          <div style={{ display: "grid", gap: 8 }}>
            <div className="tags">
              {c.is_bridge && <span className="tag tag-bridge">Global signal × local gap</span>}
              <StageTag stage={c.status} />
              <span className="tag">{SECTOR_LABEL[c.sector] ?? c.sector}</span>
              {c.regions.map((r) => <span key={r} className="tag">{REGION_LABEL[r] ?? r}</span>)}
            </div>
            <div className="card-meta" style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <span>{c.source_count} independent sources · {c.size} mentions · first seen {shortDate(c.first_seen)}</span>
              <Sparkline points={c.history.map((h) => h.score)} width={72} height={22} />
              <Delta value={delta(c.history)} />
            </div>
          </div>
        </div>
        <h1 className="brief-title">{c.title}</h1>
        {b && <p className="page-lede" style={{ fontSize: 18 }}>{b.problem}</p>}
        {c.status_note && <p className="callout">Your note: {c.status_note}</p>}
      </header>

      <div className="brief-grid">
        <div style={{ display: "grid", gap: 16 }}>
          {b ? (
            <section className="panel" aria-labelledby="brief-h">
              <h2 id="brief-h">Problem brief</h2>
              <div className="field"><span className="field-label">Who suffers</span><p className="field-value">{b.who_suffers}</p></div>
              <div className="field"><span className="field-label">Why now</span><p className="field-value">{b.why_now}</p></div>
              <div className="field"><span className="field-label">Global signal</span><p className="field-value">{b.global_signal}</p></div>
              <div className="field"><span className="field-label">Local gap</span><p className="field-value">{b.local_gap}</p></div>
              <div className="field">
                <span className="field-label">4-week MVP</span>
                <p className="mvp">{b.mvp}</p>
              </div>
              <div className="field">
                <span className="field-label">Ask 3 real people first</span>
                <ol className="qlist">{b.validation_questions.map((q) => <li key={q}>{q}</li>)}</ol>
              </div>
              <div className="field">
                <span className="field-label">Why it might not work</span>
                <ul className="rlist">{b.risks.map((r) => <li key={r}>{r}</li>)}</ul>
              </div>
            </section>
          ) : (
            <section className="panel"><h2>Brief not generated yet</h2><p className="muted">{c.statement}</p></section>
          )}

          <section className="panel" aria-labelledby="ev-h">
            <h2 id="ev-h">Evidence ({c.evidence.length})</h2>
            <div className="evidence">
              {c.evidence.map((ev) => (
                <a key={ev.url} href={ev.url} target="_blank" rel="noopener noreferrer" className="ev">
                  <div className="ev-top">
                    <span><span className="ev-src">{ev.source.name}</span> · {TIER_LABEL[ev.source.tier ?? ""] ?? ev.source.tier}</span>
                    <span className="num">{shortDate(ev.date)} <IconExternal /></span>
                  </div>
                  <span className="ev-title">{ev.title}</span>
                  {ev.quote && <blockquote className="ev-quote" style={{ margin: 0 }}>“{ev.quote}”</blockquote>}
                  <span className="subtle" style={{ fontSize: 13 }}>{ev.problem}</span>
                </a>
              ))}
            </div>
          </section>
        </div>

        <aside style={{ display: "grid", gap: 16 }} className="panel-sticky">
          <section className="panel" aria-labelledby="score-h">
            <h2 id="score-h">Why it scores {Math.round(c.score)}</h2>
            <div className="breakdown">
              {order.map((k) => {
                const v = c.breakdown[k];
                if (!v) return null;
                return (
                  <div className="bd-row" key={k}>
                    <div className="bd-head"><b>{COMPONENT_LABEL[k]}</b><span className="num muted">+{v.points.toFixed(1)}</span></div>
                    <div className="bd-bar" role="img" aria-label={`${COMPONENT_LABEL[k]} ${Math.round(v.value * 100)} percent`}>
                      <div className="bd-fill" style={{ width: `${Math.max(2, v.value * 100)}%` }} />
                    </div>
                    <span className="bd-explain">{v.explain}</span>
                  </div>
                );
              })}
            </div>
          </section>

          {related.length > 0 && (
            <section className="panel" aria-labelledby="rel-h">
              <h2 id="rel-h">Related problems</h2>
              <div className="evidence">
                {related.map(({ cl, sim }) => (
                  <Link key={cl!.id} href={`/problem/${cl!.id}/`} className="ev">
                    <span className="ev-title">{cl!.title}</span>
                    <span className="card-meta">Score {Math.round(cl!.score)} · {Math.round(sim * 100)}% similar</span>
                  </Link>
                ))}
              </div>
            </section>
          )}

          <section className="panel">
            <h2>Move it on your board</h2>
            <p className="muted" style={{ fontSize: 14 }}>Run this after you talk to a real user:</p>
            <code className="mono" style={{ background: "var(--surface-2)", padding: 12, borderRadius: 8, wordBreak: "break-all" }}>
              radar status {c.id} validated --note &quot;…&quot;
            </code>
          </section>
        </aside>
      </div>
    </article>
  );
}
