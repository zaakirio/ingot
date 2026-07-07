"""Join rules: attribute usage to repos and bucket time into windows.

Attribution is by working-directory prefix: a usage event belongs to the
configured repo whose path is the longest prefix of the event's cwd
(with a path-boundary check, so /a/repo never claims /a/repo2). Events
whose cwd matches no configured repo stay unattributed, and that spend
is reported, not hidden.

Deliverables are commits authored inside the same time window (bucket)
as the usage.
"""

import os
from datetime import datetime, timezone

from .config import Repo


def attribute_repo(cwd: str | None, repos: list[Repo]) -> str | None:
    if not cwd:
        return None
    cwd = os.path.normpath(cwd)
    best: Repo | None = None
    for repo in repos:
        if cwd == repo.path or cwd.startswith(repo.path + os.sep):
            if best is None or len(repo.path) > len(best.path):
                best = repo
    return best.name if best else None


def bucket(ts: str, window: str) -> str:
    dt = parse_ts(ts)
    if window == "week":
        year, week, _ = dt.isocalendar()
        return f"{year}-W{week:02d}"
    return dt.strftime("%Y-%m-%d")


def parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
