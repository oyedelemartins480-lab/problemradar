"""ProblemRadar command line.

    radar run               full daily pipeline (ingest -> ... -> export -> digest)
    radar ingest            fetch sources only
    radar extract           LLM extraction of new items
    radar cluster           embed + cluster + score
    radar briefs            (re)generate briefs for top clusters
    radar export            write web/public/data/snapshot.json
    radar digest            send the Telegram digest
    radar weekly            draft the public weekly report (reports/)
    radar health            source health table
    radar sources           validate config/sources.yaml
    radar label             label real items for evals
    radar eval              precision/recall for a prompt + model
    radar status ID STAGE   move a problem on your board
    radar demo              offline demo dataset + dashboard data

Add --fake to any LLM stage to run without an API key.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from contextlib import contextmanager

from sqlalchemy import insert, select, update

from . import db
from .config import STAGES, load_sources, load_status, save_status, settings
from .llm import model_for


@contextmanager
def tracked(stage: str):
    start = db.utcnow()
    with db.engine().begin() as conn:
        run_id = conn.execute(insert(db.runs).values(stage=stage, started_at=start)).inserted_primary_key[0]
    box: dict = {}
    ok = False
    try:
        yield box
        ok = True
    finally:
        with db.engine().begin() as conn:
            conn.execute(update(db.runs).where(db.runs.c.id == run_id)
                         .values(finished_at=db.utcnow(), ok=ok, stats=box.get("stats")))


def _llm(args):  # noqa: ANN001, ANN202
    from .llm import get_llm

    return get_llm(fake=args.fake)


def cmd_ingest(args) -> None:  # noqa: ANN001
    from .ingest import ingest

    with tracked("ingest") as box:
        box["stats"] = ingest(only=set(args.only) if args.only else None).as_dict()
    print(json.dumps(box["stats"]))


def cmd_extract(args) -> None:  # noqa: ANN001
    from .extract import extract_pending

    with tracked("extract") as box:
        box["stats"] = extract_pending(_llm(args), limit=args.limit)
    print(json.dumps(box["stats"]))
    if box["stats"].get("fatal"):
        args._fatal = box["stats"]["fatal"]


def cmd_cluster(args) -> None:  # noqa: ANN001
    from .cluster import run_clustering
    from .embed import embed_pending, get_embedder
    from .score import run_scoring

    emb = get_embedder("hash" if args.fake else None)
    with tracked("cluster") as box:
        n = embed_pending(emb)
        box["stats"] = {"embedded": n, **run_clustering(emb), **run_scoring()}
    print(json.dumps(box["stats"]))


def cmd_briefs(args) -> None:  # noqa: ANN001
    from .briefs import generate_briefs

    with tracked("briefs") as box:
        box["stats"] = generate_briefs(_llm(args), top_n=args.top)
    print(json.dumps(box["stats"]))


def cmd_export(args) -> None:  # noqa: ANN001
    from .export import write_snapshot

    print(write_snapshot())


def cmd_digest(args) -> None:  # noqa: ANN001
    from .digest import format_digest, send_telegram
    from .export import build_snapshot

    text = format_digest(build_snapshot(), site_url=os.environ.get("SITE_URL"))
    if args.dry_run:
        print(text)
    else:
        send_telegram(text)


def cmd_weekly(args) -> None:  # noqa: ANN001
    from .digest import weekly_report

    print(weekly_report())


def cmd_run(args) -> None:  # noqa: ANN001
    t0 = time.time()
    for fn in (cmd_ingest, cmd_extract, cmd_cluster, cmd_briefs, cmd_export):
        fn(args)
    if not args.no_digest:
        cmd_digest(args)
    print(f"pipeline finished in {time.time() - t0:.1f}s")
    if getattr(args, "_fatal", None):
        # Fail the run so GitHub shows a red X instead of a misleading green tick.
        sys.exit(f"LLM error, no problems extracted: {args._fatal}")


def cmd_health(args) -> None:  # noqa: ANN001
    from .export import build_snapshot

    rows = build_snapshot()["sources"]
    icon = {"healthy": "OK ", "degraded": "~~ ", "failing": "XX ", "never_run": "-- ", "disabled": "off"}
    for s in rows:
        err = f"  <- {s['last_error'][:70]}" if s["last_error"] else ""
        print(f"{icon[s['state']]} {s['id']:<20} {s['tier']:<18} items={s['items_total']:<5}{err}")
    failing = [s for s in rows if s["state"] == "failing"]
    if failing and args.strict:
        sys.exit(1)


def cmd_sources(args) -> None:  # noqa: ANN001
    srcs = load_sources(include_disabled=True)
    by_tier: dict[str, int] = {}
    for s in srcs:
        by_tier[s.tier] = by_tier.get(s.tier, 0) + 1
    print(f"{len(srcs)} sources valid ({sum(s.verify for s in srcs)} still marked verify)")
    for tier, n in sorted(by_tier.items()):
        print(f"  {tier:<18} {n}")


def cmd_label(args) -> None:  # noqa: ANN001
    from .evals import label_interactive

    label_interactive(n=args.n)


def cmd_eval(args) -> None:  # noqa: ANN001
    from .evals import run_eval

    model = "keyword-baseline" if args.fake else (args.model or model_for("extract"))
    res = run_eval(_llm(args), args.prompt, model, include_synthetic=not args.real_only)
    show = {k: res[k] for k in ("prompt_version", "model", "n", "precision", "recall", "f1", "accuracy",
                                "sector_accuracy", "severity_mae", "cost_usd")}
    print(json.dumps(show, indent=1))
    for err in res["errors"][:10]:
        print(f"  {'FN' if err['expected'] else 'FP'}  {err['title']}")


def cmd_status(args) -> None:  # noqa: ANN001
    statuses = load_status()
    with db.engine().connect() as conn:
        exists = conn.execute(select(db.clusters.c.id).where(db.clusters.c.id == args.cluster_id)).first()
    if not exists:
        print(f"note: {args.cluster_id} is not in your local database; saving anyway (copy ids from the dashboard).")
    statuses[args.cluster_id] = {"stage": args.stage, **({"note": args.note} if args.note else {})}
    save_status(statuses)
    print(f"{args.cluster_id} -> {args.stage}")


def cmd_demo(args) -> None:  # noqa: ANN001
    from .demo import run_demo

    print(run_demo())


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="radar", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, llm=False):  # noqa: ANN001, ANN202
        sp = sub.add_parser(name)
        sp.set_defaults(fn=fn)
        if llm:
            sp.add_argument("--fake", action="store_true", help="no API key: keyword LLM + hash embeddings")
        return sp

    add("ingest", cmd_ingest).add_argument("--only", nargs="*")
    add("extract", cmd_extract, llm=True).add_argument("--limit", type=int, default=300)
    add("cluster", cmd_cluster, llm=True)
    add("briefs", cmd_briefs, llm=True).add_argument("--top", type=int, default=25)
    add("export", cmd_export)
    add("digest", cmd_digest).add_argument("--dry-run", action="store_true")
    add("weekly", cmd_weekly)
    r = add("run", cmd_run, llm=True)
    r.add_argument("--limit", type=int, default=300)
    r.add_argument("--top", type=int, default=25)
    r.add_argument("--only", nargs="*")
    r.add_argument("--no-digest", action="store_true")
    r.add_argument("--dry-run", action="store_true")
    add("health", cmd_health).add_argument("--strict", action="store_true")
    add("sources", cmd_sources)
    add("label", cmd_label).add_argument("-n", type=int, default=20)
    e = add("eval", cmd_eval, llm=True)
    e.add_argument("--prompt", default=settings().get("extract.prompt_version", "v2"))
    e.add_argument("--model")
    e.add_argument("--real-only", action="store_true", help="ignore synthetic seed labels")
    st = add("status", cmd_status)
    st.add_argument("cluster_id")
    st.add_argument("stage", choices=STAGES)
    st.add_argument("--note")
    add("demo", cmd_demo)

    args = p.parse_args(argv)
    if getattr(args, "fake", False):
        settings().raw["_fake"] = True
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("trafilatura", "httpx", "htmldate", "courlan"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    args.fn(args)


if __name__ == "__main__":
    main()
