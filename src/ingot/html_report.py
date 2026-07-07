"""Render computed metrics as a single self-contained static HTML page.

No external assets: all CSS is inline and every chart is a small inline
SVG generated here. The page is dark by design and is meant to be read,
not clicked, so charts carry direct labels instead of tooltips.
"""

import html
from datetime import datetime, timezone

from . import __version__
from .report import money, pct, tokens

INK = "#ffffff"
INK_2 = "#c3c2b7"
MUTED = "#898781"
GRID = "#2c2c2a"
BASELINE = "#383835"
PAGE = "#0d0d0d"
SURFACE = "#1a1a19"
BORDER = "rgba(255,255,255,0.10)"
S1 = "#3987e5"
S2 = "#199e70"
S3 = "#c98500"
S4 = "#9085e9"

CHART_W = 660


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def render(metrics: dict) -> str:
    t = metrics["totals"]
    cache = metrics["cache"]
    unattr = metrics["unattributed"]
    sessions = metrics["sessions"]
    period = metrics["period"] or {"start": "n/a", "end": "n/a"}
    overall_cpc = (t["cost_usd"] / t["commits"]) if t["commits"] else None
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    tiles = _tiles(
        [
            ("Total spend", money(t["cost_usd"]), f"{tokens(t['events'])} api responses"),
            ("Total tokens", tokens(t["total_tokens"]), f"{tokens(t['output_tokens'])} output"),
            ("Commits in period", tokens(t["commits"]), "across configured repos"),
            ("Cost per commit", money(overall_cpc), "all spend / all commits"),
            ("Cache hit rate", pct(cache["hit_rate"]), f"{money(cache['saved_usd'])} saved by reads"),
            (
                "Unattributed spend",
                money(unattr["total_usd"]),
                f"{pct(unattr['share_of_spend'])} of spend, see caveat",
            ),
        ]
    )

    trend_chart = _trend_chart(metrics["trend"])
    model_items = [
        (m, v["cost_usd"], money(v["cost_usd"])) for m, v in metrics["by_model"].items()
    ]
    model_chart = _hbar_chart(model_items, S1)
    repo_items = sorted(
        (
            (name, r["cost_per_commit"] or 0.0, money(r["cost_per_commit"]))
            for name, r in metrics["by_repo"].items()
        ),
        key=lambda item: -item[1],
    )
    repo_chart = _hbar_chart(repo_items, S4)
    cache_chart = _cache_chart(cache)
    repo_table = _repo_table(metrics["by_repo"])

    unpriced = ""
    if metrics["unpriced_models"]:
        unpriced = (
            f"<p class='caveat'>Models with usage but no pricing entry, counted at $0: "
            f"{esc(', '.join(metrics['unpriced_models']))}.</p>"
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ingot report</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html {{ background: {PAGE}; }}
  body {{
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    color: {INK_2}; background: {PAGE};
    max-width: 760px; margin: 0 auto; padding: 48px 24px 64px;
    line-height: 1.5; font-size: 14px;
  }}
  header {{ margin-bottom: 36px; }}
  .wordmark {{
    font-size: 13px; letter-spacing: 0.35em; text-transform: uppercase;
    color: {S3}; font-weight: 700;
  }}
  h1 {{ color: {INK}; font-size: 26px; font-weight: 650; margin: 6px 0 4px; }}
  .sub {{ color: {MUTED}; font-size: 13px; }}
  section {{ margin-top: 36px; }}
  h2 {{
    color: {INK}; font-size: 15px; font-weight: 650; margin-bottom: 4px;
  }}
  .note {{ color: {MUTED}; font-size: 12.5px; margin-bottom: 14px; }}
  .tiles {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 12px;
  }}
  .tile {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 14px 16px;
  }}
  .tile .k {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: {MUTED}; }}
  .tile .v {{ font-size: 22px; color: {INK}; font-weight: 650; margin: 2px 0; }}
  .tile .d {{ font-size: 12px; color: {MUTED}; }}
  .panel {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 18px; overflow-x: auto;
  }}
  svg {{ display: block; max-width: 100%; height: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }}
  th {{
    text-align: right; font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em;
    color: {MUTED}; font-weight: 600; padding: 6px 10px; border-bottom: 1px solid {BASELINE};
  }}
  th:first-child, td:first-child {{ text-align: left; padding-left: 0; }}
  td {{
    text-align: right; padding: 7px 10px; border-bottom: 1px solid {GRID};
    color: {INK_2}; font-size: 13px;
  }}
  td.name {{ color: {INK}; font-weight: 600; }}
  tr:last-child td {{ border-bottom: none; }}
  .caveat {{ color: {MUTED}; font-size: 12.5px; margin-top: 12px; }}
  footer {{ margin-top: 48px; color: {MUTED}; font-size: 12px; border-top: 1px solid {GRID}; padding-top: 16px; }}
  a {{ color: {S1}; }}
