import json

import httpx
import pytest

from radar import db
from radar.cluster import assign_ids
from radar.config import Source, load_sources
from radar.evals import metrics
from radar.extract import Extraction
from radar.ingest import RawItem, store_items
from radar.ingest.fetchers import fetch_html_index, fetch_rss
from radar.llm import BudgetExceeded, CachedLLM, FakeLLM, LLMResponse, parse_json
from radar.text import canonical_url, extract_links, html_to_text

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>Transfers failing in Lagos</title><link>https://ex.com/a?utm_source=x</link>
<description>Shop owners say transfers fail every evening.</description>
<pubDate>Mon, 01 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Series A news</title><link>https://ex.com/b</link><description>Raised money.</description></item>
</channel></rss>"""


def src(**kw):
    base = dict(id="t", name="Test", type="rss", url="https://ex.com/feed", tier="complaints", region="nigeria")
    return Source(**{**base, **kw})


def test_canonical_url_strips_tracking_and_slash():
    assert canonical_url("https://Ex.com/a/?utm_source=x&id=2#top") == "https://ex.com/a?id=2"


def test_html_to_text_and_links():
    page = '<html><nav>menu</nav><p>Hello <b>world</b></p><a href="/news/one">One</a><a href="/about">A</a></html>'
    assert "Hello world" in html_to_text(page)
    assert extract_links(page)[0] == ("/news/one", "One")


def test_sources_config_is_valid():
    srcs = load_sources(include_disabled=True)
    assert len(srcs) >= 40
    assert len({s.id for s in srcs}) == len(srcs)
    tiers = {s.tier for s in srcs}
    assert {"global_vc", "ai_lab", "regulator", "complaints"} <= tiers


def test_parse_json_recovers_fenced_output():
    assert parse_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('noise {"b": 2} trailing') == {"b": 2}


def test_extraction_invariants():
    e = Extraction.model_validate({"has_problem": True, "problem_statement": "x", "severity": 9,
                                   "sector": "FinTech", "confidence": 0.3, "region": "mars"})
    assert e.severity == 5 and e.sector == "fintech" and e.region == "global"
    assert e.normalised(0.55).has_problem is False  # low confidence demoted
    no = Extraction(has_problem=False, problem_statement="leftover", severity=3).normalised(0.5)
    assert no.problem_statement is None and no.severity is None


def test_rss_fetch_and_dedupe(fresh_db):
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=RSS, headers={"etag": "abc"}))
    with httpx.Client(transport=transport) as client:
        res = fetch_rss(src(), {}, client)
    assert res.error is None and res.etag == "abc" and len(res.items) == 2
    with db.engine().begin() as conn:
        assert store_items(conn, src(), res.items) == 2
        assert store_items(conn, src(), res.items) == 0  # same URLs again: deduped


def test_rss_not_modified():
    transport = httpx.MockTransport(lambda req: httpx.Response(304))
    with httpx.Client(transport=transport) as client:
        assert fetch_rss(src(), {"etag": "abc"}, client).not_modified


def test_html_index_filters_links():
    def handler(req):
        if req.url.path == "/news":
            return httpx.Response(200, text='<a href="/news/real-post">Real post title</a><a href="/careers">c</a>')
        return httpx.Response(200, text="<article><p>" + "Body text. " * 40 + "</p></article>",
                              headers={"content-type": "text/html"})
    s = src(type="html_index", url="https://ex.com/news", link_pattern=r"^/news/[a-z-]+$")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = fetch_html_index(s, {}, client)
    assert [i.title for i in res.items] == ["Real post title"]


def test_cache_and_budget(fresh_db):
    class Paid:
        calls = 0

        def complete(self, **kw):
            Paid.calls += 1
            return LLMResponse(text="{}", tokens_in=10, tokens_out=10, cost_usd=0.4)

    llm = CachedLLM(Paid(), budget_usd=0.5)
    llm.complete(system="s", user="u", model="m", purpose="extract")
    assert llm.complete(system="s", user="u", model="m", purpose="extract").cached
    assert Paid.calls == 1
    llm.complete(system="s", user="u2", model="m", purpose="extract")  # 0.8 spent now
    with pytest.raises(BudgetExceeded):
        llm.complete(system="s", user="u3", model="m", purpose="extract")


def test_cluster_identity_is_stable():
    prev = {"keepme": {1, 2, 3}, "other": {9}}
    ids = assign_ids([{1, 2, 3, 4}, {7, 8}], prev, 0.3)
    assert ids[0] == "keepme" and ids[1] not in prev


def test_metrics():
    m = metrics([(True, True), (True, False), (False, True), (False, False)])
    assert m["precision"] == 0.5 and m["recall"] == 0.5 and m["accuracy"] == 0.5


def test_fake_llm_detects_pain():
    out = json.loads(FakeLLM().complete(system="", user="TITLE: x\n\nUsers are frustrated, transfers fail daily in Lagos.",
                                        model="m", purpose="extract").text)
    assert out["has_problem"] and out["region"] == "africa" and out["sector"] == "fintech"


def test_store_items_handles_missing_content(fresh_db):
    with db.engine().begin() as conn:
        assert store_items(conn, src(), [RawItem(url="https://ex.com/z", title="Only a title")]) == 1


def test_provider_selection(monkeypatch):
    from radar.llm import model_for, provider

    monkeypatch.delenv("RADAR_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert provider() == "anthropic" and model_for("extract").startswith("claude-")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert provider() == "openrouter"


def test_anthropic_client_parses_and_reports_errors(monkeypatch):
    from radar.llm import AnthropicLLM

    def ok(req):
        assert req.headers["x-api-key"] == "k" and req.url.path.endswith("/messages")
        body = json.loads(req.content)
        assert "temperature" not in body  # current Claude models reject it
        assert body["output_config"]["effort"] == "low" and body["max_tokens"] >= 4000
        return httpx.Response(200, json={"content": [{"type": "text", "text": '{"has_problem": false}'}],
                                         "usage": {"input_tokens": 1000, "output_tokens": 100}})
    llm = AnthropicLLM(api_key="k")
    llm.client = httpx.Client(transport=httpx.MockTransport(ok))
    r = llm.complete(system="s", user="u", model="claude-haiku-5-5", purpose="extract",
                     schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False})
    assert r.text == '{"has_problem": false}' and r.tokens_in == 1000 and r.cost_usd > 0

    llm.client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
        400, json={"error": {"message": "Your credit balance is too low"}})))
    with pytest.raises(RuntimeError, match="credit balance"):
        llm.complete(system="s", user="u", model="claude-haiku-5-5", purpose="extract")


def test_anthropic_flags_truncated_answers():
    from radar.llm import AnthropicLLM

    llm = AnthropicLLM(api_key="k")
    llm.client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
        "content": [{"type": "text", "text": '{"has_problem": tr'}], "stop_reason": "max_tokens",
        "usage": {"input_tokens": 10, "output_tokens": 4000}})))
    with pytest.raises(RuntimeError, match="cut off"):
        llm.complete(system="s", user="u", model="claude-haiku-5-5", purpose="extract")


def test_invalid_extractions_are_retried(fresh_db):
    from sqlalchemy import insert, select

    from radar.extract import drop_invalid, pending_items

    with db.engine().begin() as conn:
        store_items(conn, src(), [RawItem(url="https://ex.com/r", title="t", content="c")])
        iid = conn.execute(select(db.items.c.id)).scalar()
        conn.execute(insert(db.extractions).values(item_id=iid, prompt_version="v3", model="m", has_problem=False,
                                                   raw={"_error": "bad json"}, created_at=db.utcnow()))
    assert pending_items("v3", 10) == []
    assert drop_invalid("v3") == 1
    assert len(pending_items("v3", 10)) == 1


def test_db_migration_adds_pattern_column(tmp_path):
    import sqlite3

    from sqlalchemy import inspect

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE extractions (id INTEGER PRIMARY KEY, item_id INTEGER, prompt_version TEXT, model TEXT, "
                "has_problem BOOLEAN, problem_statement TEXT)")
    con.commit()
    con.close()
    eng = db.engine(f"sqlite:///{path}")
    assert "pattern" in {c["name"] for c in inspect(eng).get_columns("extractions")}
