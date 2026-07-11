import json
import sqlite3
import subprocess
from pathlib import Path

import pytest

from ingot import config

FIXTURES = Path(__file__).parent / "fixtures"


def git(repo: Path, *args: str, env: dict | None = None) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def commit(repo: Path, message: str, when: str, files: dict[str, str]) -> None:
    import os

    for rel, content in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    env = os.environ | {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    git(repo, "commit", "-m", message, env=env)


@pytest.fixture
def demo_repo(tmp_path: Path) -> Path:
    """A git repo with source, test, docs commits and one revert."""
    import os

    repo = tmp_path / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Alice")
    git(repo, "config", "user.email", "alice@example.com")
    commit(
        repo,
        "Add parser",
        "2026-07-01T10:00:00+00:00",
        {"src/parser.py": "def parse():\n    return 1\n" * 5},
    )
    commit(
        repo,
        "Add parser tests",
        "2026-07-01T12:00:00+00:00",
        {"tests/test_parser.py": "def test_parse():\n    assert True\n"},
    )
    commit(
        repo,
        "Document the parser",
        "2026-07-02T09:00:00+00:00",
        {"docs/parser.md": "# Parser\n", "README.md": "readme\n"},
    )
    bad = repo / "src" / "bad.py"
    commit(repo, "Add bad idea", "2026-07-03T09:00:00+00:00", {"src/bad.py": "broken = True\n"})
    sha = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    env = os.environ | {
        "GIT_AUTHOR_DATE": "2026-07-03T11:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-07-03T11:00:00+00:00",
    }
    git(repo, "revert", "--no-edit", sha, env=env)
    assert not bad.exists()
    repo.joinpath(".revert_target").write_text(sha)
    return repo


@pytest.fixture
def cursor_user_dir(tmp_path: Path) -> Path:
    """A synthetic Cursor User dir: global + workspace state.vscdb files.

    One demo workspace (allowlisted in tests) and one work workspace whose
    contents must never reach the store. Sentinels are planted in every
    text-bearing field.
    """
    user = tmp_path / "cursor-user"
    global_storage = user / "globalStorage"
    global_storage.mkdir(parents=True)

    def make_workspace(ws_id: str, folder: str, composer_ids: list[str], marker: str) -> None:
        ws = user / "workspaceStorage" / ws_id
        ws.mkdir(parents=True)
        (ws / "workspace.json").write_text(json.dumps({"folder": f"file://{folder}"}))
        conn = sqlite3.connect(ws / "state.vscdb")
        conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value BLOB)")
        conn.execute(
            "INSERT INTO ItemTable VALUES ('composer.composerData', ?)",
            (
                json.dumps(
                    {
                        "allComposers": [
                            {"composerId": cid, "name": f"{marker} composer title"}
                            for cid in composer_ids
                        ]
                    }
                ),
            ),
        )
        conn.commit()
        conn.close()

    make_workspace("ws-demo", "/Users/alice/Development/demo", ["comp-demo"], "SENTINEL_USER_PROMPT")
    make_workspace(
        "ws-work", "/Users/alice/Work/payments", ["comp-work"], "WORK_SENTINEL_MUST_NEVER_BE_SCANNED"
    )

    def bubble(token_count, created_at, model_info, text):
        return json.dumps(
            {
                "tokenCount": token_count,
                "createdAt": created_at,
                "modelInfo": model_info,
                "text": text,
                "richText": text,
                "type": 2,
            }
        )

    conn = sqlite3.connect(global_storage / "state.vscdb")
    conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value BLOB)")
    conn.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value BLOB)")
    rows = [
        (
            "bubbleId:comp-demo:bub-1",
            bubble(
                {"inputTokens": 1000, "outputTokens": 200},
                "2026-07-01T09:00:10.000Z",
                {"modelName": "gemini-3-pro-preview"},
                "SENTINEL_ASSISTANT_TEXT bubble one",
            ),
        ),
        (
            "bubbleId:comp-demo:bub-2",
            bubble(
                {"inputTokens": 500, "outputTokens": 50},
                "2026-07-01T09:05:00.000Z",
                None,
                "SENTINEL_ASSISTANT_TEXT bubble two",
            ),
        ),
        (
            "bubbleId:comp-demo:bub-3",
            bubble(
                {"inputTokens": 0, "outputTokens": 0},
                "2026-07-01T09:06:00.000Z",
                None,
                "SENTINEL_USER_PROMPT zero-token user bubble",
            ),
        ),
        (
            "bubbleId:comp-work:bub-1",
            bubble(
                {"inputTokens": 999999, "outputTokens": 999999},
                "2026-07-02T14:00:00.000Z",
                {"modelName": "work-model"},
                "WORK_SENTINEL_MUST_NEVER_BE_SCANNED confidential",
            ),
        ),
        (
            "composerData:comp-demo",
            json.dumps(
                {
                    "composerId": "comp-demo",
                    "modelConfig": {"modelName": "gemini-3-pro", "maxMode": False},
                    "name": "SENTINEL_USER_PROMPT demo composer",
                    "text": "SENTINEL_USER_PROMPT draft prompt",
                }
            ),
        ),
        (
            "composerData:comp-work",
            json.dumps(
                {
                    "composerId": "comp-work",
                    "modelConfig": {"modelName": "work-model"},
                    "name": "WORK_SENTINEL_MUST_NEVER_BE_SCANNED",
                }
            ),
        ),
        # The current agent format: hex-encoded content blobs, no usage telemetry.
        (
            "agentKv:blob:00aa",
            json.dumps({"role": "user", "content": "SENTINEL_USER_PROMPT agent blob"})
            .encode()
            .hex(),
        ),
    ]
    conn.executemany("INSERT INTO cursorDiskKV VALUES (?, ?)", rows)
    conn.commit()
    conn.close()
    return user


