from ingot import gitlog


def test_scan_repo_parses_commits_and_numstat(demo_repo):
    commits = gitlog.scan_repo(str(demo_repo))
    assert len(commits) == 5
    by_subject_order = list(reversed(commits))  # git log is newest-first

    parser = by_subject_order[0]
    assert parser.author == "Alice"
    assert parser.ts == "2026-07-01T10:00:00Z"
    assert parser.files_changed == 1
    assert parser.insertions == 10
    assert parser.deletions == 0
    assert parser.touches_source and not parser.touches_tests and not parser.touches_docs

    tests_commit = by_subject_order[1]
    assert tests_commit.touches_tests
    assert not tests_commit.touches_source
    assert tests_commit.insertions == 2

    docs_commit = by_subject_order[2]
    assert docs_commit.touches_docs
    assert docs_commit.files_changed == 2
    assert not docs_commit.touches_source


def test_revert_detection(demo_repo):
    commits = gitlog.scan_repo(str(demo_repo))
    reverts = [c for c in commits if c.is_revert]
    assert len(reverts) == 1
    target = demo_repo.joinpath(".revert_target").read_text().strip()
    assert reverts[0].reverted_hash == target
    assert reverts[0].ts == "2026-07-03T11:00:00Z"


def test_path_classification():
    assert gitlog.is_test_path("tests/test_x.py")
    assert gitlog.is_test_path("src/parser_test.go")
    assert gitlog.is_test_path("web/app.spec.ts")
    assert gitlog.is_test_path("conftest.py")
    assert not gitlog.is_test_path("src/contest_winner.py")
    assert gitlog.is_docs_path("docs/guide.md")
    assert gitlog.is_docs_path("README.md")
    assert not gitlog.is_docs_path("src/markdown.py")
    assert not gitlog.is_test_path("src/main.py")


def test_timestamps_are_normalized_to_utc(demo_repo):
    import subprocess

    subprocess.run(
        ["git", "-C", str(demo_repo), "commit", "--allow-empty", "-m", "tz test"],
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_DATE": "2026-07-04T10:00:00+05:00",
            "GIT_COMMITTER_DATE": "2026-07-04T10:00:00+05:00",
            "PATH": "/usr/bin:/bin",
            "HOME": str(demo_repo),
        },
    )
    commits = gitlog.scan_repo(str(demo_repo))
    assert commits[0].ts == "2026-07-04T05:00:00Z"
