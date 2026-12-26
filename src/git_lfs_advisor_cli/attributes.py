"""Read simple root rules without Git and append new LFS attributes safely."""

import json
import os
import stat
from fnmatch import fnmatchcase
from pathlib import Path

LFS = "filter=lfs diff=lfs merge=lfs -text"


def pattern_for(path: Path, by_extension: bool) -> str:
    # Preserve case. A one-off large text file should not move all source to LFS.
    suffix = path.suffix
    if by_extension and suffix and all(c.isalnum() or c in "._+-" for c in suffix):
        return "*" + suffix
    literal = path.as_posix().replace("\\", "\\\\")
    for char in "[*?":
        literal = literal.replace(char, f"[{char}]")
    return "/" + literal


def rule(pattern: str) -> bytes:
    if any(c.isspace() or c in '"\\' for c in pattern):
        pattern = json.dumps(pattern, ensure_ascii=False)
    return os.fsencode(f"{pattern} {LFS}")


def read_regular(path: Path) -> bytes:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return b""
    if not stat.S_ISREG(mode):
        raise OSError(f"Refusing non-regular file {path}")
    return path.read_bytes()


def matches(path: str, pattern: str) -> bool:
    pattern = pattern.replace("[[:space:]]", " ").replace("\\\\", "\\")
    if "/" not in pattern:
        return fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    parts = path.split("/")
    # Track how many path components could have matched so far. Only **
    # may consume multiple components, including zero.
    positions = {0}
    for glob in pattern.removeprefix("/").split("/"):
        if not positions:
            return False
        if glob == "**":
            positions = set(range(min(positions), len(parts) + 1))
        else:
            positions = {
                i + 1
                for i in positions
                if i < len(parts) and fnmatchcase(parts[i], glob)
            }
    return len(parts) in positions


def local_lfs_paths(root: Path, paths: list[str]) -> set[str]:
    tracked = set()
    for raw in read_regular(root / ".gitattributes").splitlines():
        line = os.fsdecode(raw).strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith('"'):
            try:
                pattern, end = json.JSONDecoder().raw_decode(line)
            except ValueError:
                continue
            attrs = line[end:].split()
        else:
            pattern, *attrs = line.split()
        for attr in attrs:
            if attr.startswith("filter=") or attr in {"filter", "-filter", "!filter"}:
                update = tracked.add if attr == "filter=lfs" else tracked.discard
                for path in paths:
                    if matches(path, pattern):
                        update(path)
    return tracked


def append_rules(root: Path, patterns: list[str]) -> int:
    path = root / ".gitattributes"
    previous = read_regular(path)
    existing = set(previous.splitlines())
    lines = [line for line in map(rule, patterns) if line not in existing]
    if not lines:
        return 0
    added = len(lines)
    newline = b"\r\n" if b"\r\n" in previous else b"\n"
    if previous and not previous.endswith(b"\n"):
        lines.insert(0, b"")
    payload = newline.join(lines) + newline
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags, 0o666), "ab") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_size != len(previous)
        ):
            raise OSError(f"Refusing to modify linked or changed {path}")
        stream.write(payload)
    return added
