"""Adapter for Langfuse generation/trace exports.

Reads a Langfuse export as JSONL (one object per line) or JSON (an array).
Records without a model and a usage object are skipped, so trace-level
rows in a mixed export are ignored automatically.

Field names shifted across Langfuse versions, so both spellings of each
usage counter are accepted:

    input:  usage.input | usage.promptTokens | usage.input_tokens
    output: usage.output | usage.completionTokens | usage.output_tokens
    cache:  usage.cacheReadInputTokens | usage.cache_read_input_tokens
            usage.cacheCreationInputTokens | usage.cache_creation_input_tokens

Repo attribution needs a working directory; Langfuse has no native cwd,
so the convention is ``metadata.cwd`` (set it from your instrumentation).

Privacy: only the allowlisted keys above plus id/timestamps/session ids
are read. ``input``/``output`` at the record level (the prompt and
completion payloads) are never touched.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from . import UsageEvent

SOURCE = "langfuse-export"

INPUT_KEYS = ("input", "promptTokens", "input_tokens", "prompt_tokens")
OUTPUT_KEYS = ("output", "completionTokens", "output_tokens", "completion_tokens")
CACHE_READ_KEYS = ("cacheReadInputTokens", "cache_read_input_tokens")
CACHE_CREATION_KEYS = ("cacheCreationInputTokens", "cache_creation_input_tokens")


def scan(source_config: dict) -> Iterator[UsageEvent]:
    path = Path(source_config["path"]).expanduser()
    for record in _read_records(path):
        event = _extract(record)
        if event is not None:
            yield event


def _read_records(path: Path) -> Iterator[dict]:
    text = path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("["):
        for record in json.loads(text):
            if isinstance(record, dict):
                yield record
        return
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            yield record


def _extract(record: dict) -> UsageEvent | None:
    model = record.get("model")
    usage = record.get("usage")
    record_id = record.get("id")
    ts = record.get("startTime") or record.get("timestamp")
    if not model or not isinstance(usage, dict) or not record_id or not ts:
        return None
    metadata = record.get("metadata")
    cwd = metadata.get("cwd") if isinstance(metadata, dict) else None
    session = record.get("traceId") or record.get("sessionId")
    return UsageEvent(
        source=SOURCE,
        event_key=str(record_id),
        session_id=str(session) if session else None,
        ts=str(ts),
        model=str(model),
        input_tokens=_first_count(usage, INPUT_KEYS),
        output_tokens=_first_count(usage, OUTPUT_KEYS),
        cache_read_tokens=_first_count(usage, CACHE_READ_KEYS),
        cache_creation_tokens=_first_count(usage, CACHE_CREATION_KEYS),
        cwd=str(cwd) if isinstance(cwd, str) and cwd else None,
        git_branch=None,
    )


def _first_count(usage: dict, keys: tuple[str, ...]) -> int:
    for key in keys:
        value = usage.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            return max(value, 0)
    return 0
