"""`radar demo`: build a complete, explorable dashboard with NO network and NO
API key. Uses fictional sources (config/demo_sources.yaml) and fictional items
below, replayed through the real pipeline stages (store -> extract -> embed ->
cluster -> score -> brief -> export). Everything is labelled DEMO in the UI."""
from __future__ import annotations

import json
import os
import re
from datetime import timedelta

from .config import CONFIG_DIR, DATA_DIR
from .llm import LLMResponse
from .text import sha256

# (source_id, days_ago, title, content, group, extraction-or-None)
# extraction = (statement, who, sector, region, quote, why_now, existing, severity, buildability)
ITEMS = [
    # A: stuck transfers / reversals
    ("demo-reviews", 1, "2★ review: transfer pending for 4 days",
     "I sent money to my brother on Friday. It left my account but he never got it. Four days later it is still pending and support keeps sending the same template.",
     "A", ("Nigerian mobile-money users struggle to recover failed transfers because they get no status visibility or real support.",
           "Nigerian mobile-money users sending P2P transfers", "fintech", "nigeria",
           "Four days later it is still pending and support keeps sending the same template.", None, [], 4, 3)),
    ("demo-reviews", 3, "1★ review: reversal never came",
     "Transfer failed at a POS, I was debited, the reversal never came. No ticket number, no timeline. I have to keep visiting the bank.",
     "A", ("Customers debited for failed POS transactions struggle to get reversals because there is no ticketing or timeline.",
           "Bank customers paying at POS terminals", "fintech", "nigeria",
           "the reversal never came. No ticket number, no timeline.", None, [], 4, 3)),
    ("demo-forum", 2, "Anyone else's transfers failing every evening?",
     "Every evening between 6 and 8pm transfers fail or hang. My customers leave without paying because they cannot confirm the money arrived.",
     "A", ("Lagos shop owners lose sales because evening transfers hang and they cannot confirm payment arrived.",
           "Lagos small shop owners accepting bank transfers", "fintech", "nigeria",
           "My customers leave without paying because they cannot confirm the money arrived.", None, [], 4, 4)),
    ("demo-africa-news", 6, "Failed transactions remain top consumer complaint",
     "A consumer survey found failed transactions and slow reversals are the top complaint about digital payments, ahead of fees. Banks say reconciliation across switches is manual.",
     "A", ("Banks struggle to resolve failed transactions quickly because reconciliation across payment switches is still manual.",
           "Nigerian banks and fintech ops teams", "fintech", "nigeria",
           "Banks say reconciliation across switches is manual.", None, [], 4, 3)),
    ("demo-forum", 9, "How do you prove a customer paid?",
     "Customers show me fake transfer screenshots. I cannot tell if money arrived until my bank app refreshes, which takes forever.",
     "A", ("Small merchants struggle to verify incoming transfers instantly because bank alerts are slow and fake receipts are common.",
           "Nigerian small merchants", "fintech", "nigeria",
           "Customers show me fake transfer screenshots.", None, [], 4, 4)),

    # B: AI agent reliability (global)
    ("demo-lab", 4, "Lessons from building reliable agents",
     "Teams deploying agents struggle to know when a prompt change breaks behaviour. Most still test by hand, and regressions reach users.",
     "B", ("AI teams struggle to catch agent regressions because most still test prompt changes by hand.",
           "Teams shipping LLM agents to production", "ai", "global",
           "Most still test by hand, and regressions reach users.", "Agents moved from demos to production in the last year.", [], 3, 4)),
    ("demo-vc", 12, "We want to fund: evaluation infrastructure for AI agents",
     "We want to fund startups that make it easy to test, monitor and debug AI agents. Every company we meet is building this internally, badly.",
     "B", ("Companies struggle to test and monitor AI agents because every team rebuilds evaluation tooling internally.",
           "Startups and enterprises building AI agents", "ai", "global",
           "Every company we meet is building this internally, badly.", "Agent adoption is accelerating.", [], 3, 3)),
    ("demo-hn", 2, "Ask: how do you test your LLM features?",
     "We have no idea if yesterday's prompt tweak made things worse. Our evals are a spreadsheet. What do you all use?",
     "B", ("Small teams struggle to evaluate LLM features because their evals live in spreadsheets.",
           "Small product teams adding LLM features", "ai", "global",
           "Our evals are a spreadsheet.", None, ["spreadsheets"], 3, 5)),
    ("demo-jobs", 5, "Hiring: AI reliability engineer",
     "We are hiring an engineer to own evaluation and monitoring for our customer support agent, which sometimes gives wrong refund answers.",
     "B", ("Companies with support agents struggle with wrong answers because they lack evaluation and monitoring ownership.",
           "Companies running AI support agents", "ai", "global",
           "sometimes gives wrong refund answers", None, [], 3, 3)),

    # C: merchant KYC compliance (bridge)
    ("demo-regulator", 3, "Circular: enhanced merchant KYC for payment service providers",
     "All payment service providers must complete enhanced KYC on every merchant within 90 days, with periodic re-verification.",
     "C", ("Nigerian payment providers must re-verify every merchant within 90 days but lack tooling to do it at scale.",
           "Nigerian payment service providers and their compliance teams", "fintech", "nigeria",
           "must complete enhanced KYC on every merchant within 90 days", "New circular with a 90-day deadline.", [], 4, 4)),
    ("demo-africa-news", 2, "Small PSPs scramble to meet KYC deadline",
     "Smaller payment companies say they will need to hire compliance staff to meet the new KYC deadline. Most do the checks manually in spreadsheets.",
     "C", ("Small payment companies struggle to meet KYC deadlines because merchant checks are done manually in spreadsheets.",
           "Small Nigerian payment companies", "fintech", "nigeria",
           "Most do the checks manually in spreadsheets.", "Regulator deadline in 90 days.", [], 4, 4)),
    ("demo-forum", 1, "My POS agent account got suspended for KYC",
     "Our POS agent account was frozen for incomplete KYC, but nobody told us what document was missing. We lost a week of income.",
     "C", ("POS agents lose income when accounts are frozen for KYC because providers do not say what is missing.",
           "Nigerian POS agents", "fintech", "nigeria",
           "nobody told us what document was missing. We lost a week of income.", None, [], 5, 4)),
    ("demo-vc", 15, "We want to fund: compliance automation for fintechs in emerging markets",
     "Fintechs in emerging markets spend a large share of headcount on manual compliance. We want to fund software that automates KYC, KYB and reporting.",
     "C", ("Emerging-market fintechs struggle with compliance cost because KYC, KYB and reporting are manual.",
           "Fintechs in emerging markets", "fintech", "global",
           "spend a large share of headcount on manual compliance", "AI can now read documents reliably.", [], 4, 3)),

    # D: small clinic records (bridge)
    ("demo-vc", 20, "We want to fund: software for small clinics",
     "Small clinics struggle with paperwork: records, referrals and insurance claims are still on paper. We want to fund AI-native tools for them.",
     "D", ("Small clinics struggle with records, referrals and claims because these are still paper-based.",
           "Owners and staff of small clinics", "health", "global",
           "records, referrals and insurance claims are still on paper", "AI can now transcribe and structure notes.", [], 4, 3)),
    ("demo-africa-news", 8, "Lagos clinics still run on paper files",
     "Private clinics in Lagos keep patient files in paper folders. Doctors say they cannot see past history when patients switch clinics.",
     "D", ("Lagos clinics cannot see patient history because records are kept in paper folders.",
           "Doctors in small private clinics in Lagos", "health", "nigeria",
           "Doctors say they cannot see past history when patients switch clinics.", None, [], 4, 3)),
    ("demo-forum", 4, "Lost my mum's hospital records",
     "The clinic misplaced my mum's file and we had to redo all the tests. It cost us a lot of money.",
     "D", ("Patients pay for repeat tests because small clinics lose paper records.",
           "Patients and families using small clinics", "health", "nigeria",
           "misplaced my mum's file and we had to redo all the tests", None, [], 4, 3)),
    ("demo-lab", 10, "How doctors use AI for documentation",
     "Clinicians report spending hours on documentation every day. Early users of AI note-taking say it saves them time, but tools are built for large hospitals.",
     "D", ("Clinicians lose hours to documentation because AI tools are built for large hospitals, not small practices.",
           "Clinicians in small practices", "health", "global",
           "tools are built for large hospitals", "AI note-taking has become reliable.", ["hospital EHR scribes"], 3, 3)),

    # E: Lagos addresses / last mile
    ("demo-africa-news", 5, "Delivery startups blame addresses for failed deliveries",
     "Logistics companies say a large share of failed deliveries in Lagos come from unclear addresses. Riders call customers several times per drop.",
     "E", ("Lagos delivery riders waste time on every drop because addresses are unclear and inconsistent.",
           "Lagos last-mile delivery companies and riders", "logistics", "nigeria",
           "Riders call customers several times per drop.", None, [], 3, 4)),
    ("demo-forum", 3, "Rider couldn't find my house again",
     "Third time this month the rider could not find my street. Google Maps puts my house two streets away.",
     "E", ("Lagos residents miss deliveries because map pins and street addresses do not match.",
           "Lagos online shoppers", "logistics", "nigeria",
           "Google Maps puts my house two streets away.", None, ["Google Maps"], 3, 4)),
    ("demo-jobs", 7, "Hiring: routing engineer (Lagos)",
     "We need an engineer to improve routing and address matching for our riders. Our failed-delivery rate is too high.",
     "E", ("Delivery companies struggle with failed deliveries because address matching and routing are weak.",
           "Lagos delivery companies", "logistics", "nigeria",
           "Our failed-delivery rate is too high.", None, [], 3, 3)),

    # F: freelancers receiving USD (bridge)
    ("demo-forum", 2, "Client paid me 2 weeks ago, still haven't received it",
     "My client paid my invoice in dollars two weeks ago and the platform is still 'reviewing' it. Fees took almost 10%.",
     "F", ("Nigerian freelancers wait weeks and lose high fees when receiving USD payments.",
           "Nigerian freelancers paid by foreign clients", "fintech", "nigeria",
           "the platform is still 'reviewing' it. Fees took almost 10%.", None, [], 4, 4)),
    ("demo-reviews", 6, "1★ review: account frozen with my dollars inside",
     "They froze my account with my dollar balance inside and asked for documents I already submitted.",
     "F", ("Freelancers lose access to USD balances because platforms freeze accounts without clear reasons.",
           "Nigerian freelancers using USD accounts", "fintech", "nigeria",
           "They froze my account with my dollar balance inside", None, [], 5, 3)),
    ("demo-vc", 18, "We want to fund: stablecoin rails for cross-border work",
     "Stablecoins now make it possible to pay workers anywhere in minutes. We want to fund products that bring this to freelancers in emerging markets.",
     "F", ("Emerging-market freelancers struggle to get paid quickly because cross-border rails are slow and costly.",
           "Freelancers in emerging markets", "fintech", "global",
           "pay workers anywhere in minutes", "Stablecoin infrastructure has matured.", [], 4, 3)),
    ("demo-africa-news", 4, "Remote workers turn to informal channels for FX",
     "Many remote workers say they use informal P2P channels to convert dollars, accepting the risk of scams because formal routes are slow.",
     "F", ("Remote workers risk scams in informal FX channels because formal USD conversion is slow.",
           "Nigerian remote workers", "fintech", "nigeria",
           "accepting the risk of scams because formal routes are slow", None, ["P2P channels"], 4, 3)),

    # G: flaky CI (global devtools)
    ("demo-hn", 3, "Ask: how do you deal with flaky tests?",
     "We waste hours every week re-running flaky tests. Nobody owns them and they keep getting worse.",
     "G", ("Engineering teams waste hours weekly on flaky tests because nobody owns finding the root cause.",
           "Software engineering teams with CI pipelines", "devtools", "global",
           "We waste hours every week re-running flaky tests.", None, [], 3, 5)),
    ("demo-eng", 9, "How we cut flaky tests by 80%",
     "Flaky tests were blocking deploys several times a day. We built internal tooling to quarantine and rank them; most companies do not have this.",
     "G", ("Teams have deploys blocked by flaky tests because quarantine and ranking tooling is mostly internal.",
           "Mid-size engineering organisations", "devtools", "global",
           "most companies do not have this", None, ["internal tools"], 3, 4)),
    ("demo-jobs", 11, "Hiring: developer productivity engineer",
     "Our CI takes 40 minutes and fails randomly. We need someone to make it fast and reliable.",
     "G", ("Companies lose developer time because CI is slow and fails randomly.",
           "Companies with large CI pipelines", "devtools", "global",
           "Our CI takes 40 minutes and fails randomly.", None, [], 3, 4)),

    # Noise (not problems)
    ("demo-africa-news", 1, "Startup raises $15M Series A", "A Lagos startup raised $15M to expand to three new markets.", None, None),
    ("demo-lab", 2, "Introducing our newest model", "Our newest model is faster and better at coding.", None, None),
    ("demo-eng", 6, "Highlights from our engineering offsite", "Photos from our offsite and hackathon.", None, None),
    ("demo-africa-news", 3, "Fintech wins award", "The company won fintech of the year.", None, None),
    ("demo-hn", 1, "Show: cat photo grid", "I built a grid of cat photos this weekend.", None, None),
]

