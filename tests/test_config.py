import pytest

from ingot import config

VALID = {
    "sources": [
        {"type": "claude-code", "path": "~/.claude/projects", "include": ["-Users-me-*"]},
        {"type": "langfuse-export", "path": "./traces.jsonl"},
    ],
    "repos": ["~/Development/demo", {"path": "/x/y/crucible", "name": "crucible"}],
    "attribution": {"window": "day"},
    "pricing": {
        "claude-sonnet-4-6": {
            "input": 3.0,
            "output": 15.0,
            "cache_read": 0.30,
            "cache_write": 3.75,
        }
    },
}


def test_valid_config_parses():
    cfg = config.parse(VALID)
    assert cfg.window == "day"
    assert [s["type"] for s in cfg.sources] == ["claude-code", "langfuse-export"]
    assert cfg.repos[0].name == "demo"
    assert cfg.repos[0].path.endswith("/Development/demo")
    assert cfg.repos[1].name == "crucible"
    assert cfg.pricing["claude-sonnet-4-6"].cache_write == 3.75


def test_window_defaults_to_day():
    raw = {k: v for k, v in VALID.items() if k != "attribution"}
    assert config.parse(raw).window == "day"


def _invalid(mutate):
    raw = {
        "sources": [dict(s) for s in VALID["sources"]],
        "repos": list(VALID["repos"]),
        "attribution": dict(VALID["attribution"]),
        "pricing": {m: dict(p) for m, p in VALID["pricing"].items()},
    }
    mutate(raw)
    with pytest.raises(config.ConfigError):
        config.parse(raw)


def test_missing_sources_rejected():
    _invalid(lambda raw: raw.pop("sources"))


def test_unknown_source_type_rejected():
    _invalid(lambda raw: raw["sources"][0].update(type="datadog"))


def test_source_without_path_rejected():
    _invalid(lambda raw: raw["sources"][0].pop("path"))


def test_bad_include_rejected():
    _invalid(lambda raw: raw["sources"][0].update(include="not-a-list"))


def test_empty_repos_rejected():
    _invalid(lambda raw: raw.update(repos=[]))


def test_bad_window_rejected():
    _invalid(lambda raw: raw.update(attribution={"window": "fortnight"}))


def test_negative_price_rejected():
    _invalid(lambda raw: raw["pricing"]["claude-sonnet-4-6"].update(input=-1))


def test_missing_price_field_rejected():
    _invalid(lambda raw: raw["pricing"]["claude-sonnet-4-6"].pop("cache_read"))


def test_missing_pricing_rejected():
    _invalid(lambda raw: raw.pop("pricing"))


def test_load_missing_file(tmp_path):
    with pytest.raises(config.ConfigError):
        config.load(tmp_path / "nope.yaml")


def test_load_roundtrip(tmp_path):
    import yaml

    path = tmp_path / "ingot.yaml"
    path.write_text(yaml.safe_dump(VALID))
    cfg = config.load(path)
    assert cfg.repos[1].name == "crucible"
