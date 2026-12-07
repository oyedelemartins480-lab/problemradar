"""Stage 8: deliver. Daily Telegram digest + weekly public markdown report."""
from __future__ import annotations

import html
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .config import ROOT, settings
from .export import build_snapshot

log = logging.getLogger(__name__)
REPORTS_DIR = ROOT / "reports"


def _new_or_rising(c: dict) -> str:
    h = c.get("history") or []
    if len(h) < 2:
        return "🆕"
    delta = h[-1]["score"] - h[-2]["score"]
    return "📈" if delta >= 3 else ("📉" if delta <= -3 else "")


def format_digest(snapshot: dict, top_n: int | None = None, site_url: str | None = None) -> str:
    top_n = top_n or int(settings().get("digest.top_n", 5))
    floor = float(settings().get("digest.min_score", 0))
    picks = [c for c in snapshot["clusters"] if c["score"] >= floor and c["status"] != "killed"][:top_n]
    day = datetime.now(UTC).strftime("%a %d %b")
    lines = [f"<b>🛰 ProblemRadar · {day}</b>", ""]
    if not picks:
        lines.append("No strong problems today. The radar is quiet.")
    for n, c in enumerate(picks, 1):
        tags = []
        if c["is_bridge"]:
            tags.append("🌍↔🇳🇬 bridge")
        tags.append(c["sector"])
        tags.append(f"{c['source_count']} src")
        badge = _new_or_rising(c)
        if site_url:
            link = f"{site_url.rstrip('/')}/problem/{c['id']}/"
        else:
            link = c["evidence"][0]["url"] if c["evidence"] else ""
        lines.append(f"<b>{n}. {html.escape(c['title'])}</b> {badge}")
        lines.append(f"   Score {c['score']:.0f} · {' · '.join(tags)}")
        if link:
            lines.append(f"   <a href=\"{html.escape(link)}\">open brief →</a>")
        lines.append("")
    st = snapshot["stats"]
    lines.append(f"<i>{st['items']} items · {st['problems']} problems · {st['clusters']} clusters · "
                 f"{st['sources_healthy']}/{st['sources_total']} sources healthy</i>")
    return "\n".join(lines)


def send_telegram(text: str) -> bool:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        log.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set; printing digest instead")
        print(text)
        return False
    resp = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=20,
                      json={"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True})
    resp.raise_for_status()
    return True


def weekly_report(snapshot: dict | None = None, top_n: int = 7) -> Path:
    """Draft of the public weekly post. You edit it, then publish to LinkedIn/X/blog."""
    snapshot = snapshot or build_snapshot()
    now = datetime.now(UTC)
    week = now.strftime("%G-W%V")
    picks = [c for c in snapshot["clusters"] if c["status"] != "killed"][:top_n]
    bridges = [c for c in snapshot["clusters"] if c["is_bridge"]][:3]
    out = [f"# The Biggest Unsolved Problems This Week ({week})", "",
           f"_ProblemRadar scanned {snapshot['stats']['items']} posts from "
           f"{snapshot['stats']['sources_total']} sources (YC, AI labs, big-tech engineering blogs, "
           "African tech press, regulators, app reviews, communities) and grouped them into problems._", ""]
    for n, c in enumerate(picks, 1):
        b = c.get("brief") or {}
        out += [f"## {n}. {c['title']}", "",
                f"**Score {c['score']:.0f}/100** · {c['sector']} · {c['source_count']} independent sources"
                + (" · 🌍↔🇳🇬 global signal, local gap" if c["is_bridge"] else ""), "",
                b.get("problem") or c["statement"], ""]
        if b.get("why_now"):
            out += [f"**Why now:** {b['why_now']}", ""]
        if b.get("mvp"):
            out += [f"**A 4-week MVP:** {b['mvp']}", ""]
        out.append("**Evidence:**")
        for ev in c["evidence"][:3]:
            out.append(f"- [{ev['source']['name']}]({ev['url']}): {ev['title']}")
        out.append("")
    if bridges:
        out += ["## Where global signal meets a local gap", ""]
        out += [f"- **{c['title']}**: flagged by global sources and still open in Africa." for c in bridges]
        out.append("")
    out += ["---", "_Built by Martins Oyedele with ProblemRadar. Reply with the one you would build._"]
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{week}.md"
    path.write_text("\n".join(out), encoding="utf-8")
    log.info("weekly report written to %s", path)
    return path
