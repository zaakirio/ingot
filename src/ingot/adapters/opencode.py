"""Adapter for the OpenCode SQLite store.

OpenCode keeps everything in ``~/.local/share/opencode/opencode.db``.
Assistant rows in the ``message`` table carry a JSON blob with ``modelID``,
``providerID``, ``tokens`` (input / output / reasoning / cache.read /
cache.write), ``time.created`` (epoch ms) and ``path.cwd``. Message text
lives in the separate ``part`` table, which is never queried.

Token mapping follows the provider convention OpenCode stores verbatim:
``tokens.input`` excludes cached prompt tokens (cache reads and writes are
reported separately) and ``tokens.output`` already includes reasoning
tokens, so ``tokens.reasoning`` is an informational subset and is not added
on top. Rows whose token counts are all zero (aborted or failed responses)
are skipped. OpenCode also stores its own ``cost`` field, but it is zero
for subscription-billed providers, so ingot ignores it and prices from the
config table like every other source.

Privacy: the query touches only ``message`` (allowlisted JSON keys: role,
modelID, tokens, time.created, path.cwd) and ``session`` (id -> directory,
used as the cwd fallback). The include globs are matched against the
resolved cwd; non-matching messages are dropped. The live database is
snapshot-copied before opening so its WAL state is never touched.
"""

import fnmatch
import json
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from . import UsageEvent
from ._sqlite import snapshot_connect

SOURCE = "opencode"


def scan(source_config: dict) -> Iterator[UsageEvent]:
    path = Path(source_config["path"]).expanduser()
    db = path / "opencode.db" if path.is_dir() else path
    if not db.exists():
        return
    include = source_config.get("include", ["*"])
    with snapshot_connect(db) as conn:
        session_dir = {
            sid: directory
            for sid, directory in conn.execute("SELECT id, directory FROM session")
        }
        rows = conn.execute("SELECT id, session_id, data FROM message ORDER BY id")
        for message_id, session_id, data in rows:
            event = _extract(message_id, session_id, data, session_dir, include)
            if event is not None:
                yield event


def _extract(message_id, session_id, data, session_dir, include) -> UsageEvent | None:
    try:
        record = json.loads(data)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(record, dict) or record.get("role") != "assistant":
        return None
    model = record.get("modelID")
    tokens = record.get("tokens")
    time_info = record.get("time")
    created = time_info.get("created") if isinstance(time_info, dict) else None
    if not model or not isinstance(tokens, dict) or not isinstance(created, (int, float)):
        return None
    path = record.get("path")
    cwd = path.get("cwd") if isinstance(path, dict) else None
    if not isinstance(cwd, str) or not cwd:
        cwd = session_dir.get(session_id)
    if not any(fnmatch.fnmatch(cwd or "", pat) for pat in include):
        return None
    cache = tokens.get("cache")
    if not isinstance(cache, dict):
        cache = {}
    input_tokens = _count(tokens.get("input"))
    output_tokens = _count(tokens.get("output"))
    cache_read = _count(cache.get("read"))
    cache_write = _count(cache.get("write"))
    if input_tokens + output_tokens + cache_read + cache_write == 0:
        return None
    ts = datetime.fromtimestamp(created / 1000, tz=timezone.utc).isoformat()
    return UsageEvent(
        source=SOURCE,
        event_key=str(message_id),
        session_id=str(session_id) if session_id else None,
        ts=ts,
        model=str(model),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_tokens=cache_read,
        cache_creation_tokens=cache_write,
        cwd=cwd,
        git_branch=None,
    )


def _count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(int(value), 0)
