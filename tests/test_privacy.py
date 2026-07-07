"""The privacy guarantee, tested end to end.

Fixture transcripts and Langfuse exports contain sentinel strings inside
every field that can carry conversation text (user prompts, assistant
text, tool inputs, Langfuse input/output payloads). After a full scan,
none of those sentinels may appear anywhere in the sqlite database file.
"""

from conftest import FIXTURES

from ingot import store
from ingot.adapters import claude_code, langfuse_export

CONTENT_SENTINELS = [
    b"SENTINEL_USER_PROMPT",
    b"SENTINEL_ASSISTANT_TEXT",
    b"SENTINEL_TOOL_INPUT",
    b"SENTINEL_RESEARCH_QUESTION",
    b"SENTINEL_LANGFUSE_PROMPT",
    b"SENTINEL_LANGFUSE_COMPLETION",
]
ALLOWLIST_SENTINEL = b"WORK_SENTINEL_MUST_NEVER_BE_SCANNED"


def _scan_all(db_path):
    conn = store.connect(db_path)
    store.insert_usage(
        conn,
        claude_code.scan(
            {
                "path": str(FIXTURES / "claude-code"),
                "include": ["-Users-alice-Development-*"],
            }
        ),
    )
    store.insert_usage(
        conn, langfuse_export.scan({"path": str(FIXTURES / "langfuse" / "generations.jsonl")})
    )
    conn.commit()
    conn.close()
    return db_path


def test_no_conversation_text_reaches_the_store(tmp_path):
    db_path = _scan_all(tmp_path / "ingot.db")
    raw = db_path.read_bytes()
    for sentinel in CONTENT_SENTINELS:
        assert sentinel not in raw, f"conversation text leaked into the store: {sentinel!r}"


def test_non_allowlisted_project_dirs_are_never_read(tmp_path):
    db_path = _scan_all(tmp_path / "ingot.db")
    raw = db_path.read_bytes()
    assert ALLOWLIST_SENTINEL not in raw
    conn = store.connect(db_path)
    rows = store.fetch_usage(conn)
    # The work transcript's huge token counts must not be in the totals.
    assert all(r["input_tokens"] < 100000 for r in rows)
    assert all("Work" not in (r["cwd"] or "") for r in rows)


def test_events_carry_only_numbers_and_routing_metadata():
    events = list(
        claude_code.scan(
            {
                "path": str(FIXTURES / "claude-code"),
                "include": ["-Users-alice-Development-*"],
            }
        )
    )
    assert events
    for e in events:
        for value in (e.session_id, e.model, e.cwd, e.git_branch, e.ts, e.event_key):
            if value is not None:
                assert "SENTINEL" not in value
