"""One fetcher per source type. Each returns a FetchResult and never raises for
ordinary HTTP failures; ingest() records errors in source_health instead."""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

from ..config import Source
from ..text import absolutize, extract_links, html_to_text, sha256

# A browser-style UA that still names the bot honestly; some CDNs reject unknown agents outright.
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 "
              "ProblemRadar/1.0 (+https://github.com/oyedelemartins480-lab/problemradar)")
ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/html;q=0.8, */*;q=0.5"
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
MIN_FULLTEXT = 600


@dataclass
class RawItem:
    url: str
    title: str
    content: str = ""
    published_at: datetime | None = None


@dataclass
class FetchResult:
    items: list[RawItem] = field(default_factory=list)
    error: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    content_hash: str | None = None
    not_modified: bool = False


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT, "Accept": ACCEPT, "Accept-Language": "en"},
                        timeout=TIMEOUT, follow_redirects=True)


def http_get(client: httpx.Client, url: str, headers: dict | None = None, retries: int = 2) -> httpx.Response:
    """GET with exponential backoff on 429/5xx and network errors."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = client.get(url, headers=headers or {})
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 ** attempt * 1.5)
                continue
            return resp
        except httpx.HTTPError as exc:
            last = exc
            if attempt < retries:
                time.sleep(2 ** attempt * 1.5)
    raise last or RuntimeError("unreachable")


def _to_dt(struct) -> datetime | None:  # noqa: ANN001
    if not struct:
        return None
    try:
        return datetime(*struct[:6], tzinfo=UTC).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def _full_text(client: httpx.Client, url: str) -> str:
    try:
        resp = http_get(client, url, retries=1)
        if resp.status_code == 200 and "html" in resp.headers.get("content-type", "html"):
            return html_to_text(resp.text)
    except Exception:  # noqa: BLE001
        pass
    return ""


# ------------------------------------------------------------------------- rss
def fetch_rss(src: Source, state: dict, client: httpx.Client) -> FetchResult:
    import feedparser

    headers = {}
    if state.get("etag"):
        headers["If-None-Match"] = state["etag"]
    if state.get("last_modified"):
        headers["If-Modified-Since"] = state["last_modified"]
    resp = http_get(client, src.url, headers=headers)
    if resp.status_code == 304:
        return FetchResult(not_modified=True)
    if resp.status_code != 200:
        return FetchResult(error=f"HTTP {resp.status_code}")
    feed = feedparser.parse(resp.content)
    if feed.bozo and not feed.entries:
        return FetchResult(error=f"unparseable feed: {feed.bozo_exception}")
    items: list[RawItem] = []
    for entry in feed.entries[: src.max_items]:
        link = entry.get("link")
        title = (entry.get("title") or "").strip()
        if not link or not title:
            continue
        body = ""
        if entry.get("content"):
            body = entry.content[0].get("value", "")
        body = html_to_text(body or entry.get("summary", ""))
        if src.fetch_full and len(body) < MIN_FULLTEXT:
            body = _full_text(client, link) or body
        items.append(RawItem(url=link, title=title, content=body,
                             published_at=_to_dt(entry.get("published_parsed") or entry.get("updated_parsed"))))
    return FetchResult(items=items, etag=resp.headers.get("etag"), last_modified=resp.headers.get("last-modified"))


# ------------------------------------------------------------------ html_index
def fetch_html_index(src: Source, state: dict, client: httpx.Client) -> FetchResult:
    """For blogs without RSS: read the index page, keep links matching
    link_pattern, then fetch each article (or keep only the title for PDFs)."""
    resp = http_get(client, src.url)
    if resp.status_code != 200:
        return FetchResult(error=f"HTTP {resp.status_code}")
    pattern = re.compile(src.link_pattern or ".")
    candidates = []
    for href, text in extract_links(resp.text):
        path = re.sub(r"^https?://[^/]+", "", href) if href.startswith("http") else href
        if pattern.search(path) or pattern.search(href):
            candidates.append((absolutize(src.url, href), text))
    if not candidates:
        return FetchResult(error="index page returned no matching links (layout changed? check link_pattern)")
    items: list[RawItem] = []
    for url, text in candidates[: src.max_items]:
        title = text or url.rsplit("/", 1)[-1].replace("-", " ")
        if src.title_only:
            items.append(RawItem(url=url, title=title, content=title))
            continue
        body = _full_text(client, url)
        if body:
            first_line = body.split("\n", 1)[0]
            items.append(RawItem(url=url, title=title if len(title) > 8 else first_line[:200], content=body))
    return FetchResult(items=items)


# ------------------------------------------------------------------------ page
def fetch_page(src: Source, state: dict, client: httpx.Client) -> FetchResult:
    """A single page that changes over time (YC RFS, Economic Index). A new item
    is created only when the text actually changes."""
    resp = http_get(client, src.url)
    if resp.status_code != 200:
        return FetchResult(error=f"HTTP {resp.status_code}")
    text = html_to_text(resp.text)
    if len(text) < 200:
        return FetchResult(error="page text too short (JS-rendered?)")
    digest = sha256(text)
    if digest == state.get("content_hash"):
        return FetchResult(content_hash=digest)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    title = f"{src.name} (snapshot {stamp})"
    return FetchResult(items=[RawItem(url=f"{src.url}#v={digest[:12]}", title=title, content=text,
                                      published_at=datetime.now(UTC).replace(tzinfo=None))],
                       content_hash=digest)


# ---------------------------------------------------------------- play_reviews
def fetch_play_reviews(src: Source, state: dict, client: httpx.Client) -> FetchResult:
    try:
        from google_play_scraper import Sort, reviews  # type: ignore
    except ImportError:
        return FetchResult(error="google-play-scraper not installed")
    result, _ = reviews(src.url, lang="en", country="ng", sort=Sort.NEWEST, count=src.max_items * 3)
    items = []
    for r in result:
        if r.get("score", 5) > 3 or len(r.get("content") or "") < 40:
            continue
        items.append(RawItem(
            url=f"https://play.google.com/store/apps/details?id={src.url}&reviewId={r['reviewId']}",
            title=f"{r['score']}★ review: {(r['content'] or '')[:90]}",
            content=r["content"], published_at=r.get("at"),
        ))
        if len(items) >= src.max_items:
            break
    return FetchResult(items=items)


FETCHERS: dict[str, Callable[[Source, dict, httpx.Client], FetchResult]] = {
    "rss": fetch_rss,
    "html_index": fetch_html_index,
    "page": fetch_page,
    "play_reviews": fetch_play_reviews,
}


def fetch_source(src: Source, state: dict) -> FetchResult:
    with _client() as client:
        return FETCHERS[src.type](src, state, client)
