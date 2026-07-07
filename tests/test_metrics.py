import pytest
from conftest import make_config

from ingot import metrics


def usage_row(**kw):
    row = {
        "source": "claude-code",
        "event_key": "k",
        "session_id": "s",
        "ts": "2026-07-01T09:00:00Z",
        "model": "claude-sonnet-4-6",
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_creation_tokens": 0,
        "cwd": "/Users/alice/Development/demo",
        "git_branch": "main",
    }
    row.update(kw)
    return row


def commit_row(**kw):
    row = {
        "repo": "demo",
        "hash": "0" * 40,
        "author": "Alice",
        "ts": "2026-07-01T10:00:00Z",
        "files_changed": 1,
        "insertions": 10,
        "deletions": 0,
        "touches_tests": 0,
        "touches_docs": 0,
        "touches_source": 1,
        "is_revert": 0,
        "reverted_hash": None,
    }
    row.update(kw)
    return row


@pytest.fixture
def computed():
    usage = [
        usage_row(
            event_key="k1",
            session_id="s1",
            ts="2026-07-01T09:00:10Z",
            input_tokens=1000,
            output_tokens=200,
            cache_read_tokens=5000,
            cache_creation_tokens=400,
        ),
        usage_row(
            event_key="k2",
            session_id="s1",
            ts="2026-07-01T10:30:00Z",
            model="claude-opus-4-8",
            input_tokens=300,
            output_tokens=700,
        ),
        usage_row(
            event_key="k3",
            session_id="s2",
            ts="2026-07-02T14:00:05Z",
            cwd="/Users/alice/Scratch",
            input_tokens=500,
            output_tokens=1500,
        ),
        usage_row(
            event_key="k4",
            session_id="s3",
            ts="2026-07-03T09:30:00Z",
            model="mystery-model",
            input_tokens=1000,
            output_tokens=1000,
        ),
    ]
    commits = [
        commit_row(hash="a" * 40),
        commit_row(hash="b" * 40, ts="2026-07-01T12:00:00Z", touches_tests=1, touches_source=0, insertions=2),
        commit_row(hash="c" * 40, ts="2026-07-02T09:00:00Z", touches_docs=1, touches_source=0, files_changed=2),
        commit_row(hash="d" * 40, ts="2026-07-03T11:00:00Z", is_revert=1, reverted_hash="a" * 40, deletions=1),
    ]
    return metrics.compute(usage, commits, make_config())


def test_event_cost_is_exact():
    row = usage_row(
        input_tokens=1000, output_tokens=200, cache_read_tokens=5000, cache_creation_tokens=400
    )
    # (1000*3.00 + 200*15.00 + 5000*0.30 + 400*3.75) / 1e6
    assert metrics.cost_usd(row, make_config()) == pytest.approx(0.009)


def test_unknown_model_costs_zero_and_is_flagged(computed):
    assert computed["unpriced_models"] == ["mystery-model"]
    assert computed["totals"]["cost_usd"] == pytest.approx(0.009 + 0.019 + 0.024)


def test_totals(computed):
    t = computed["totals"]
    assert t["events"] == 4
    assert t["input_tokens"] == 2800
    assert t["output_tokens"] == 3400
    assert t["cache_read_tokens"] == 5000
    assert t["cache_creation_tokens"] == 400
    assert t["total_tokens"] == 11600
    assert t["commits"] == 4
    assert computed["period"] == {"start": "2026-07-01", "end": "2026-07-03"}


def test_by_model(computed):
    sonnet = computed["by_model"]["claude-sonnet-4-6"]
    assert sonnet["events"] == 2
    assert sonnet["cost_usd"] == pytest.approx(0.009 + 0.024)
    opus = computed["by_model"]["claude-opus-4-8"]
    assert opus["cost_usd"] == pytest.approx(0.019)


def test_by_repo_join(computed):
    demo = computed["by_repo"]["demo"]
    assert demo["events"] == 3
    assert demo["cost_usd"] == pytest.approx(0.028)
    assert demo["total_tokens"] == 6600 + 1000 + 2000
    assert demo["commits"] == 4
    assert demo["test_commits"] == 1
    assert demo["docs_commits"] == 1
    assert demo["reverts"] == 1
    assert demo["cost_per_commit"] == pytest.approx(0.028 / 4)
    assert demo["tokens_per_commit"] == pytest.approx(9600 / 4)
    assert demo["cost_per_test_commit"] == pytest.approx(0.028)


def test_cache_metrics(computed):
    cache = computed["cache"]
    assert cache["cache_read_tokens"] == 5000
    assert cache["fresh_input_tokens"] == 2800
    assert cache["cache_creation_tokens"] == 400
    assert cache["hit_rate"] == pytest.approx(5000 / 8200)
    # 5000 cache-read tokens at sonnet prices: saved (3.00 - 0.30) per MTok.
    assert cache["saved_usd"] == pytest.approx(0.0135)
    # 400 cache-write tokens at sonnet prices: premium (3.75 - 3.00) per MTok.
    assert cache["write_premium_usd"] == pytest.approx(0.0003)
    assert cache["net_saved_usd"] == pytest.approx(0.0132)


def test_unattributed_spend(computed):
    unattr = computed["unattributed"]
    assert unattr["no_repo_match_usd"] == pytest.approx(0.024)
    # k4 lands on a day that has a commit, so nothing else is unattributed.
    assert unattr["attributed_no_commit_usd"] == pytest.approx(0.0)
    assert unattr["total_usd"] == pytest.approx(0.024)
    assert unattr["share_of_spend"] == pytest.approx(0.024 / 0.052)


def test_attributed_spend_with_no_commits_in_window():
    usage = [usage_row(event_key="k1", ts="2026-07-05T09:00:00Z", input_tokens=1000)]
    commits = [commit_row(ts="2026-07-01T10:00:00Z")]
    result = metrics.compute(usage, commits, make_config())
    assert result["unattributed"]["attributed_no_commit_usd"] == pytest.approx(0.003)
    assert result["totals"]["commits"] == 0  # commit is outside the usage period


def test_zero_commit_sessions(computed):
    sessions = computed["sessions"]
    assert sessions["total"] == 3
    assert sessions["zero_commit_sessions"] == 1
    assert sessions["zero_commit_cost_usd"] == pytest.approx(0.024)


def test_trend(computed):
    trend = {b["bucket"]: b for b in computed["trend"]}
    assert list(trend) == ["2026-07-01", "2026-07-02", "2026-07-03"]
    assert trend["2026-07-01"]["cost_usd"] == pytest.approx(0.028)
    assert trend["2026-07-01"]["commits"] == 2
    assert trend["2026-07-02"]["commits"] == 1
    assert trend["2026-07-03"]["cost_usd"] == pytest.approx(0.0)
    assert trend["2026-07-03"]["commits"] == 1


def test_trend_fills_empty_buckets():
    usage = [
        usage_row(event_key="k1", ts="2026-07-01T09:00:00Z", input_tokens=1000),
        usage_row(event_key="k2", ts="2026-07-04T09:00:00Z", input_tokens=1000),
    ]
    result = metrics.compute(usage, [], make_config())
    buckets = [b["bucket"] for b in result["trend"]]
    assert buckets == ["2026-07-01", "2026-07-02", "2026-07-03", "2026-07-04"]
    assert result["trend"][1]["cost_usd"] == 0.0
    assert result["trend"][1]["commits"] == 0


def test_week_window():
    cfg = make_config(window="week")
    usage = [usage_row(event_key="k1", ts="2026-07-01T09:00:00Z", input_tokens=1000)]
    commits = [commit_row(ts="2026-07-05T10:00:00Z")]  # same ISO week
    result = metrics.compute(usage, commits, cfg)
    assert result["period"] == {"start": "2026-W27", "end": "2026-W27"}
    assert result["by_repo"]["demo"]["commits"] == 1
    assert result["unattributed"]["attributed_no_commit_usd"] == pytest.approx(0.0)
