"""Command-line interface: ingot scan | report | html."""

import argparse
import subprocess
import sys
from pathlib import Path

from . import __version__, config, gitlog, html_report, metrics, report, store
from .adapters import get_adapter


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ingot",
        description="Join agent token spend with git history: what did the tokens buy?",
    )
    parser.add_argument("--version", action="version", version=f"ingot {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="ingest usage sources and git history into sqlite")
    _common_args(p_scan)

    p_report = sub.add_parser("report", help="print a markdown or JSON report")
    _common_args(p_report)
    p_report.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p_report.add_argument("--out", help="write to a file instead of stdout")

    p_html = sub.add_parser("html", help="write a self-contained static HTML report")
    _common_args(p_html)
    p_html.add_argument("--out", default="report.html")

    args = parser.parse_args(argv)
    try:
        cfg = config.load(args.config)
    except config.ConfigError as exc:
        print(f"ingot: config error: {exc}", file=sys.stderr)
        return 2

    if args.command == "scan":
        return _cmd_scan(args, cfg)
    if args.command == "report":
        return _cmd_report(args, cfg)
    return _cmd_html(args, cfg)


def _common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-c", "--config", default="ingot.yaml", help="path to ingot.yaml")
    parser.add_argument("--db", default="ingot.db", help="path to the sqlite database")


def _cmd_scan(args, cfg: config.Config) -> int:
    conn = store.connect(args.db)
    for src in cfg.sources:
        adapter = get_adapter(src["type"])
        inserted = store.insert_usage(conn, adapter(src))
        print(f"scan: {src['type']} {src['path']}: {inserted} new usage events")
    for repo in cfg.repos:
        if not Path(repo.path).is_dir():
            print(f"scan: skipping {repo.name}: {repo.path} does not exist", file=sys.stderr)
            continue
        try:
            commits = gitlog.scan_repo(repo.path)
        except subprocess.CalledProcessError as exc:
            print(f"scan: skipping {repo.name}: {exc.stderr.strip()}", file=sys.stderr)
            continue
        count = store.replace_commits(conn, repo.name, commits)
        print(f"scan: {repo.name}: {count} commits")
    return 0


def _compute(args, cfg: config.Config) -> dict:
    conn = store.connect(args.db)
    return metrics.compute(store.fetch_usage(conn), store.fetch_commits(conn), cfg)


def _cmd_report(args, cfg: config.Config) -> int:
    result = _compute(args, cfg)
    text = report.to_json(result) if args.format == "json" else report.to_markdown(result)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"report: wrote {args.out}")
    else:
        print(text)
    return 0


def _cmd_html(args, cfg: config.Config) -> int:
    result = _compute(args, cfg)
    Path(args.out).write_text(html_report.render(result), encoding="utf-8")
    print(f"html: wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
