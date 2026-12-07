"""Text helpers: URL canonicalisation, hashing, HTML to text."""
from __future__ import annotations

import hashlib
import html
import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

_TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|ref_src|source$)")
_TAGS = re.compile(r"<(script|style|noscript|svg|nav|footer|header)[^>]*>.*?</\1>", re.S | re.I)
_ANY_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")
_BLANKS = re.compile(r"\n{3,}")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_url(url: str) -> str:
    """Strip tracking params, fragments and trailing slashes so the same article
    syndicated with different query strings dedupes to one row."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False) if not _TRACKING.match(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(sorted(query)), ""))


def absolutize(base: str, href: str) -> str:
    return urljoin(base, href)


def html_to_text(raw: str) -> str:
    """Best-effort article extraction. Uses trafilatura when installed (much better),
    falls back to tag stripping."""
    if not raw:
        return ""
    if "<" not in raw:
        return normalize(html.unescape(raw))
    try:
        import trafilatura  # type: ignore

        out = trafilatura.extract(raw, include_comments=False, include_tables=False, favor_precision=True)
        if out and len(out) > 200:
            return normalize(out)
    except Exception:  # noqa: BLE001 - extraction must never kill the run
        pass
    text = _TAGS.sub(" ", raw)
    text = re.sub(r"<(br|p|div|li|h[1-6])[^>]*>", "\n", text, flags=re.I)
    text = _ANY_TAG.sub(" ", text)
    return normalize(html.unescape(text))


def normalize(text: str) -> str:
    lines = [_WS.sub(" ", ln).strip() for ln in text.splitlines()]
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[: int(limit * 0.8)]
    tail = text[-int(limit * 0.2):]
    return f"{head}\n\n[...truncated...]\n\n{tail}"


_HREF = re.compile(r"""<a\s[^>]*?href\s*=\s*["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.S | re.I)


def extract_links(raw_html: str) -> list[tuple[str, str]]:
    """Return (href, anchor_text) pairs in document order, deduped by href."""
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for href, inner in _HREF.findall(raw_html):
        href = href.strip()
        if href in seen:
            continue
        seen.add(href)
        out.append((href, normalize(html.unescape(_ANY_TAG.sub(" ", inner)))))
    return out