BRIEFS = {
    "A": {"title": "Failed transfers with no recovery path",
          "problem": "Nigerian users and merchants get debited for transfers that never arrive, and reversals take days with no ticket or timeline. Merchants lose sales because they cannot confirm payment at the counter.",
          "who_suffers": "Small merchants and everyday mobile-money users in Nigeria",
          "why_now": "Transfer volumes keep rising faster than banks' manual reconciliation.",
          "global_signal": "None in evidence.",
          "local_gap": "Strong: reviews, forum posts and news all describe it, and no local tool is named.",
          "mvp": "A merchant-side 'payment confirmed' tool: the shop owner links their account and gets an instant, verifiable confirmation screen for incoming transfers, plus a dispute tracker that logs failed debits with timestamps. First user: 10 shop owners in one Lagos market.",
          "validation_questions": ["How many customers left without paying last week because you could not confirm a transfer?", "What do you do today when a customer shows a screenshot?", "Would you pay a small monthly fee to stop losing those sales?"],
          "risks": ["Needs bank or aggregator API access", "Banks may improve alerts themselves", "Trust: merchants must link accounts"]},
    "B": {"title": "Nobody can tell if their AI agent got worse",
          "problem": "Teams shipping AI agents test prompt changes by hand or in spreadsheets, so regressions reach users. Every company is rebuilding evaluation tooling internally.",
          "who_suffers": "Small and mid-size teams putting LLM agents into production",
          "why_now": "Agents moved from demos to production, so mistakes now cost money.",
          "global_signal": "Investors and AI labs both flag it explicitly.",
          "local_gap": "No African evidence. This is a global devtools opportunity.",
          "mvp": "A GitHub Action that runs a team's labelled test cases against every prompt change and comments precision/recall deltas on the PR. First user: a Lagos startup with an AI support bot.",
          "validation_questions": ["How did you find out about the last bad answer your agent gave?", "How long does testing a prompt change take today?", "What would you pay to never ship a regression again?"],
          "risks": ["Crowded space with funded players", "Hard to differentiate as a student team"]},
    "C": {"title": "Merchant KYC deadline with no tooling",
          "problem": "A new circular requires payment providers to re-verify every merchant within 90 days. Smaller providers do this manually, and POS agents get frozen without being told what is missing.",
          "who_suffers": "Small Nigerian payment providers and the POS agents on their networks",
          "why_now": "A regulator deadline 90 days out, plus AI that can now read ID documents reliably.",
          "global_signal": "Investors are asking for compliance automation for emerging-market fintechs.",
          "local_gap": "Open: news coverage shows small PSPs using spreadsheets, and no local product is named.",
          "mvp": "A KYC collection link that PSPs send to merchants: the merchant uploads documents on their phone, AI checks completeness and tells them exactly what is missing, and the PSP gets a dashboard of who is compliant. First user: one small PSP or a POS super-agent.",
          "validation_questions": ["How many merchants do you need to re-verify, and how are you doing it today?", "What happens if you miss the deadline?", "Who on your team owns this, and what is their budget?"],
          "risks": ["Selling to regulated companies is slow", "Data protection obligations", "Large KYC vendors may move down-market"]},
    "D": {"title": "Small clinics still run on paper",
          "problem": "Small clinics keep records, referrals and claims on paper. Patients pay for repeat tests when files are lost, and AI documentation tools are built for big hospitals.",
          "who_suffers": "Small private clinics in Lagos and their patients",
          "why_now": "AI transcription and structuring of clinical notes has become reliable and cheap.",
          "global_signal": "An investor request and AI-lab writing both point at clinic paperwork.",
          "local_gap": "Strong in Lagos: news and patient posts describe lost files, and no local tool is named.",
          "mvp": "A phone-first patient record app for single clinics: snap or dictate notes, AI structures them, and a patient can carry a shareable history link to another clinic. First user: one 5-doctor clinic near UNILAG.",
          "validation_questions": ["How do you find a returning patient's history today?", "How often are files lost or incomplete?", "Who decides on new software in your clinic?"],
          "risks": ["Health data regulation", "Clinics are cost-sensitive", "Doctors resist new workflows"]},
    "E": {"title": "Lagos addresses break deliveries",
          "problem": "Unclear and inconsistent Lagos addresses cause failed deliveries, with riders calling customers several times per drop and map pins landing streets away.",
          "who_suffers": "Last-mile delivery companies, riders and online shoppers in Lagos",
          "why_now": "E-commerce and quick delivery are growing faster than address infrastructure.",
          "global_signal": "None in evidence.",
          "local_gap": "Open: companies are hiring to fix it internally.",
          "mvp": "A 'drop pin + landmark + photo' address link that customers create once and share at checkout, with rider-verified corrections. First user: one Lagos delivery startup.",
          "validation_questions": ["How many deliveries failed last week because of addresses?", "What does a failed drop cost you?", "Would merchants add a link at checkout?"],
          "risks": ["Network effects needed", "Big map providers could fix it"]},
    "F": {"title": "Freelancers can't get paid in dollars",
          "problem": "Nigerian freelancers wait weeks and lose close to 10% in fees receiving USD, and some get accounts frozen. Many turn to risky informal channels.",
          "who_suffers": "Nigerian freelancers and remote workers paid by foreign clients",
          "why_now": "Stablecoin rails have matured enough to settle cross-border payments in minutes.",
          "global_signal": "Investors are explicitly asking for stablecoin payment rails for emerging-market workers.",
          "local_gap": "Strong: forum posts, reviews and news all show the pain. Informal P2P is the main workaround.",
          "mvp": "An invoice link a freelancer sends to a foreign client: the client pays by card, and the freelancer receives a stablecoin balance with a one-tap naira cash-out via a licensed partner. First user: 20 freelancers from a campus tech community.",
          "validation_questions": ["How did you receive your last foreign payment, and what did it cost?", "Have you ever had funds frozen?", "Would your client pay via a link you send?"],
          "risks": ["Licensing and partner dependence", "FX policy changes", "Fraud and chargebacks"]},
    "G": {"title": "Flaky tests waste engineering hours",
          "problem": "Engineering teams lose hours every week re-running flaky tests that block deploys. Only large companies have internal tooling to quarantine and rank them.",
          "who_suffers": "Software teams with growing CI pipelines",
          "why_now": "CI usage keeps growing and teams want AI to find root causes.",
          "global_signal": "None in evidence.",
          "local_gap": "No African evidence. Global devtools.",
          "mvp": "A GitHub App that detects flaky tests from CI history, auto-quarantines them and posts a weekly 'top 5 flakiest' report. First user: an open-source repo with frequent CI failures.",
          "validation_questions": ["How many CI re-runs did your team do last week?", "Who fixes flaky tests today?", "Would you install a GitHub App for this?"],
          "risks": ["Existing CI vendors add this", "Hard to monetise small teams"]},
}

