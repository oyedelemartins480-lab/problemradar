"""End-to-end: every stage runs, offline, with the fake LLM and hash embeddings."""
from datetime import timedelta

from radar import db
from radar.briefs import generate_briefs
from radar.cluster import run_clustering
from radar.config import load_sources
from radar.digest import format_digest, weekly_report
from radar.embed import HashEmbedder, embed_pending
from radar.evals import run_eval
from radar.export import build_snapshot
from radar.extract import extract_pending
from radar.ingest import RawItem, store_items
from radar.llm import CachedLLM, FakeLLM
from radar.score import run_scoring

POSTS = [
    ("r-nigeria", "Transfers keep failing", "Bank transfers fail every evening in Lagos and reversal is delayed for days."),
    ("r-lagos", "Transfer failed again", "My bank transfer failed again in Lagos, reversal delayed for days, so frustrating."),
    ("techcabal", "Failed transfers top complaint", "Failed bank transfers and delayed reversal top Lagos complaints."),
    ("yc-rfs", "Requests for startups", "Bank transfers fail and reversal is delayed for days. We want to fund a fix."),
    ("hn-ask", "Flaky tests", "Our developer team is frustrated: flaky CI tests fail and waste hours."),
    ("techcabal", "Startup raises $10M", "A startup raised ten million dollars."),
]


def seed():
    srcs = {s.id: s for s in load_sources(include_disabled=True)}
    now = db.utcnow()
    with db.engine().begin() as conn:
        for n, (sid, title, body) in enumerate(POSTS):
            store_items(conn, srcs[sid], [RawItem(url=f"https://ex.com/{n}", title=title, content=body,
                                                  published_at=now - timedelta(days=n))])


def test_full_pipeline_offline(fresh_db):
    seed()
    llm = CachedLLM(FakeLLM(), budget_usd=5)
    ext = extract_pending(llm)
    assert ext["processed"] == len(POSTS) and ext["problems"] >= 4
    assert extract_pending(llm)["processed"] == 0  # idempotent

    emb = HashEmbedder()
    assert embed_pending(emb) == ext["problems"]
    stats = run_clustering(emb)
    assert stats["clusters"] >= 1
    run_scoring()
    generate_briefs(llm)

    snap = build_snapshot()
    assert snap["clusters"], "expected at least one cluster"
    for c in snap["clusters"]:
        assert 0 <= c["score"] <= 100
        assert set(c["breakdown"]) == {"severity", "frequency", "trend", "global_signal", "local_gap", "buildability"}
        assert c["evidence"] and c["brief"]
    assert any(c["is_bridge"] for c in snap["clusters"]), "YC + Lagos transfer posts should form a bridge"

    text = format_digest(snap, top_n=3)
    assert "ProblemRadar" in text and "1." in text
    assert weekly_report(snap).exists()

    # Re-running clustering keeps ids (board status survives).
    ids_before = {c["id"] for c in snap["clusters"]}
    run_clustering(emb)
    run_scoring()
    assert {c["id"] for c in build_snapshot()["clusters"]} == ids_before


def test_eval_harness_runs_on_seed_labels(fresh_db):
    res = run_eval(CachedLLM(FakeLLM(), budget_usd=5), "v2", "keyword-baseline", save=False)
    assert res["n"] >= 20 and 0 <= res["f1"] <= 1