@pytest.fixture
def opencode_data_dir(tmp_path: Path) -> Path:
    """A synthetic OpenCode data dir holding opencode.db.

    Message text lives in the part table, which the adapter must never
    query. One work session must be excluded by the include allowlist.
    """
    data_dir = tmp_path / "opencode-data"
    data_dir.mkdir()
    conn = sqlite3.connect(data_dir / "opencode.db")
    conn.executescript(
        """
        CREATE TABLE session (id TEXT PRIMARY KEY, project_id TEXT, directory TEXT,
                              title TEXT, time_created INTEGER);
        CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT,
                              time_created INTEGER, data TEXT);
        CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, data TEXT);
        """
    )
    conn.execute(
        "INSERT INTO session VALUES ('ses_demo', 'proj_demo', '/Users/alice/Development/demo',"
        " 'SENTINEL_USER_PROMPT session title', 1782291600000)"
    )
    conn.execute(
        "INSERT INTO session VALUES ('ses_work', 'proj_work', '/Users/alice/Work/payments',"
        " 'WORK_SENTINEL_MUST_NEVER_BE_SCANNED', 1782378000000)"
    )

    def message(role, model, tokens, created, cwd=None):
        data = {"role": role, "time": {"created": created}}
        if role == "assistant":
            data.update(
                {
                    "modelID": model,
                    "providerID": "anthropic",
                    "tokens": tokens,
                    "cost": 0,
                    "finish": "stop",
                }
            )
            if cwd:
                data["path"] = {"cwd": cwd, "root": cwd}
        return json.dumps(data)

    messages = [
        # path.cwd wins over the session directory.
        (
            "msg_demo_1",
            "ses_demo",
            message(
                "assistant",
                "claude-opus-4-6",
                {"input": 12, "output": 311, "reasoning": 0, "cache": {"read": 48204, "write": 5555}},
                1782291610000,
                cwd="/Users/alice/Development/demo/sub",
            ),
        ),
        # No path field: falls back to the session directory.
        (
            "msg_demo_2",
            "ses_demo",
            message(
                "assistant",
                "gpt-5.3-codex",
                {"input": 900, "output": 120, "reasoning": 40, "cache": {"read": 0, "write": 0}},
                1782291670000,
            ),
        ),
        # Aborted response: all-zero tokens, must be skipped.
        (
            "msg_demo_3",
            "ses_demo",
            message(
                "assistant",
                "claude-opus-4-6",
                {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}},
                1782291680000,
            ),
        ),
        ("msg_demo_4", "ses_demo", message("user", None, None, 1782291600000)),
        (
            "msg_work_1",
            "ses_work",
            message(
                "assistant",
                "claude-opus-4-6",
                {"input": 999999, "output": 999999, "reasoning": 0, "cache": {"read": 0, "write": 0}},
                1782378010000,
            ),
        ),
    ]
    for mid, sid, data in messages:
        conn.execute("INSERT INTO message VALUES (?, ?, 0, ?)", (mid, sid, data))
    parts = [
        ("prt_1", "msg_demo_4", "ses_demo", json.dumps({"type": "text", "text": "SENTINEL_USER_PROMPT hello"})),
        ("prt_2", "msg_demo_1", "ses_demo", json.dumps({"type": "text", "text": "SENTINEL_ASSISTANT_TEXT reply"})),
        ("prt_3", "msg_work_1", "ses_work", json.dumps({"type": "text", "text": "WORK_SENTINEL_MUST_NEVER_BE_SCANNED"})),
    ]
    conn.executemany("INSERT INTO part VALUES (?, ?, ?, ?)", parts)
    conn.commit()
    conn.close()
    return data_dir


def make_config(repos: list[config.Repo] | None = None, window: str = "day") -> config.Config:
    return config.Config(
        sources=[],
        repos=repos or [config.Repo(path="/Users/alice/Development/demo", name="demo")],
        window=window,
        pricing={
            "claude-sonnet-4-6": config.ModelPrice(
                input=3.0, output=15.0, cache_read=0.30, cache_write=3.75
            ),
            "claude-opus-4-8": config.ModelPrice(
                input=5.0, output=25.0, cache_read=0.50, cache_write=6.25
            ),
        },
    )
