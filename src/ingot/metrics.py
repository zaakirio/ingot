"""Compute the token:deliverable metrics from stored usage and commits.

All money is USD. Costs are computed at report time from the pricing
table in the config, so stored telemetry never needs rescanning when
prices change. Events with a model missing from the pricing table are
counted at zero cost and surfaced in ``unpriced_models`` instead of
being silently priced wrong.
"""

from collections import defaultdict

from .config import Config
from .join import attribute_repo, bucket


def cost_usd(row: dict, config: Config) -> float:
    price = config.pricing.get(row["model"])
    if price is None:
        return 0.0
    return (
        row["input_tokens"] * price.input
        + row["output_tokens"] * price.output
        + row["cache_read_tokens"] * price.cache_read
        + row["cache_creation_tokens"] * price.cache_write
    ) / 1_000_000


def total_tokens(row: dict) -> int:
    return (
        row["input_tokens"]
        + row["output_tokens"]
        + row["cache_read_tokens"]
        + row["cache_creation_tokens"]
    )


def compute(usage: list[dict], commits: list[dict], config: Config) -> dict:
    window = config.window
    for row in usage:
        row["_bucket"] = bucket(row["ts"], window)
        row["_repo"] = attribute_repo(row["cwd"], config.repos)
        row["_cost"] = cost_usd(row, config)

    buckets = sorted({row["_bucket"] for row in usage})
    period = {"start": buckets[0], "end": buckets[-1]} if buckets else None

    for c in commits:
        c["_bucket"] = bucket(c["ts"], window)
        c["_in_period"] = bool(period) and period["start"] <= c["_bucket"] <= period["end"]

    result = {
        "window": window,
        "period": period,
        "totals": _totals(usage, commits),
        "by_model": _by_model(usage),
        "by_repo": _by_repo(usage, commits, config),
        "trend": _trend(usage, commits, window),
        "cache": _cache(usage, config),
        "unattributed": _unattributed(usage, commits),
        "sessions": _sessions(usage, commits),
        "unpriced_models": sorted(
            {row["model"] for row in usage if row["model"] not in config.pricing}
        ),
    }
    return result


def _totals(usage: list[dict], commits: list[dict]) -> dict:
    in_period = [c for c in commits if c["_in_period"]]
    return {
        "events": len(usage),
        "input_tokens": sum(r["input_tokens"] for r in usage),
        "output_tokens": sum(r["output_tokens"] for r in usage),
        "cache_read_tokens": sum(r["cache_read_tokens"] for r in usage),
        "cache_creation_tokens": sum(r["cache_creation_tokens"] for r in usage),
        "total_tokens": sum(total_tokens(r) for r in usage),
        "cost_usd": sum(r["_cost"] for r in usage),
        "commits": len(in_period),
        "commits_all_time": len(commits),
    }


def _by_model(usage: list[dict]) -> dict:
    out: dict[str, dict] = {}
    for row in usage:
        m = out.setdefault(
            row["model"],
            {
                "events": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_read_tokens": 0,
                "cache_creation_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
            },
        )
        m["events"] += 1
        for key in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens"):
            m[key] += row[key]
        m["total_tokens"] += total_tokens(row)
        m["cost_usd"] += row["_cost"]
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["cost_usd"]))


def _by_repo(usage: list[dict], commits: list[dict], config: Config) -> dict:
    out: dict[str, dict] = {}
    for repo in config.repos:
        out[repo.name] = {
            "events": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
            "commits": 0,
            "insertions": 0,
            "deletions": 0,
            "test_commits": 0,
            "docs_commits": 0,
            "source_commits": 0,
            "reverts": 0,
            "cost_per_commit": None,
            "tokens_per_commit": None,
            "cost_per_test_commit": None,
        }
    for row in usage:
        if row["_repo"] in out:
            r = out[row["_repo"]]
            r["events"] += 1
            r["total_tokens"] += total_tokens(row)
            r["cost_usd"] += row["_cost"]
    for c in commits:
        if not c["_in_period"] or c["repo"] not in out:
            continue
        r = out[c["repo"]]
        r["commits"] += 1
        r["insertions"] += c["insertions"]
        r["deletions"] += c["deletions"]
        r["test_commits"] += c["touches_tests"]
        r["docs_commits"] += c["touches_docs"]
        r["source_commits"] += c["touches_source"]
        r["reverts"] += c["is_revert"]
    for r in out.values():
        if r["commits"]:
            r["cost_per_commit"] = r["cost_usd"] / r["commits"]
            r["tokens_per_commit"] = r["total_tokens"] / r["commits"]
        if r["test_commits"]:
            r["cost_per_test_commit"] = r["cost_usd"] / r["test_commits"]
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["cost_usd"]))


