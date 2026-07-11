"""Adapter for Codex CLI session rollouts.

Codex CLI writes one JSONL rollout per session under
``~/.codex/sessions/<yyyy>/<mm>/<dd>/rollout-*.jsonl`` (older versions used
``~/.codex/archived_sessions/``). The first line is a ``session_meta`` record
carrying the session id, working directory, and git branch. Each turn opens
with a ``turn_context`` record carrying the model, and every API response is
followed by an ``event_msg`` of payload type ``token_count`` whose
``info.last_token_usage`` holds the per-response numbers.

OpenAI-convention mapping: ``input_tokens`` includes the cached prompt, so
fresh input is ``input_tokens - cached_input_tokens`` and the cached part is
reported as cache reads. ``output_tokens`` already includes reasoning tokens
(``reasoning_output_tokens`` is an informational subset, not added on top).
Codex has no cache-write concept, so cache_creation is always 0.

Privacy: only the allowlisted fields above are read. ``response_item`` lines
and message payloads (which carry conversation text) are never extracted.
Rollouts are laid out by date, not by project, so the allowlist gates on the
``session_meta`` working directory: if it matches no include glob, the rest
of the file is never parsed. ``~/.codex/history.jsonl`` contains raw prompt
text and is deliberately not an input to this adapter.
"""

import fnmatch
import json
from collections.abc import Iterator
from pathlib import Path

from . import UsageEvent

SOURCE = "codex"


def scan(source_config: dict) -> Iterator[UsageEvent]:
    root = Path(source_config["path"]).expanduser()
    include = source_config.get("include", ["*"])
    for rollout in sorted(root.rglob("*.jsonl")):
        yield from parse_rollout(rollout, include)


def parse_rollout(path: Path, include: list[str]) -> Iterator[UsageEvent]:
    session_id = None
    cwd = None
    git_branch = None
    model = None
    matched = False
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            payload = record.get("payload")
            if not isinstance(payload, dict):
                continue
            kind = record.get("type")
            if kind == "session_meta":
                session_id = _opt_str(payload.get("id"))
                cwd = _opt_str(payload.get("cwd"))
                git = payload.get("git")
                if isinstance(git, dict):
                    git_branch = _opt_str(git.get("branch"))
                matched = any(fnmatch.fnmatch(cwd or "", pat) for pat in include)
                if not matched:
                    return
            elif kind == "turn_context":
                model = _opt_str(payload.get("model")) or model
                cwd = _opt_str(payload.get("cwd")) or cwd
            elif kind == "event_msg" and payload.get("type") == "token_count":
                if not matched:
                    continue
                event = _extract(payload, record.get("timestamp"), lineno,
                                 session_id, cwd, git_branch, model)
                if event is not None:
                    yield event


def _extract(payload, ts, lineno, session_id, cwd, git_branch, model) -> UsageEvent | None:
    info = payload.get("info")
    last = info.get("last_token_usage") if isinstance(info, dict) else None
    if not isinstance(last, dict) or not model or not session_id or not ts:
        return None
    input_total = _count(last.get("input_tokens"))
    cached = min(_count(last.get("cached_input_tokens")), input_total)
    return UsageEvent(
        source=SOURCE,
        event_key=f"{session_id}:{lineno}",
        session_id=session_id,
        ts=str(ts),
        model=model,
        input_tokens=input_total - cached,
        output_tokens=_count(last.get("output_tokens")),
        cache_read_tokens=cached,
        cache_creation_tokens=0,
        cwd=cwd,
        git_branch=git_branch,
    )


def _count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(value, 0)


def _opt_str(value) -> str | None:
    return str(value) if isinstance(value, str) and value else None
