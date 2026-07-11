<!-- banner -->
<p align="center">
  <img src="assets/banner.svg" alt="Ingot" width="720">
</p>

# Ingot

**Join AI coding-agent token spend with git history and answer: what did the tokens buy?**

Companies are spending heavily on AI coding agents.
Leadership tracks token spend, dashboards show tokens per day and dollars per model, and nobody measures any of it against what actually shipped.
There is no token:deliverable metric.
Ingot builds one: it ingests agent-usage telemetry, reads your git history, joins the two by working directory and time window, and reports cost per commit, cache efficiency, and the spend that produced no commits at all.

## How it works

```
usage adapters          deliverable adapter
(claude-code, codex,    (git log --numstat)
 cursor, opencode,             |
 langfuse-export)              |
      |                        |
      v                        v
   normalized sqlite store (tokens + metadata only)
                 |
                 v
   join: cwd prefix -> repo, timestamp -> window
                 |
                 v
   metrics -> markdown / JSON / static HTML report
```

1. **Usage adapters** parse agent telemetry into normalized usage events: timestamp, model, token counts, session id, working directory.
   Five adapters ship today (Claude Code transcripts, Codex CLI session rollouts, Cursor's local state databases, the OpenCode SQLite store, and Langfuse exports); an adapter is one module with a single `scan()` function, so more can be added.
2. **The deliverable adapter** reads commit history from your repos via `git log --numstat` and classifies each commit: tests touched, docs touched, source touched, revert or not.
3. **The join** attributes usage to repos by longest working-directory prefix match and buckets both sides into time windows (days or ISO weeks).
4. **Metrics** price the tokens from a config-declared cost table and divide spend by what landed.

## Quickstart

```bash
uv sync
cp ingot.example.yaml ingot.yaml   # edit sources, repos, prices
uv run ingot scan                  # ingest into ingot.db
uv run ingot report                # markdown to stdout
uv run ingot report --format json --out report.json
uv run ingot html --out report.html
```

Copy `ingot.example.yaml` to `ingot.yaml`, point it at your transcripts and repos, and run.
Everything reads local files (transcripts and git history); no API keys are needed.
`ingot scan` is incremental and idempotent: usage events are deduplicated by message id, and re-running a scan only adds what is new.
Prices are applied at report time, so changing the cost table never requires a rescan.

## Configuration

See [ingot.example.yaml](ingot.example.yaml) for the full annotated reference.
The three decisions that matter:

1. **Sources.** Every source takes an `include` list of glob patterns that acts as a strict allowlist.
   For Claude Code it matches project-directory names and non-matching directories are never opened; for Codex and OpenCode it matches the session working directory; for Cursor it matches workspace folder paths and non-matching workspace databases are never opened.
   This is how you keep work projects out of a personal analysis (and vice versa).
2. **Repos.** Commits in these repos are the deliverable side of the join.
   Each entry takes an optional `name` used as the label in reports, so published output does not need to contain your filesystem paths.
3. **Pricing.** USD per million tokens per model, including cache read and cache write rates, with the source of each price commented.

### What each source actually provides

Local telemetry differs a lot per tool, so the adapters extract what honestly exists and nothing more:

- **Claude Code** (`~/.claude/projects`): per-response input, output, cache-read, and cache-write tokens, model, session id, cwd, and git branch.
  The richest source.
- **Codex CLI** (`~/.codex/sessions`): per-response `token_count` events with input, cached-input, and output tokens, plus model per turn and cwd and branch from the session header.
  OpenAI convention: cached input is a subset of input (ingot splits it out as cache reads) and there is no cache-write concept, so cache-write is always 0.
  `~/.codex/history.jsonl` holds raw prompt text and is deliberately not an input.
- **Cursor** (`~/Library/Application Support/Cursor/User`): per-response input and output token counts exist only for the older composer format in `globalStorage/state.vscdb`.
  The current agent format (`agentKv` blobs) stores conversation content but no usage telemetry, and no cache-token or cost fields exist anywhere in the local state, so cache counters are always 0 and recent agent sessions do not appear.
  This is a limitation of what Cursor persists locally, not a parsing gap.
- **OpenCode** (`~/.local/share/opencode/opencode.db`): per-message input, output, cache-read, and cache-write tokens, model, provider, and cwd.
  OpenCode also stores its own cost field, but it is zero for subscription-billed providers, so ingot ignores it and prices from the config table like every other source.

Cursor and OpenCode keep live SQLite databases; ingot snapshot-copies them before reading so the running application's WAL state is never touched.

## Privacy guarantees

Ingot is built to be pointed at real transcripts, so the privacy rules are hard guarantees, not defaults:

1. **No conversation text is ever stored.**
   Adapters extract token counts and routing metadata (timestamp, model, session id, cwd, branch) from an explicit field allowlist and never read message content: not Claude Code `message.content`, not Langfuse `input`/`output` payloads, not Codex `response_item` lines, not Cursor bubble text, not the OpenCode `part` table (which is never even queried).
2. **The `include` allowlist is strict.**
   A Claude Code project directory or Cursor workspace database that does not match an `include` glob is never opened, let alone parsed; Codex and OpenCode sessions outside the allowlist contribute nothing.
3. **Both guarantees are tested for every source.**
   The fixtures plant sentinel strings in every text-bearing field of all five formats; `tests/test_privacy.py` scans them and asserts the sentinels appear nowhere in the raw bytes of the resulting sqlite database, and that non-allowlisted work projects contribute nothing.

## Worked example: this repo's own development

Real numbers from the machine this project was built on.
The scan allowlisted the eleven Claude Code project directories of one personal inference-engineering workspace (`~/.claude/projects/-*-inf-eng*`) and joined them against five repos: four suite-workspace repos (anvil, assay, bellows, and sluice, a router prototype since retired from the suite) and an eval harness (crucible).
Observed period: 2026-06-07 to 2026-07-07.

```
spend              $561.2785 across 3,790 api responses in 45 sessions
total tokens       1,083,985,397
  fresh input      408,377
  output           3,662,911
  cache read       1,058,462,021
  cache write      21,452,088

by model
  claude-fable-5     $198.2326    110,967,533 tok      665 responses
  claude-sonnet-4-6  $146.4594    367,017,236 tok    1,309 responses
  claude-sonnet-5    $131.4129    514,877,893 tok    1,236 responses
  claude-opus-4-8     $85.1737     91,122,735 tok      580 responses

cache efficiency
  hit rate           98.0% of prompt tokens served from cache
  saved by reads     $3,224.4751 vs paying fresh-input price
  net cache win      $3,200.9242 after the $23.5510 write premium

deliverables
  commits in period  51
  cost per commit    $11.0055 overall (all spend / all commits)
  crucible           $231.3977 attributed, 47 commits, $4.9234 per commit
                     (+24,097 / -1,274 lines, 18 test-touching commits at
                      $12.8554 per test-touching commit, 23 docs, 0 reverts)

unattributed spend
  no repo match      $304.2035
  repo, no commits   $32.5890
  total              $336.7925 (60.0% of spend)
  zero-commit        36 of 45 sessions ($309.2405)
```

Two things worth reading out of these numbers rather than past them.
First, the cache is doing enormous work: 98% of prompt tokens were cache reads, and without caching this month would have cost roughly $3,200 more.
Second, on the 60% unattributed spend: most sessions ran in the workspace root repo, which is deliberately not one of the five configured deliverable repos, and much of that spend was research, planning, and writing rather than commits to these repos (the four suite repos were days old at scan time).
That is exactly the conversation this tool exists to make concrete.

The full report for this run is checked in at [docs/example-report.html](docs/example-report.html).

## Worked example: four agents, one machine

The same machine also runs Codex CLI, Cursor, and OpenCode, so here is the cross-tool picture from one scan per source, all joined against the same twelve personal repos and priced from one config table (Claude list prices; other models from the models.dev data OpenCode caches locally).
Personal-only `include` allowlists were applied to every source; each source covers whatever period its local telemetry retains.

```
source        period             sessions  responses  total tokens     models  est. cost
claude-code   2026-06-09..07-11       116      9,749  2,473,340,526         4  $2,320.31
opencode      2026-01-26..07-08       193      6,321    513,561,079         9    $433.95
codex         2026-03-22..07-09        24      1,538    162,831,055         3    $117.21
cursor        2025-12-08..12-10         3         37      2,287,976         1      $5.77

              cache-read share    repo-matched spend    net cache savings
claude-code   97.7%               45.5%                 $13,275.11
opencode      94.2%                0.8%                  $1,822.06
codex         95.8%               69.4%                   $623.99
cursor        n/a (not recorded)   0.0%                     $0.00

total         336 sessions, 17,645 responses, 3.15B tokens, $2,877.25
```

Three observations worth the read.

First, prompt caching is the story on every tool that records it: 94 to 98 percent of prompt tokens were cache reads, and pricing those reads at fresh-input rates would have cost about $15,700 more across the three sources combined.
Cursor sits at n/a, not zero, because its local state simply contains no cache telemetry.

Second, repo-attribution coverage is a fingerprint of how each tool was used.
69% of Codex spend lands on repos that still exist on disk, versus under 1% for OpenCode: OpenCode was the experimentation tool, and nearly all of its $434 went to prototype projects that have since been deleted.
Token spend on deliverables that no longer exist is exactly the kind of number that never shows up on a vendor dashboard.

Third, where two tools touched the same repo the join makes them directly comparable: the crucible eval harness cost $4.67 per commit through Claude Code and $0.29 per commit through Codex over the same 50-commit window, a 16x gap that says more about task mix (feature work versus quick fixes) than about the models.

## Metric definitions

- **Cost per commit** is attributed spend on a repo divided by commits authored in that repo during the observed period.
- **Cache hit rate** is cache-read tokens as a share of all prompt tokens (cache read + fresh input + cache write).
- **Cache savings** is what the cache-read tokens would have cost at the fresh-input price, minus what they cost at the cache-read price; the write premium is subtracted to get the net win.
- **Unattributed spend** is usage whose working directory matches no configured repo, plus usage attributed to a repo in a window where that repo received no commits.
- **Zero-commit sessions** are sessions none of whose (repo, window) cells contain a commit.

## Development

```bash
uv sync --all-groups
uv run --group dev pytest
docker build -t ingot .
```

The test suite is fully offline: it uses small fixture transcripts and builds a throwaway git repo in a temp directory.

## License

MIT
