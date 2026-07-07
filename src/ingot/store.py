"""SQLite store for normalized usage events and commits.

The store holds telemetry only: token counts and routing metadata.
Prices are applied at report time, so a pricing change never requires a
rescan. Usage events are deduplicated on (source, event_key) because
Claude Code writes one JSONL line per content block and resumed sessions
replay earlier lines into new files.
"""

import sqlite3
from collections.abc import Iterable
from pathlib import Path

from .adapters import UsageEvent
from .gitlog import Commit

SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_events (
    source TEXT NOT NULL,
    event_key TEXT NOT NULL,
    session_id TEXT,
    ts TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cache_read_tokens INTEGER NOT NULL,
    cache_creation_tokens INTEGER NOT NULL,
    cwd TEXT,
    git_branch TEXT,
    PRIMARY KEY (source, event_key)
);

CREATE TABLE IF NOT EXISTS commits (
    repo TEXT NOT NULL,
    hash TEXT NOT NULL,
    author TEXT NOT NULL,
    ts TEXT NOT NULL,
    files_changed INTEGER NOT NULL,
    insertions INTEGER NOT NULL,
    deletions INTEGER NOT NULL,
    touches_tests INTEGER NOT NULL,
    touches_docs INTEGER NOT NULL,
    touches_source INTEGER NOT NULL,
    is_revert INTEGER NOT NULL,
    reverted_hash TEXT,
    PRIMARY KEY (repo, hash)
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def insert_usage(conn: sqlite3.Connection, events: Iterable[UsageEvent]) -> int:
    inserted = 0
    with conn:
        for e in events:
            cur = conn.execute(
                """INSERT OR IGNORE INTO usage_events
                   (source, event_key, session_id, ts, model, input_tokens,
                    output_tokens, cache_read_tokens, cache_creation_tokens,
                    cwd, git_branch)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    e.source,
                    e.event_key,
                    e.session_id,
                    e.ts,
                    e.model,
                    e.input_tokens,
                    e.output_tokens,
                    e.cache_read_tokens,
                    e.cache_creation_tokens,
                    e.cwd,
                    e.git_branch,
                ),
            )
            inserted += cur.rowcount
    return inserted


def replace_commits(conn: sqlite3.Connection, repo_name: str, commits: Iterable[Commit]) -> int:
    with conn:
        conn.execute("DELETE FROM commits WHERE repo = ?", (repo_name,))
        count = 0
        for c in commits:
            conn.execute(
                """INSERT INTO commits
                   (repo, hash, author, ts, files_changed, insertions, deletions,
                    touches_tests, touches_docs, touches_source, is_revert, reverted_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    repo_name,
                    c.hash,
                    c.author,
                    c.ts,
                    c.files_changed,
                    c.insertions,
                    c.deletions,
                    int(c.touches_tests),
                    int(c.touches_docs),
                    int(c.touches_source),
                    int(c.is_revert),
                    c.reverted_hash,
                ),
            )
            count += 1
    return count


def fetch_usage(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM usage_events ORDER BY ts").fetchall()
    return [dict(r) for r in rows]


def fetch_commits(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM commits ORDER BY ts").fetchall()
    return [dict(r) for r in rows]
