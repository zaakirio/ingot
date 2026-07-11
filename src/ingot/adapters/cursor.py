"""Adapter for Cursor's local state databases.

Cursor stores composer (agent chat) state under the VS Code-style user dir,
``~/Library/Application Support/Cursor/User`` on macOS. Per-response token
counts live in ``globalStorage/state.vscdb`` as ``cursorDiskKV`` rows keyed
``bubbleId:<composerId>:<bubbleId>``, each a JSON blob with ``tokenCount``
(inputTokens / outputTokens), ``createdAt`` and sometimes
``modelInfo.modelName``. The composer's model and the workspace it belongs
to come from ``composerData:<composerId>`` rows and from each
``workspaceStorage/<id>/state.vscdb``'s composer index, with
``workspaceStorage/<id>/workspace.json`` mapping the workspace to a folder.

Known limitation, documented rather than papered over: only Cursor's older
composer format persists token counts locally. The current agent format
(``agentKv:`` blobs) stores conversation content but no usage telemetry,
and no cache-token or cost fields exist anywhere in the local state, so
cache counters are always 0 and recent agent sessions do not appear.

Privacy: bubble and composer blobs carry conversation text in other keys;
only the allowlisted keys above are extracted. The include globs are a
strict allowlist over workspace folder paths: a non-matching workspace's
``state.vscdb`` is never opened (only its ``workspace.json``, which holds
just the folder path, is read to decide), and bubbles that cannot be
attributed to an allowlisted workspace are dropped. Databases are
snapshot-copied before opening so Cursor's live WAL state is never touched.
"""

import fnmatch
import json
from collections.abc import Iterator
from pathlib import Path

from . import UsageEvent
from ._sqlite import snapshot_connect

SOURCE = "cursor"


def scan(source_config: dict) -> Iterator[UsageEvent]:
    root = Path(source_config["path"]).expanduser()
    include = source_config.get("include", ["*"])
    composer_cwd = _map_composers_to_folders(root / "workspaceStorage", include)
    global_db = root / "globalStorage" / "state.vscdb"
    if not global_db.exists():
        return
    with snapshot_connect(global_db) as conn:
        composer_model = _composer_models(conn, composer_cwd)
        rows = conn.execute(
            "SELECT key, value FROM cursorDiskKV WHERE key LIKE 'bubbleId:%' ORDER BY key"
        )
        for key, value in rows:
            event = _extract(key, value, composer_cwd, composer_model)
            if event is not None:
                yield event


def _map_composers_to_folders(workspace_storage: Path, include: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if not workspace_storage.is_dir():
        return mapping
    for ws_dir in sorted(p for p in workspace_storage.iterdir() if p.is_dir()):
        folder = _workspace_folder(ws_dir / "workspace.json")
        if folder is None:
            continue
        if not any(fnmatch.fnmatch(folder, pat) for pat in include):
            continue
        db = ws_dir / "state.vscdb"
        if not db.exists():
            continue
        for composer_id in _workspace_composer_ids(db):
            mapping[composer_id] = folder
    return mapping


def _workspace_folder(workspace_json: Path) -> str | None:
    try:
        meta = json.loads(workspace_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    folder = meta.get("folder") if isinstance(meta, dict) else None
    if not isinstance(folder, str) or not folder.startswith("file://"):
        return None
    return folder.removeprefix("file://")


def _workspace_composer_ids(db: Path) -> list[str]:
    with snapshot_connect(db) as conn:
        row = conn.execute(
            "SELECT value FROM ItemTable WHERE key = 'composer.composerData'"
        ).fetchone()
    if row is None or not row[0]:
        return []
    try:
        data = json.loads(row[0])
    except json.JSONDecodeError:
        return []
    composers = data.get("allComposers") if isinstance(data, dict) else None
    if not isinstance(composers, list):
        return []
    return [
        c["composerId"]
        for c in composers
        if isinstance(c, dict) and isinstance(c.get("composerId"), str)
    ]


def _composer_models(conn, composer_cwd: dict[str, str]) -> dict[str, str]:
    models: dict[str, str] = {}
    for composer_id in composer_cwd:
        row = conn.execute(
            "SELECT value FROM cursorDiskKV WHERE key = ?", (f"composerData:{composer_id}",)
        ).fetchone()
        if row is None or not row[0]:
            continue
        try:
            data = json.loads(row[0])
        except json.JSONDecodeError:
            continue
        config = data.get("modelConfig") if isinstance(data, dict) else None
        model = config.get("modelName") if isinstance(config, dict) else None
        if isinstance(model, str) and model:
            models[composer_id] = model
    return models


def _extract(key, value, composer_cwd, composer_model) -> UsageEvent | None:
    parts = key.split(":")
    if len(parts) != 3 or not value:
        return None
    composer_id = parts[1]
    cwd = composer_cwd.get(composer_id)
    if cwd is None:
        return None
    try:
        bubble = json.loads(value)
    except json.JSONDecodeError:
        return None
    if not isinstance(bubble, dict):
        return None
    token_count = bubble.get("tokenCount")
    if not isinstance(token_count, dict):
        return None
    input_tokens = _count(token_count.get("inputTokens"))
    output_tokens = _count(token_count.get("outputTokens"))
    if input_tokens + output_tokens == 0:
        return None
    created_at = bubble.get("createdAt")
    if not isinstance(created_at, str) or not created_at:
        return None
    model_info = bubble.get("modelInfo")
    model = model_info.get("modelName") if isinstance(model_info, dict) else None
    if not isinstance(model, str) or not model:
        model = composer_model.get(composer_id)
    if not model:
        return None
    return UsageEvent(
        source=SOURCE,
        event_key=f"{composer_id}:{parts[2]}",
        session_id=composer_id,
        ts=created_at,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_tokens=0,
        cache_creation_tokens=0,
        cwd=cwd,
        git_branch=None,
    )


def _count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(value, 0)
