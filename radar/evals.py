"""Evaluation harness: measure how well each prompt/model pair detects real
problems, against items YOU labelled by hand. This is the part that turns
"I used an LLM" into "I measured and improved an LLM system"."""
from __future__ import annotations

import json
import logging
import random
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from . import db
from .config import ROOT, load_sources
from .extract import extract_one
from .llm import CachedLLM

log = logging.getLogger(__name__)
LABELS = ROOT / "evals" / "labels.jsonl"
RESULTS = ROOT / "evals" / "results"


@dataclass
class Example:
    id: str
    title: str
    content: str
    source_name: str
    tier: str
    region: str
    label: bool
    sector: str | None = None
    severity: int | None = None
    synthetic: bool = False


def load_labels(path: Path = LABELS, include_synthetic: bool = True) -> list[Example]:
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        ex = Example(**{k: d.get(k) for k in Example.__dataclass_fields__ if k in d})
        if include_synthetic or not ex.synthetic:
            out.append(ex)
    return out


def metrics(pairs: list[tuple[bool, bool]]) -> dict:
    tp = sum(1 for y, p in pairs if y and p)
    fp = sum(1 for y, p in pairs if not y and p)
    fn = sum(1 for y, p in pairs if y and not p)
    tn = sum(1 for y, p in pairs if not y and not p)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    accuracy = round((tp + tn) / len(pairs), 3) if pairs else 0
    return {"n": len(pairs), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(precision, 3),
            "recall": round(recall, 3), "f1": round(f1, 3), "accuracy": accuracy}


def run_eval(llm: CachedLLM, prompt_version: str, model: str, include_synthetic: bool = True,
             save: bool = True) -> dict:
    examples = load_labels(include_synthetic=include_synthetic)
    if not examples:
        raise SystemExit("No labels yet. Run `radar label` to label real items first.")
    pairs, sector_hits, sector_total, sev_err, errors = [], 0, 0, [], []
    cost = 0.0
    for ex in examples:
        res = extract_one(llm, title=ex.title, content=ex.content, source_name=ex.source_name, tier=ex.tier,
                          region=ex.region, prompt_version=prompt_version, model=model)
        pred = res.extraction
        cost += res.cost_usd
        pairs.append((ex.label, pred.has_problem))
        if ex.label != pred.has_problem:
            errors.append({"id": ex.id, "title": ex.title[:120], "expected": ex.label, "got": pred.has_problem,
                           "statement": pred.problem_statement})
        if ex.label and pred.has_problem and ex.sector:
            sector_total += 1
            sector_hits += int(ex.sector == pred.sector)
        if ex.label and pred.has_problem and ex.severity and pred.severity:
            sev_err.append(abs(ex.severity - pred.severity))
    result = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "prompt_version": prompt_version, "model": model,
        "labels": {"total": len(examples), "synthetic": sum(e.synthetic for e in examples)},
        **metrics(pairs),
        "sector_accuracy": round(sector_hits / sector_total, 3) if sector_total else None,
        "severity_mae": round(sum(sev_err) / len(sev_err), 2) if sev_err else None,
        "cost_usd": round(cost, 5),
        "errors": errors[:40],
    }
    if save:
        RESULTS.mkdir(parents=True, exist_ok=True)
        slug = f"{result['run_at'].replace(':', '').replace('-', '')[:15]}_{prompt_version}_{model.replace('/', '_')}"
        (RESULTS / f"{slug}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def label_interactive(n: int = 20, seed: int | None = None) -> int:
    """Terminal labelling loop: y = real problem, n = not, s = skip, q = quit.
    Samples a mix of items the model said yes/no to, so you label both sides."""
    sources = {s.id: s for s in load_sources(include_disabled=True)}
    done = {e.id for e in load_labels()}
    with db.engine().connect() as conn:
        rows = [dict(r) for r in conn.execute(select(db.items)).mappings()]
    rows = [r for r in rows if f"item-{r['id']}" not in done]
    random.Random(seed).shuffle(rows)
    added = 0
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    with LABELS.open("a", encoding="utf-8") as fh:
        for r in rows[:n]:
            src = sources.get(r["source_id"])
            print("\n" + "=" * 80)
            print(f"[{src.name if src else r['source_id']}] {r['title']}")
            print("-" * 80)
            print((r["content"] or "")[:1200])
            ans = input("\nReal, buildable problem? [y/n/s/q] ").strip().lower()
            if ans == "q":
                break
            if ans not in ("y", "n"):
                continue
            rec = {"id": f"item-{r['id']}", "title": r["title"], "content": (r["content"] or "")[:6000],
                   "source_name": src.name if src else r["source_id"], "tier": src.tier if src else "other",
                   "region": src.region if src else "global", "label": ans == "y"}
            if ans == "y":
                sec = input("  sector (enter to skip): ").strip().lower() or None
                sev = input("  severity 1-5 (enter to skip): ").strip()
                rec["sector"] = sec
                rec["severity"] = int(sev) if sev.isdigit() else None
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            added += 1
    print(f"\nAdded {added} labels. Total now: {len(load_labels())}")
    return added
