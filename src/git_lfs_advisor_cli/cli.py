"""Command-line interface for Git LFS Advisor."""

import argparse
import json
import math
import shlex
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import repository
from .attributes import append_rules, local_lfs_paths
from .scan import scan

MIB = 1024 * 1024
try:
    VERSION = version("git-lfs-advisor-cli")
except PackageNotFoundError:
    VERSION = "0.2.0"  # Running directly from an uninstalled source checkout.


def extensions(value: str) -> list[str]:
    result = []
    for item in value.split(","):
        ext = item.strip().lower().removeprefix(".")
        if not ext or any(c in ext for c in "./\\*?[]"):
            raise argparse.ArgumentTypeError(f"expected a file extension, got {item!r}")
        result.append("." + ext)
    return result


def arguments(argv):
    parser = argparse.ArgumentParser(
        prog="git-lfs-advisor",
        description="Recommend Git LFS rules for large or binary files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  git-lfs-advisor                 Scan the current directory (read-only)
  git-lfs-advisor --apply         Append rules to .gitattributes
  git-lfs-advisor --check --json  Run a read-only gate for CI or AI agents
  git-lfs-advisor --history       Inspect large blobs across all Git refs""",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {VERSION}",
    )
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path("."),
        help="directory to scan (default: .)",
    )
    parser.add_argument(
        "-t",
        "--threshold",
        type=float,
        default=25.0,
        metavar="MIB",
        help="report files larger than this many MiB (default: 25)",
    )
    for option, description in (
        ("include", "treat as binary"),
        ("exclude", "skip even if large"),
    ):
        parser.add_argument(
            f"--{option}-ext",
            action="extend",
            type=extensions,
            metavar=".ext",
            default=[],
            help=f"{description} (repeat or separate with commas)",
        )
    parser.add_argument(
        "--history",
        action="store_true",
        help="also report large blobs across all Git refs (informational; does not fail --check)",
    )
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--apply", action="store_true", help="append new rules to path/.gitattributes"
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="read-only: exit 1 for uncovered working-tree candidates",
    )
    parser.add_argument(
        "--no-git", action="store_true", help="walk the filesystem without invoking Git"
    )
    args = parser.parse_args(argv)
    if not math.isfinite(args.threshold * MIB) or args.threshold < 0:
        parser.error("--threshold must be a finite non-negative number")
    if args.history and args.no_git:
        parser.error("--history requires Git and cannot be used with --no-git")
    return args


def report(args):
    root = args.path.resolve(strict=True)
    if not root.is_dir():
        raise OSError(f"Not a directory: {root}")
    top = None if args.no_git else repository.worktree(root)
    if args.history and top is None:
        raise OSError("--history requires a Git working tree")
    if top:
        repository.check_control_files(root, top)
    limit = int(args.threshold * MIB)
    scanned, files = scan(
        root, top, limit, set(args.include_ext), set(args.exclude_ext)
    )
    lookup = repository.lfs_paths if top else local_lfs_paths
    paths = [item["path"] for item in files]
    tracked = lookup(root, paths)
    new = []
    for item in files:
        item["tracked"] = item["path"] in tracked
        if not item["tracked"]:
            new.append(item["pattern"])
    patterns = sorted(set(new))
    track_commands = []
    for pattern in patterns:
        argv = ["git", "lfs", "track", "--", pattern]
        track_commands.append(
            {"pattern": pattern, "argv": argv, "shell": shlex.join(argv)}
        )
    blobs, branch = repository.history(top, limit) if args.history else ([], None)
    migrate_command = None
    if blobs and branch:
        argv = [
            "git",
            "lfs",
            "migrate",
            "import",
            f"--above={limit}",
            f"--include-ref=refs/heads/{branch}",
        ]
        migrate_command = {
            "argv": argv,
            "shell": shlex.join(argv),
            "rewrites_history": True,
            "branch": branch,
        }

    applied = 0
    if args.apply and patterns:
        applied = append_rules(root, patterns)
        missing = set(paths) - lookup(root, paths)
        if missing:
            raise OSError(
                f"Rules still overridden after --apply for {sorted(missing)!r}. Check nested attributes."
            )
    return {
        "schema_version": 1,
        "root": str(root),
        "summary": {
            "mode": "git" if top else "filesystem",
            "threshold_mib": args.threshold,
            "scanned": scanned,
            "new_files": len(new),
            "already_tracked": len(tracked),
            "applied": applied,
            "history_blobs": len(blobs),
            "branch": branch,
        },
        "new_patterns": patterns,
        "already_tracked": sorted(tracked),
        "files": files,
        "history_blobs": blobs,
        "track_commands": track_commands,
        "migrate_command": migrate_command,
    }


def display(data, args):
    summary = data["summary"]
    print(f"Scanned {summary['scanned']} files ({summary['mode']}).")
    print(f"Already tracked by LFS: {summary['already_tracked']}")
    print(f"New recommendations: {len(data['new_patterns'])}")
    for item in data["files"]:
        if not item["tracked"]:
            print(f"  {item['path']!r} ({item['size']} bytes, {item['reason']})")
    if args.apply:
        print(f"Rules added to .gitattributes: {summary['applied']}")
    else:
        for command in data["track_commands"]:
            print(command["shell"])
    if args.history:
        print(f"Large history blobs (all refs): {len(data['history_blobs'])}")
        for blob in data["history_blobs"]:
            print(f"  {blob['oid']} {blob['size']} bytes {blob['path']!r}")
        if data["migrate_command"]:
            print("Warning: this example rewrites the current branch. Back up first.")
            print(data["migrate_command"]["shell"])


def main(argv=None) -> int:
    # Even surrogateescape can fail on Unicode paths in a Windows pipe.
    # Configure both streams before argparse can emit a diagnostic.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    args = arguments(argv)
    try:
        data = report(args)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"git-lfs-advisor: error: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=True))
    else:
        display(data, args)
    return int(args.check and bool(data["new_patterns"]))
