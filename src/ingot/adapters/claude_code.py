"""Adapter for Claude Code session transcripts.

Claude Code writes one JSONL file per session under
``~/.claude/projects/<project-dir>/<session-id>.jsonl``. Assistant turns
carry ``.message.usage`` with token counts. A single API response is often
written as several lines (one per content block), all sharing the same
``.message.id`` and the same usage numbers, so events are keyed by message
id and deduplicated in the store.

Privacy: this module reads ONLY the allowlisted fields below. It never
touches ``message.content`` or any other field that can carry conversation
text. The scan is also allowlist-gated at the directory level: a project
directory is read only if its name matches one of the configured include
globs, so unrelated (for example work) projects are never opened.
"""

import fnmatch
import json
from collections.abc import Iterator
from pathlib import Path

from . import UsageEvent

SOURCE = "claude-code"

# The complete set of transcript fields this adapter is allowed to read.
TOP_LEVEL_FIELDS = ("message", "timestamp", "cwd", "gitBranch", "sessionId")
MESSAGE_FIELDS = ("id", "model", "usage")
USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)


def scan(source_config: dict) -> Iterator[UsageEvent]:
    root = Path(source_config["path"]).expanduser()
    include = source_config.get("include", ["*"])
    for project_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if not any(fnmatch.fnmatch(project_dir.name, pat) for pat in include):
            continue
        for transcript in sorted(project_dir.glob("*.jsonl")):
            yield from parse_transcript(transcript)


def parse_transcript(path: Path) -> Iterator[UsageEvent]:
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            event = _extract(record)
            if event is not None:
                yield event


def _extract(record: dict) -> UsageEvent | None:
    if not isinstance(record, dict):
        return None
    message = record.get("message")
    if not isinstance(message, dict):
        return None
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    model = message.get("model")
    message_id = message.get("id")
    ts = record.get("timestamp")
    if not model or not message_id or not ts:
        return None
    if model == "<synthetic>":
        return None
    return UsageEvent(
        source=SOURCE,
        event_key=str(message_id),
        session_id=_opt_str(record.get("sessionId")),
        ts=str(ts),
        model=str(model),
        input_tokens=_count(usage.get("input_tokens")),
        output_tokens=_count(usage.get("output_tokens")),
        cache_read_tokens=_count(usage.get("cache_read_input_tokens")),
        cache_creation_tokens=_count(usage.get("cache_creation_input_tokens")),
        cwd=_opt_str(record.get("cwd")),
        git_branch=_opt_str(record.get("gitBranch")),
    )


def _count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(value, 0)


def _opt_str(value) -> str | None:
    return str(value) if isinstance(value, str) and value else None
