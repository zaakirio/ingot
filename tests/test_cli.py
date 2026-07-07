import json

import yaml
from conftest import FIXTURES

from ingot import cli


def write_config(tmp_path, demo_repo):
    cfg = {
        "sources": [
            {
                "type": "claude-code",
                "path": str(FIXTURES / "claude-code"),
                "include": ["-Users-alice-Development-*"],
            },
            {"type": "langfuse-export", "path": str(FIXTURES / "langfuse" / "generations.jsonl")},
        ],
        # The fixture transcripts use cwd /Users/alice/Development/demo, which
        # does not exist here. Attribution matches on that prefix while the
        # commit scan reads the temp git repo; both map to the name "demo",
        # so usage and commits join under one label.
        "repos": [
            {"path": "/Users/alice/Development/demo", "name": "demo"},
            {"path": str(demo_repo), "name": "demo"},
        ],
        "attribution": {"window": "day"},
        "pricing": {
            "claude-sonnet-4-6": {"input": 3.0, "output": 15.0, "cache_read": 0.3, "cache_write": 3.75},
            "claude-opus-4-8": {"input": 5.0, "output": 25.0, "cache_read": 0.5, "cache_write": 6.25},
            "claude-haiku-4-5": {"input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write": 1.25},
        },
    }
    path = tmp_path / "ingot.yaml"
    path.write_text(yaml.safe_dump(cfg))
    return path


def test_scan_report_html_end_to_end(tmp_path, demo_repo, capsys):
    cfg_path = write_config(tmp_path, demo_repo)
    db = tmp_path / "ingot.db"

    assert cli.main(["scan", "-c", str(cfg_path), "--db", str(db)]) == 0
    out = capsys.readouterr().out
    assert "claude-code" in out and "new usage events" in out

    json_out = tmp_path / "report.json"
    assert (
        cli.main(
            ["report", "-c", str(cfg_path), "--db", str(db), "--format", "json", "--out", str(json_out)]
        )
        == 0
    )
    data = json.loads(json_out.read_text())
    assert data["totals"]["events"] == 6  # 3 claude-code + 3 langfuse
    assert data["by_repo"]["demo"]["events"] == 4
    # 5 commits in the temp repo, 3 inside the usage period (07-01 .. 07-02).
    assert data["by_repo"]["demo"]["commits"] == 3

    assert cli.main(["report", "-c", str(cfg_path), "--db", str(db)]) == 0
    md = capsys.readouterr().out
    assert "# Ingot report" in md
    assert "Unattributed spend" in md

    html_out = tmp_path / "report.html"
    assert cli.main(["html", "-c", str(cfg_path), "--db", str(db), "--out", str(html_out)]) == 0
    html = html_out.read_text()
    assert "<!doctype html>" in html
    assert "What did the tokens buy?" in html
    assert "SENTINEL" not in html
    assert "http" not in html.replace("https://github.com/zaakirio/ingot", "")


def test_bad_config_exits_2(tmp_path):
    bad = tmp_path / "ingot.yaml"
    bad.write_text("sources: []\n")
    assert cli.main(["report", "-c", str(bad)]) == 2