STATUS = {"F": ("validated", "Talked to 3 freelancers in a campus tech community; all lost >5% on fees."),
          "C": ("building", "Prototype KYC link in progress."),
          "G": ("killed", "Too crowded; not an African edge.")}


class DemoEmbedder:
    """Demo-only stand-in for the real embedding model (which needs a model
    download). Items in the same demo group point the same way, and groups in
    the same sector are related, so clustering and graph edges behave the way
    they do with real semantic embeddings."""

    name = "demo-replay"
    SECTOR_OF = {"A": "fin", "C": "fin", "F": "fin", "B": "tech", "G": "tech", "D": "health", "E": "logistics"}

    def __init__(self):
        import numpy as np

        from .embed import HashEmbedder

        self.np = np
        self.hash = HashEmbedder()
        rng = np.random.default_rng(7)
        dim = 384
        self.group_dir = {g: self._unit(rng.normal(size=dim)) for g in "ABCDEFG"}
        self.sector_dir = {s: self._unit(rng.normal(size=dim)) for s in set(self.SECTOR_OF.values())}
        self.group_by_statement = {ex[0]: g for (_, _, _, _, g, ex) in ITEMS if ex}

    def _unit(self, v):  # noqa: ANN001, ANN202
        return v / self.np.linalg.norm(v)

    def embed(self, texts):  # noqa: ANN001, ANN201
        base = self.hash.embed(texts)
        out = []
        for text, h in zip(texts, base, strict=False):
            g = next((grp for st, grp in self.group_by_statement.items() if text.startswith(st)), None)
            v = 0.3 * h
            if g:
                v = v + self.group_dir[g] + self.sector_dir[self.SECTOR_OF[g]]
            out.append(self._unit(v))
        return self.np.stack(out).astype("float32")