</style>
</head>
<body>
<header>
  <div class="wordmark">Ingot</div>
  <h1>What did the tokens buy?</h1>
  <div class="sub">{esc(period["start"])} to {esc(period["end"])} &middot; window: {esc(metrics["window"])} &middot; generated {esc(generated)}</div>
</header>

<section>
  <div class="tiles">{tiles}</div>
</section>

<section>
  <h2>Spend over time</h2>
  <p class="note">Daily spend in USD. Commit counts per day are printed under the axis.</p>
  <div class="panel">{trend_chart}</div>
</section>

<section>
  <h2>Spend by model</h2>
  <div class="panel">{model_chart}</div>
</section>

<section>
  <h2>Prompt-token composition</h2>
  <p class="note">Cache reads bill at roughly a tenth of the fresh-input price.
  Net cache win: {esc(money(cache["net_saved_usd"]))} ({esc(money(cache["saved_usd"]))} saved by reads
  minus {esc(money(cache["write_premium_usd"]))} write premium).</p>
  <div class="panel">{cache_chart}</div>
</section>

<section>
  <h2>Cost per commit by repo</h2>
  <p class="note">Attributed spend divided by commits authored in the same period.</p>
  <div class="panel">{repo_chart}</div>
</section>

<section>
  <h2>Repos</h2>
  <div class="panel">{repo_table}</div>
</section>

<section>
  <h2>Unattributed spend</h2>
  <p class="note">Spend that cannot be tied to a commit is reported, not hidden.</p>
  <div class="panel">
  <table>
    <tr><td class="name">No repo match (cwd outside configured repos)</td><td>{esc(money(unattr["no_repo_match_usd"]))}</td></tr>
    <tr><td class="name">Attributed to a repo, but no commits in the window</td><td>{esc(money(unattr["attributed_no_commit_usd"]))}</td></tr>
    <tr><td class="name">Total unattributed</td><td>{esc(money(unattr["total_usd"]))} ({esc(pct(unattr["share_of_spend"]))} of spend)</td></tr>
    <tr><td class="name">Zero-commit sessions</td><td>{sessions["zero_commit_sessions"]} of {sessions["total"]} ({esc(money(sessions["zero_commit_cost_usd"]))})</td></tr>
  </table>
  <p class="caveat">Caveat: research, review and debugging sessions legitimately produce no
  commits. This number makes the spend conversation concrete; it does not mean the money
  was wasted.</p>
  {unpriced}
  </div>
</section>

<footer>
  Generated by <a href="https://github.com/zaakirio/ingot">ingot</a> v{esc(__version__)}.
  Costs are computed from the configured per-MTok price table; verify against your invoice.
