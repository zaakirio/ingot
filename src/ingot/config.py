"""Load and validate ingot.yaml."""

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

VALID_SOURCE_TYPES = ("claude-code", "codex", "cursor", "langfuse-export", "opencode")
VALID_WINDOWS = ("day", "week")
PRICE_FIELDS = ("input", "output", "cache_read", "cache_write")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ModelPrice:
    """USD per million tokens."""

    input: float
    output: float
    cache_read: float
    cache_write: float


@dataclass(frozen=True)
class Repo:
    path: str
    name: str


@dataclass(frozen=True)
class Config:
    sources: list[dict]
    repos: list[Repo]
    window: str
    pricing: dict[str, ModelPrice]


def load(path: str | Path) -> Config:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a mapping")
    return parse(raw)


def parse(raw: dict) -> Config:
    return Config(
        sources=_parse_sources(raw.get("sources")),
        repos=_parse_repos(raw.get("repos")),
        window=_parse_window(raw.get("attribution", {})),
        pricing=_parse_pricing(raw.get("pricing")),
    )


def _parse_sources(raw) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError("'sources' must be a non-empty list")
    sources = []
    for i, src in enumerate(raw):
        where = f"sources[{i}]"
        if not isinstance(src, dict):
            raise ConfigError(f"{where} must be a mapping")
        src_type = src.get("type")
        if src_type not in VALID_SOURCE_TYPES:
            raise ConfigError(
                f"{where}.type must be one of {VALID_SOURCE_TYPES}, got {src_type!r}"
            )
        if not isinstance(src.get("path"), str) or not src["path"]:
            raise ConfigError(f"{where}.path is required")
        include = src.get("include")
        if include is not None:
            if not isinstance(include, list) or not all(
                isinstance(p, str) and p for p in include
            ):
                raise ConfigError(f"{where}.include must be a list of glob strings")
        sources.append(src)
    return sources


def _parse_repos(raw) -> list[Repo]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError("'repos' must be a non-empty list")
    repos = []
    for i, entry in enumerate(raw):
        where = f"repos[{i}]"
        if isinstance(entry, str):
            path, name = entry, None
        elif isinstance(entry, dict):
            path, name = entry.get("path"), entry.get("name")
        else:
            raise ConfigError(f"{where} must be a path string or a mapping")
        if not isinstance(path, str) or not path:
            raise ConfigError(f"{where}.path is required")
        resolved = os.path.abspath(os.path.expanduser(path))
        repos.append(Repo(path=resolved, name=name or os.path.basename(resolved)))
    return repos


def _parse_window(attribution) -> str:
    if not isinstance(attribution, dict):
        raise ConfigError("'attribution' must be a mapping")
    window = attribution.get("window", "day")
    if window not in VALID_WINDOWS:
        raise ConfigError(f"attribution.window must be one of {VALID_WINDOWS}, got {window!r}")
    return window


def _parse_pricing(raw) -> dict[str, ModelPrice]:
    if not isinstance(raw, dict) or not raw:
        raise ConfigError("'pricing' must be a non-empty mapping of model -> prices")
    pricing = {}
    for model, prices in raw.items():
        where = f"pricing.{model}"
        if not isinstance(prices, dict):
            raise ConfigError(f"{where} must be a mapping")
        values = {}
        for fld in PRICE_FIELDS:
            value = prices.get(fld)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
                raise ConfigError(f"{where}.{fld} must be a non-negative number")
            values[fld] = float(value)
        pricing[str(model)] = ModelPrice(**values)
    return pricing