class ReplayLLM:
    """Returns the hand-written extractions/briefs above, as if a model wrote them."""

    def __init__(self):
        self.by_title = {t: (g, ex) for (_, _, t, _, g, ex) in ITEMS}
        self.group_by_statement = {ex[0]: g for (_, _, _, _, g, ex) in ITEMS if ex}

    def complete(self, *, system: str, user: str, model: str, purpose: str, schema: dict | None = None) -> LLMResponse:
        if purpose == "brief":
            first = re.search(r"- PROBLEM:\s*(.+)", user).group(1).strip()
            return LLMResponse(text=json.dumps(BRIEFS[self.group_by_statement[first]]), tokens_in=900, tokens_out=450)
        title = re.search(r"TITLE:\s*(.+)", user).group(1).strip()
        _, ex = self.by_title.get(title, (None, None))
        if ex is None:
            out = {"has_problem": False, "sector": "other", "region": "global", "existing_solutions": [],
                   "confidence": 0.93}
        else:
            st, who, sector, region, quote, why, existing, sev, bld = ex
            out = {"has_problem": True, "problem_statement": st, "who_suffers": who, "sector": sector,
                   "region": region, "evidence_quote": quote, "why_now": why, "existing_solutions": existing,
                   "severity": sev, "buildability": bld, "confidence": 0.88}
        return LLMResponse(text=json.dumps(out), tokens_in=len(user) // 4, tokens_out=110)


def run_demo() -> str:
    """Builds data/demo.db and web/public/data/snapshot.json."""
    os.environ["RADAR_SOURCES"] = str(CONFIG_DIR / "demo_sources.yaml")
    os.environ["RADAR_STATUS"] = str(DATA_DIR / "demo_status.yaml")
    db_path = DATA_DIR / "demo.db"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        p = db_path.with_name(db_path.name + suffix)
        if p.exists():
            p.unlink()
    status_file = DATA_DIR / "demo_status.yaml"
    if status_file.exists():
        status_file.unlink()

    from sqlalchemy import insert, select, update

    from . import db
    from .briefs import generate_briefs
    from .cluster import run_clustering
    from .config import load_sources, save_status, settings
    from .embed import embed_pending
    from .export import write_snapshot
    from .extract import extract_pending
    from .ingest import RawItem, store_items
    from .llm import CachedLLM
    from .score import run_scoring

    db.set_engine(db.engine(f"sqlite:///{db_path}"))
    settings().raw["demo"] = True
    sources = {s.id: s for s in load_sources()}
    now = db.utcnow()

    with db.engine().begin() as conn:
        for sid, src in sources.items():
            batch = [RawItem(url=f"https://example.com/{sid}/{n}", title=t, content=c,
                             published_at=now - timedelta(days=d, hours=n))
                     for n, (s, d, t, c, _, _) in enumerate(ITEMS) if s == sid]
            store_items(conn, src, batch)
            ok = sid != "demo-broken"
            conn.execute(insert(db.source_health).values(
                source_id=sid, last_attempt=now, last_ok=now if ok else now - timedelta(days=4),
                last_error=None if ok else "HTTP 404", consecutive_failures=0 if ok else 4,
                last_item_count=len(batch), total_items=len(batch)))

    llm = CachedLLM(ReplayLLM(), budget_usd=10)
    extract_pending(llm)
    settings().raw.setdefault("cluster", {})["edge_similarity"] = 0.45
    emb = DemoEmbedder()
    embed_pending(emb)
    run_clustering(emb)
    run_scoring()
    generate_briefs(llm)

    # Fake a little score history so trend sparklines have shape.
    with db.engine().begin() as conn:
        rows = conn.execute(select(db.score_history)).mappings().all()
        for r in rows:
            for back in range(1, 8):
                day = (now - timedelta(days=back)).strftime("%Y-%m-%d")
                drift = (int(sha256(f"{r['cluster_id']}{back}")[:4], 16) % 9) - 4 - back * 0.8
                conn.execute(insert(db.score_history).values(cluster_id=r["cluster_id"], day=day,
                                                             score=max(5.0, r["score"] + drift), size=r["size"]))
        # Board statuses keyed by demo group
        statuses = {}
        e, i, cm = db.extractions, db.items, db.cluster_members
        title_to_group = {t: g for (_, _, t, _, g, _) in ITEMS}
        for cid, title in conn.execute(select(cm.c.cluster_id, i.c.title).join(e, e.c.id == cm.c.extraction_id)
                                       .join(i, i.c.id == e.c.item_id)).all():
            g = title_to_group.get(title)
            if g in STATUS and cid not in statuses:
                stage, note = STATUS[g]
                statuses[cid] = {"stage": stage, "note": note}
        conn.execute(update(db.clusters).values(updated_at=now))
    save_status(statuses)
    path = write_snapshot()

    # Real eval run: the keyword baseline (FakeLLM) against the synthetic seed labels.
    from .evals import run_eval
    from .llm import FakeLLM
    snap = json.loads(path.read_text(encoding="utf-8"))
    baseline = run_eval(CachedLLM(FakeLLM(), budget_usd=10), "v2", "keyword-baseline", save=False)
    snap["evals"] = [baseline]
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return str(path)