</footer>
</body>
</html>
"""


def _tiles(items: list[tuple[str, str, str]]) -> str:
    return "".join(
        f"<div class='tile'><div class='k'>{esc(k)}</div>"
        f"<div class='v'>{esc(v)}</div><div class='d'>{esc(d)}</div></div>"
        for k, v, d in items
    )


def _hbar_chart(items: list[tuple[str, float, str]], color: str) -> str:
    if not items:
        return "<p class='caveat'>No data.</p>"
    row_h, label_w, value_w = 30, 170, 110
    bar_area = CHART_W - label_w - value_w
    height = row_h * len(items)
    max_v = max((v for _, v, _ in items), default=0.0) or 1.0
    parts = [
        f"<svg viewBox='0 0 {CHART_W} {height}' width='{CHART_W}' height='{height}' role='img'>"
    ]
    for i, (label, value, display) in enumerate(items):
        y = i * row_h
        w = max(round(value / max_v * bar_area), 2 if value > 0 else 0)
        cy = y + row_h / 2
        parts.append(
            f"<text x='{label_w - 10}' y='{cy + 4}' text-anchor='end' fill='{INK}'"
            f" font-size='12.5' font-weight='600'>{esc(label)}</text>"
        )
        parts.append(
            f"<rect x='{label_w}' y='{y + 7}' width='{w}' height='{row_h - 14}'"
            f" rx='2' fill='{color}'/>"
        )
        parts.append(
            f"<text x='{label_w + w + 8}' y='{cy + 4}' fill='{INK_2}'"
            f" font-size='12'>{esc(display)}</text>"
        )
    parts.append(
        f"<line x1='{label_w}' y1='0' x2='{label_w}' y2='{height}'"
        f" stroke='{BASELINE}' stroke-width='1'/>"
    )
    parts.append("</svg>")
    return "".join(parts)


def _trend_chart(trend: list[dict]) -> str:
    if not trend:
        return "<p class='caveat'>No data.</p>"
    plot_h, pad_top, axis_h = 150, 22, 34
    height = pad_top + plot_h + axis_h
    n = len(trend)
    gap = 2
    slot = CHART_W / n
    bar_w = max(slot - gap, 1)
    max_cost = max((b["cost_usd"] for b in trend), default=0.0) or 1.0
    peak = max(range(n), key=lambda i: trend[i]["cost_usd"])
    parts = [
        f"<svg viewBox='0 0 {CHART_W} {height}' width='{CHART_W}' height='{height}' role='img'>"
    ]
    baseline_y = pad_top + plot_h
    for frac in (0.5, 1.0):
        gy = baseline_y - plot_h * frac
        parts.append(
            f"<line x1='0' y1='{gy:.1f}' x2='{CHART_W}' y2='{gy:.1f}'"
            f" stroke='{GRID}' stroke-width='1'/>"
        )
    for i, b in enumerate(trend):
        x = i * slot
        h = b["cost_usd"] / max_cost * plot_h
        y = baseline_y - h
        parts.append(
            f"<rect x='{x:.1f}' y='{y:.1f}' width='{bar_w:.1f}' height='{max(h, 0):.1f}'"
            f" rx='2' fill='{S1}'><title>{esc(b['bucket'])}: {esc(money(b['cost_usd']))},"
            f" {b['commits']} commits</title></rect>"
        )
        if b["commits"]:
            parts.append(
                f"<text x='{x + slot / 2:.1f}' y='{baseline_y + 26}' text-anchor='middle'"
                f" fill='{S2}' font-size='10' font-weight='600'>{b['commits']}</text>"
            )
    px = peak * slot + slot / 2
    anchor = "end" if peak > n * 0.75 else ("start" if peak < n * 0.25 else "middle")
    parts.append(
        f"<text x='{px:.1f}' y='{pad_top - 8}' text-anchor='{anchor}' fill='{INK}'"
        f" font-size='11.5' font-weight='600'>{esc(trend[peak]['bucket'])}"
        f" &middot; {esc(money(trend[peak]['cost_usd']))}</text>"
    )
    parts.append(
        f"<line x1='0' y1='{baseline_y}' x2='{CHART_W}' y2='{baseline_y}'"
        f" stroke='{BASELINE}' stroke-width='1'/>"
    )
    parts.append(
        f"<text x='0' y='{baseline_y + 14}' fill='{MUTED}' font-size='10.5'>"
        f"{esc(trend[0]['bucket'])}</text>"
    )
    parts.append(
        f"<text x='{CHART_W}' y='{baseline_y + 14}' text-anchor='end' fill='{MUTED}'"
        f" font-size='10.5'>{esc(trend[-1]['bucket'])}</text>"
    )
    parts.append(
        f"<text x='0' y='{baseline_y + 26}' fill='{S2}' font-size='10'"
        f" font-weight='600'>commits</text>"
    )
    parts.append("</svg>")
    return "".join(parts)


def _cache_chart(cache: dict) -> str:
    segments = [
        ("cache read", cache["cache_read_tokens"], S2),
        ("fresh input", cache["fresh_input_tokens"], S1),
        ("cache write", cache["cache_creation_tokens"], S3),
    ]
    total = sum(v for _, v, _ in segments) or 1
    bar_h, height = 22, 74
    parts = [
        f"<svg viewBox='0 0 {CHART_W} {height}' width='{CHART_W}' height='{height}' role='img'>"
    ]
    x = 0.0
    for label, value, color in segments:
        w = value / total * CHART_W
        parts.append(
            f"<rect x='{x + 1:.1f}' y='8' width='{max(w - 2, 0):.1f}' height='{bar_h}'"
            f" rx='2' fill='{color}'/>"
        )
        x += w
    lx = 0
    for label, value, color in segments:
        share = value / total * 100
        share_txt = f"{share:.1f}%" if share == 0 or share >= 0.1 else f"{share:.2f}%"
        parts.append(f"<rect x='{lx}' y='48' width='9' height='9' rx='2' fill='{color}'/>")
        parts.append(
            f"<text x='{lx + 14}' y='57' fill='{INK_2}' font-size='12'>"
            f"{esc(label)} {esc(tokens(value))} ({share_txt})</text>"
        )
        lx += 230
    parts.append("</svg>")
    return "".join(parts)


def _repo_table(by_repo: dict) -> str:
    head = (
        "<tr><th>Repo</th><th>Spend</th><th>Tokens</th><th>Commits</th>"
        "<th>+/-</th><th>Tests</th><th>Docs</th><th>Reverts</th>"
        "<th>Cost/commit</th></tr>"
    )
    rows = []
    for name, r in by_repo.items():
        rows.append(
            f"<tr><td class='name'>{esc(name)}</td>"
            f"<td>{esc(money(r['cost_usd']))}</td>"
            f"<td>{esc(tokens(r['total_tokens']))}</td>"
            f"<td>{r['commits']}</td>"
            f"<td>+{r['insertions']:,} / -{r['deletions']:,}</td>"
            f"<td>{r['test_commits']}</td>"
            f"<td>{r['docs_commits']}</td>"
            f"<td>{r['reverts']}</td>"
            f"<td>{esc(money(r['cost_per_commit']))}</td></tr>"
        )
    return f"<table>{head}{''.join(rows)}</table>"
