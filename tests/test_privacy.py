"""The privacy guarantee, tested end to end.

Fixture transcripts, Langfuse exports, Codex rollouts, and the synthetic
Cursor / OpenCode databases contain sentinel strings inside every field
that can carry conversation text (user prompts, assistant text, tool
inputs, Langfuse input/output payloads, Cursor bubble text, OpenCode
message parts). After a full scan of all five sources, none of those
sentinels may appear anywhere in the sqlite database file.
"""

import pytest
from conftest import FIXTURES

from ingot import store
from ingot.adapters import claude_code, codex, cursor, langfuse_export, opencode

CONTENT_SENTINELS = [
    b"SENTINEL_USER_PROMPT",
    b"SENTINEL_ASSISTANT_TEXT",
    b"SENTINEL_TOOL_INPUT",
    b"SENTINEL_RESEARCH_QUESTION",
    b"SENTINEL_LANGFUSE_PROMPT",
    b"SENTINEL_LANGFUSE_COMPLETION",
]
ALLOWLIST_SENTINEL = b"WORK_SENTINEL_MUST_NEVER_BE_SCANNED"

PERSONAL_INCLUDE = ["/Users/alice/Development/*"]


@pytest.fixture
def scanned_db(tmp_path, cursor_user_dir, opencode_data_dir):
    db_path = tmp_path / "ingot.db"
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
    store.insert_usage(
        conn,
        codex.scan({"path": str(FIXTURES / "codex" / "sessions"), "include": PERSONAL_INCLUDE}),
    )
    store.insert_usage(
        conn, cursor.scan({"path": str(cursor_user_dir), "include": PERSONAL_INCLUDE})
    )
    store.insert_usage(
        conn, opencode.scan({"path": str(opencode_data_dir), "include": PERSONAL_INCLUDE})
    )
    conn.commit()
    conn.close()
    return db_path


def test_no_conversation_text_reaches_the_store(scanned_db):
    raw = scanned_db.read_bytes()
    for sentinel in CONTENT_SENTINELS:
        assert sentinel not in raw, f"conversation text leaked into the store: {sentinel!r}"


def test_non_allowlisted_project_dirs_are_never_read(scanned_db):
    raw = scanned_db.read_bytes()
    assert ALLOWLIST_SENTINEL not in raw
    conn = store.connect(scanned_db)
    rows = store.fetch_usage(conn)
    # The work transcripts' huge token counts must not be in the totals.
    assert all(r["input_tokens"] < 100000 for r in rows)
    assert all("Work" not in (r["cwd"] or "") for r in rows)


def test_all_sources_contributed_to_the_scan(scanned_db):
    conn = store.connect(scanned_db)
    sources = {r["source"] for r in store.fetch_usage(conn)}
    assert sources == {"claude-code", "langfuse-export", "codex", "cursor", "opencode"}


def test_events_carry_only_numbers_and_routing_metadata(cursor_user_dir, opencode_data_dir):
    scans = [
        claude_code.scan(
            {
                "path": str(FIXTURES / "claude-code"),
                "include": ["-Users-alice-Development-*"],
            }
        ),
        codex.scan({"path": str(FIXTURES / "codex" / "sessions"), "include": PERSONAL_INCLUDE}),
        cursor.scan({"path": str(cursor_user_dir), "include": PERSONAL_INCLUDE}),
        opencode.scan({"path": str(opencode_data_dir), "include": PERSONAL_INCLUDE}),
    ]
    for scan in scans:
        events = list(scan)
        assert events
        for e in events:
            for value in (e.session_id, e.model, e.cwd, e.git_branch, e.ts, e.event_key):
                if value is not None:
                    assert "SENTINEL" not in value