def _trend(usage: list[dict], commits: list[dict], window: str) -> list[dict]:
    per: dict[str, dict] = defaultdict(
        lambda: {"cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0, "commits": 0}
    )
    for row in usage:
        b = per[row["_bucket"]]
        b["cost_usd"] += row["_cost"]
        b["input_tokens"] += row["input_tokens"]
        b["output_tokens"] += row["output_tokens"]
    for c in commits:
        if c["_in_period"]:
            per[c["_bucket"]]["commits"] += 1
    if per:
        for b in _bucket_range(min(per), max(per), window):
            per[b]  # materialize empty buckets so the time axis has no gaps
    return [{"bucket": k, **v} for k, v in sorted(per.items())]


def _bucket_range(start: str, end: str, window: str) -> list[str]:
    from datetime import date, timedelta

    if window == "week":
        year, week = start.split("-W")
        current = date.fromisocalendar(int(year), int(week), 1)
        year, week = end.split("-W")
        last = date.fromisocalendar(int(year), int(week), 1)
        step = timedelta(weeks=1)
        fmt = lambda d: f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"  # noqa: E731
    else:
        current = date.fromisoformat(start)
        last = date.fromisoformat(end)
        step = timedelta(days=1)
        fmt = str
    out = []
    while current <= last:
        out.append(fmt(current))
        current += step
    return out


def _cache(usage: list[dict], config: Config) -> dict:
    cache_read = sum(r["cache_read_tokens"] for r in usage)
    fresh_input = sum(r["input_tokens"] for r in usage)
    cache_creation = sum(r["cache_creation_tokens"] for r in usage)
    saved = 0.0
    write_premium = 0.0
    for row in usage:
        price = config.pricing.get(row["model"])
        if price is None:
            continue
        saved += row["cache_read_tokens"] * (price.input - price.cache_read) / 1_000_000
        write_premium += (
            row["cache_creation_tokens"] * (price.cache_write - price.input) / 1_000_000
        )
    prompt_tokens = cache_read + fresh_input + cache_creation
    return {
        "cache_read_tokens": cache_read,
        "fresh_input_tokens": fresh_input,
        "cache_creation_tokens": cache_creation,
        "hit_rate": (cache_read / prompt_tokens) if prompt_tokens else 0.0,
        "saved_usd": saved,
        "write_premium_usd": write_premium,
        "net_saved_usd": saved - write_premium,
    }


def _unattributed(usage: list[dict], commits: list[dict]) -> dict:
    commit_cells = {(c["repo"], c["_bucket"]) for c in commits}
    no_repo = 0.0
    no_commit_window = 0.0
    for row in usage:
        if row["_repo"] is None:
            no_repo += row["_cost"]
        elif (row["_repo"], row["_bucket"]) not in commit_cells:
            no_commit_window += row["_cost"]
    total_cost = sum(r["_cost"] for r in usage)
    unattributed = no_repo + no_commit_window
    return {
        "no_repo_match_usd": no_repo,
        "attributed_no_commit_usd": no_commit_window,
        "total_usd": unattributed,
        "share_of_spend": (unattributed / total_cost) if total_cost else 0.0,
    }


def _sessions(usage: list[dict], commits: list[dict]) -> dict:
    commit_cells = {(c["repo"], c["_bucket"]) for c in commits}
    sessions: dict[tuple, dict] = {}
    for row in usage:
        key = (row["source"], row["session_id"] or row["event_key"])
        s = sessions.setdefault(key, {"cost": 0.0, "landed": False})
        s["cost"] += row["_cost"]
        if row["_repo"] is not None and (row["_repo"], row["_bucket"]) in commit_cells:
            s["landed"] = True
    zero = [s for s in sessions.values() if not s["landed"]]
    return {
        "total": len(sessions),
        "zero_commit_sessions": len(zero),
        "zero_commit_cost_usd": sum(s["cost"] for s in zero),
    }
