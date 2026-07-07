from conftest import FIXTURES

from ingot import store
from ingot.adapters import claude_code, langfuse_export

DEMO_SOURCE = {
    "type": "claude-code",
    "path": str(FIXTURES / "claude-code"),
    "include": ["-Users-alice-Development-*"],
}


def test_claude_code_extracts_usage_and_metadata():
    events = list(claude_code.scan(DEMO_SOURCE))
    e = next(ev for ev in events if ev.event_key == "msg_demo_001")
    assert e.model == "claude-sonnet-4-6"
    assert e.input_tokens == 1000
    assert e.output_tokens == 200
    assert e.cache_read_tokens == 5000
    assert e.cache_creation_tokens == 400
    assert e.cwd == "/Users/alice/Development/demo"
    assert e.git_branch == "main"
    assert e.session_id == "11111111-aaaa-bbbb-cccc-000000000001"
    assert e.ts == "2026-07-01T09:00:10.000Z"


def test_claude_code_skips_synthetic_and_non_usage_lines():
    events = list(claude_code.scan(DEMO_SOURCE))
    models = {e.model for e in events}
    assert "<synthetic>" not in models
    # 2 real messages in session 1 (one duplicated across lines) + 1 in session 2.
    assert len(events) == 4  # msg_demo_001 appears twice before store-level dedupe


def test_store_dedupes_duplicate_message_ids(tmp_path):
    conn = store.connect(tmp_path / "t.db")
    events = list(claude_code.scan(DEMO_SOURCE))
    inserted = store.insert_usage(conn, events)
    assert inserted == 3
    # Second scan inserts nothing new.
    assert store.insert_usage(conn, claude_code.scan(DEMO_SOURCE)) == 0
    rows = store.fetch_usage(conn)
    assert len(rows) == 3
    assert sum(r["input_tokens"] for r in rows) == 1000 + 300 + 500


def test_claude_code_include_globs_are_a_strict_allowlist():
    events = list(claude_code.scan(DEMO_SOURCE))
    assert all("/Work/" not in (e.cwd or "") for e in events)
    keys = {e.event_key for e in events}
    assert "msg_work_001" not in keys


def test_langfuse_parses_both_usage_key_styles():
    events = list(
        langfuse_export.scan({"path": str(FIXTURES / "langfuse" / "generations.jsonl")})
    )
    by_key = {e.event_key: e for e in events}
    assert set(by_key) == {"gen-001", "gen-002", "gen-003"}

    legacy = by_key["gen-001"]
    assert legacy.input_tokens == 2000
    assert legacy.output_tokens == 400
    assert legacy.cwd == "/Users/alice/Development/demo"
    assert legacy.session_id == "trace-a"

    modern = by_key["gen-002"]
    assert modern.input_tokens == 100
    assert modern.output_tokens == 50
    assert modern.cache_read_tokens == 900
    assert modern.cache_creation_tokens == 30

    snake = by_key["gen-003"]
    assert snake.input_tokens == 10
    assert snake.output_tokens == 20
    assert snake.cwd is None
    assert snake.session_id == "sess-b"


def test_langfuse_skips_records_without_model_or_usage():
    events = list(
        langfuse_export.scan({"path": str(FIXTURES / "langfuse" / "generations.jsonl")})
    )
    assert "trace-a" not in {e.event_key for e in events}
