"""Usage adapters.

An adapter turns some vendor-specific usage telemetry into a stream of
UsageEvent records. Adding a new source means writing one module with a
``scan(source_config) -> Iterator[UsageEvent]`` function and registering it
in ADAPTERS.

Privacy contract: an adapter may extract numeric usage fields and routing
metadata (timestamps, model ids, session ids, working directories, branch
names) and NOTHING else. Prompt or completion text must never be read into
a UsageEvent. This is enforced by construction (adapters only touch
allowlisted keys) and by tests/test_privacy.py.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class UsageEvent:
    source: str
    event_key: str
    session_id: str | None
    ts: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    cwd: str | None
    git_branch: str | None


def get_adapter(source_type: str):
    from . import claude_code, codex, cursor, langfuse_export, opencode

    adapters = {
        "claude-code": claude_code.scan,
        "codex": codex.scan,
        "cursor": cursor.scan,
        "langfuse-export": langfuse_export.scan,
        "opencode": opencode.scan,
    }
    return adapters[source_type]
