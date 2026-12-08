"""Load settings, sources and board status from config/ (YAML) plus environment."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(os.environ.get("RADAR_ROOT", Path(__file__).resolve().parent.parent))
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

TIERS = {
    "global_vc", "ai_lab", "bigtech_eng", "builder_community", "africa_news",
    "africa_company", "regulator", "complaints", "app_reviews", "jobs",
}
TYPES = {"rss", "html_index", "page", "play_reviews"}
REGIONS = {"global", "africa", "nigeria"}
STAGES = ["spotted", "validated", "building", "shipped", "killed"]


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    type: str
    url: str
    tier: str
    region: str
    weight: float = 1.0
    max_items: int = 25
    fetch_full: bool = False
    enabled: bool = True
    verify: bool = False
    title_only: bool = False
    link_pattern: str | None = None


@dataclass
class Settings:
    raw: dict[str, Any] = field(default_factory=dict)

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.raw
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings(_read_yaml(CONFIG_DIR / "settings.yaml"))


def load_sources(path: Path | None = None, include_disabled: bool = False) -> list[Source]:
    default = Path(os.environ["RADAR_SOURCES"]) if os.environ.get("RADAR_SOURCES") else CONFIG_DIR / "sources.yaml"
    doc = _read_yaml(path or default)
    defaults = doc.get("defaults", {})
    out: list[Source] = []
    seen: set[str] = set()
    for entry in doc.get("sources", []):
        merged = {**defaults, **entry}
        src = Source(**{k: v for k, v in merged.items() if k in Source.__dataclass_fields__})
        problems = []
        if src.id in seen:
            problems.append("duplicate id")
        if src.type not in TYPES:
            problems.append(f"unknown type {src.type!r}")
        if src.tier not in TIERS:
            problems.append(f"unknown tier {src.tier!r}")
        if src.region not in REGIONS:
            problems.append(f"unknown region {src.region!r}")
        if src.type == "html_index" and not src.link_pattern:
            problems.append("html_index needs link_pattern")
        if problems:
            raise ValueError(f"source {src.id}: {', '.join(problems)}")
        seen.add(src.id)
        if src.enabled or include_disabled:
            out.append(src)
    return out


def status_path() -> Path:
    return Path(os.environ["RADAR_STATUS"]) if os.environ.get("RADAR_STATUS") else CONFIG_DIR / "status.yaml"


def load_status() -> dict[str, dict[str, Any]]:
    return (_read_yaml(status_path()).get("statuses") or {})


def save_status(statuses: dict[str, dict[str, Any]]) -> None:
    path = status_path()
    header = (
        "# Your pipeline board. Edit by hand or with `radar status <cluster_id> <stage> --note \"...\"`.\n"
        "# Stages: spotted -> validated -> building -> shipped | killed\n"
    )
    path.write_text(header + yaml.safe_dump({"statuses": statuses}, sort_keys=True), encoding="utf-8")


def database_url() -> str:
    return os.environ.get("DATABASE_URL") or f"sqlite:///{DATA_DIR / 'radar.db'}"


def prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def fake_mode() -> bool:
    return bool(settings().raw.get("_fake"))


def stored_prompt_version() -> str:
    """Version label stored on extractions. Keyword-baseline (--fake) runs are kept
    apart from real LLM runs, so a later real run re-extracts every item."""
    base = settings().get("extract.prompt_version", "v2")
    return f"{base}-kw" if fake_mode() else base
