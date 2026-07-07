from ingot.config import Repo
from ingot.join import attribute_repo, bucket

REPOS = [
    Repo(path="/Users/alice/Development/demo", name="demo"),
    Repo(path="/Users/alice/Development/demo-site", name="demo-site"),
    Repo(path="/Users/alice/Development/demo/vendored", name="vendored"),
]


def test_exact_match():
    assert attribute_repo("/Users/alice/Development/demo", REPOS) == "demo"


def test_subdirectory_match():
    assert attribute_repo("/Users/alice/Development/demo/src/deep", REPOS) == "demo"


def test_longest_prefix_wins():
    assert attribute_repo("/Users/alice/Development/demo/vendored/lib", REPOS) == "vendored"


def test_path_boundary_is_respected():
    # /demo must not claim /demo-site.
    assert attribute_repo("/Users/alice/Development/demo-site", REPOS) == "demo-site"
    assert attribute_repo("/Users/alice/Development/demoXtra", REPOS) is None


def test_no_match_and_missing_cwd():
    assert attribute_repo("/Users/alice/Scratch", REPOS) is None
    assert attribute_repo(None, REPOS) is None
    assert attribute_repo("", REPOS) is None


def test_day_bucket_is_utc():
    assert bucket("2026-07-01T09:00:10.000Z", "day") == "2026-07-01"
    # 23:30 UTC-2 == 01:30 UTC next day.
    assert bucket("2026-07-01T23:30:00-02:00", "day") == "2026-07-02"
    # Naive timestamps are treated as UTC.
    assert bucket("2026-07-01T05:00:00", "day") == "2026-07-01"


def test_week_bucket_uses_iso_weeks():
    assert bucket("2026-07-01T09:00:00Z", "week") == "2026-W27"
    assert bucket("2026-07-05T23:59:59Z", "week") == "2026-W27"  # Sunday
    assert bucket("2026-07-06T00:00:00Z", "week") == "2026-W28"  # Monday
