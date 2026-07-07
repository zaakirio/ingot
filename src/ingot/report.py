"""Render computed metrics as markdown or JSON."""

import json


def money(x: float | None) -> str:
    return "n/a" if x is None else f"${x:,.4f}"


def tokens(n: int | float | None) -> str:
    if n is None:
        return "n/a"
    return f"{n:,.0f}"


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def to_json(metrics: dict) -> str:
    return json.dumps(metrics, indent=2, sort_keys=False)


def to_markdown(metrics: dict) -> str:
    t = metrics["totals"]
    cache = metrics["cache"]
    unattr = metrics["unattributed"]
    sessions = metrics["sessions"]
    period = metrics["period"]
    lines = ["# Ingot report", ""]
    if period:
        lines.append(f"Period: {period['start']} to {period['end']} (window: {metrics['window']}).")
    lines += [
        "",
        "## Totals",
        "",
        "```",
        f"spend            {money(t['cost_usd'])}",
        f"total tokens     {tokens(t['total_tokens'])}",
        f"  input          {tokens(t['input_tokens'])}",
        f"  output         {tokens(t['output_tokens'])}",
        f"  cache read     {tokens(t['cache_read_tokens'])}",
        f"  cache write    {tokens(t['cache_creation_tokens'])}",
        f"api responses    {tokens(t['events'])}",
        f"commits          {tokens(t['commits'])} (in period, across configured repos)",
        "```",
        "",
        "## By model",
        "",
        "```",
    ]
    for model, m in metrics["by_model"].items():
        lines.append(
            f"{model:<24} {money(m['cost_usd']):>14}  {tokens(m['total_tokens']):>16} tok"
            f"  {tokens(m['events']):>7} responses"
        )
    lines += [
        "```",
        "",
        "## Cache efficiency",
        "",
        "```",
        f"cache hit rate   {pct(cache['hit_rate'])} of prompt tokens served from cache",
        f"cache read       {tokens(cache['cache_read_tokens'])} tok",
        f"fresh input      {tokens(cache['fresh_input_tokens'])} tok",
        f"cache write      {tokens(cache['cache_creation_tokens'])} tok",
        f"saved by reads   {money(cache['saved_usd'])} vs paying fresh-input price",
        f"write premium    {money(cache['write_premium_usd'])}",
        f"net cache win    {money(cache['net_saved_usd'])}",
        "```",
        "",
        "## By repo",
        "",
        "```",
    ]
    for name, r in metrics["by_repo"].items():
        lines.append(
            f"{name:<12} {money(r['cost_usd']):>14}  {tokens(r['total_tokens']):>16} tok"
            f"  {tokens(r['commits']):>4} commits  cost/commit {money(r['cost_per_commit'])}"
        )
        lines.append(
            f"{'':<12} +{r['insertions']:,} -{r['deletions']:,}"
            f"  tests {r['test_commits']}  docs {r['docs_commits']}  reverts {r['reverts']}"
            f"  cost/test-commit {money(r['cost_per_test_commit'])}"
        )
    lines += [
        "```",
        "",
        "## Unattributed spend",
        "",
        "Spend that cannot be tied to a commit is reported, not hidden.",
        "A research or debugging session that ships nothing is not waste, but it should be visible.",
        "",
        "```",
        f"no repo match           {money(unattr['no_repo_match_usd'])}",
        f"repo but no commits     {money(unattr['attributed_no_commit_usd'])} (same window)",
        f"total unattributed      {money(unattr['total_usd'])} ({pct(unattr['share_of_spend'])} of spend)",
        f"zero-commit sessions    {sessions['zero_commit_sessions']} of {sessions['total']}"
        f" ({money(sessions['zero_commit_cost_usd'])})",
        "```",
        "",
        "## Trend",
        "",
        "```",
    ]
    max_cost = max((b["cost_usd"] for b in metrics["trend"]), default=0.0)
    for b in metrics["trend"]:
        bar = "#" * (round(b["cost_usd"] / max_cost * 40) if max_cost else 0)
        lines.append(
            f"{b['bucket']}  {money(b['cost_usd']):>12}  {b['commits']:>3} commits  {bar}"
        )
    lines += ["```", ""]
    if metrics["unpriced_models"]:
        lines += [
            "## Warnings",
            "",
            "Models with usage but no pricing entry (counted at $0): "
            + ", ".join(metrics["unpriced_models"]),
            "",
        ]
    return "\n".join(lines)
