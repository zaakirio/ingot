"""Deliverable adapter: read commit history from local git repos.

Runs ``git log --numstat`` via subprocess with argv arrays (never a shell)
and classifies each commit by what it touched: tests, docs, source.
Reverts are detected from the subject line and, where present, the
"This reverts commit <sha>" trailer in the body.
"""

import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePosixPath

FIELD_SEP = "\x1f"
RECORD_MARK = "\x01"

TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs", "testdata"}
TEST_FILE_RE = re.compile(r"(^test_|_test\.|\.test\.|\.spec\.|^conftest\.py$)", re.IGNORECASE)
DOC_EXTS = {".md", ".rst", ".adoc", ".txt"}
DOC_DIRS = {"doc", "docs"}
REVERTS_RE = re.compile(r"This reverts commit ([0-9a-f]{7,40})")


@dataclass(frozen=True, slots=True)
class Commit:
    hash: str
    author: str
    ts: str
    files_changed: int
    insertions: int
    deletions: int
    touches_tests: bool
    touches_docs: bool
    touches_source: bool
    is_revert: bool
    reverted_hash: str | None


def scan_repo(repo_path: str) -> list[Commit]:
    fmt = f"{RECORD_MARK}%H{FIELD_SEP}%aI{FIELD_SEP}%an{FIELD_SEP}%s"
    out = _git(repo_path, "log", "--numstat", f"--pretty=format:{fmt}")
    commits = []
    for record in out.split(RECORD_MARK):
        record = record.strip("\n")
        if not record:
            continue
        commits.append(_parse_record(repo_path, record))
    return commits


def _parse_record(repo_path: str, record: str) -> Commit:
    lines = record.split("\n")
    sha, author_ts, author, subject = lines[0].split(FIELD_SEP, 3)
    files = tests = docs = source = insertions = deletions = 0
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        ins, dels, path = parts
        files += 1
        insertions += int(ins) if ins.isdigit() else 0
        deletions += int(dels) if dels.isdigit() else 0
        if is_test_path(path):
            tests += 1
        elif is_docs_path(path):
            docs += 1
        else:
            source += 1
    is_revert = subject.startswith("Revert")
    reverted = _reverted_hash(repo_path, sha) if is_revert else None
    return Commit(
        hash=sha,
        author=author,
        ts=_to_utc(author_ts),
        files_changed=files,
        insertions=insertions,
        deletions=deletions,
        touches_tests=tests > 0,
        touches_docs=docs > 0,
        touches_source=source > 0,
        is_revert=is_revert,
        reverted_hash=reverted,
    )


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    if any(part.lower() in TEST_DIRS for part in p.parts[:-1]):
        return True
    return bool(TEST_FILE_RE.search(p.name))


def is_docs_path(path: str) -> bool:
    p = PurePosixPath(path)
    if p.parts and p.parts[0].lower() in DOC_DIRS:
        return True
    return p.suffix.lower() in DOC_EXTS


def _reverted_hash(repo_path: str, sha: str) -> str | None:
    body = _git(repo_path, "show", "-s", "--format=%b", sha)
    match = REVERTS_RE.search(body)
    return match.group(1) if match else None


def _to_utc(iso_ts: str) -> str:
    dt = datetime.fromisoformat(iso_ts)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(repo_path: str, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", repo_path, *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout
