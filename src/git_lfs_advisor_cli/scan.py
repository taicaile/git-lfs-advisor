"""Discover candidate files without following links or opening special files."""

import configparser
import os
import stat
import sys
from pathlib import Path

from .attributes import pattern_for, read_regular
from .repository import git_paths

BINARY_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".ico",
    ".webp",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".zip",
    ".rar",
    ".7z",
    ".gz",
    ".tar",
    ".exe",
    ".dll",
    ".so",
    ".a",
    ".lib",
    ".mp3",
    ".wav",
    ".ogg",
    ".mp4",
    ".mov",
    ".avi",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".jar",
    ".bin",
    ".dat",
}
TEXT_EXTENSIONS = {
    ".svg",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".java",
    ".py",
    ".js",
    ".ts",
    ".html",
    ".css",
    ".json",
    ".xml",
    ".md",
    ".txt",
    ".yaml",
    ".yml",
    ".toml",
    ".csv",
    ".go",
    ".rb",
    ".rs",
    ".sh",
    ".sql",
}
SKIP = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".tox",
    ".pytest_cache",
    ".ruff_cache",
}


def warn(error):
    print(f"warning: {error}", file=sys.stderr)


def submodules(top: Path) -> set[Path]:
    config = configparser.ConfigParser(
        interpolation=None, strict=False, allow_no_value=True
    )
    try:
        config.read_string(os.fsdecode(read_regular(top / ".gitmodules")))
    except (OSError, configparser.Error) as error:
        warn(error)
    return {
        top / path.strip('"')
        for section in config.sections()
        if section.startswith("submodule ")
        and (path := config.get(section, "path", fallback=None))
    }


def walk(root: Path, modules: set[Path]):
    for base, dirs, names in os.walk(root, onerror=warn):
        directory = Path(base)
        if directory != root and (".git" in names or ".git" in dirs):
            dirs.clear()
            continue
        dirs[:] = [d for d in dirs if d not in SKIP and directory / d not in modules]
        for name in names:
            yield (directory / name).relative_to(root)


def classify(path: Path, size: int, limit: int, include: set[str], exclude: set[str]):
    ext = path.suffix.lower()
    if size == 0 or ext in exclude:
        return None
    by_extension = ext in include or ext in BINARY_EXTENSIONS
    if size > limit:
        return "large", by_extension
    if by_extension:
        return "extension", True
    if ext not in TEXT_EXTENSIONS:
        with path.open("rb") as stream:
            if b"\0" in stream.read(8192):
                return "binary", False
    return None


def scan(
    root: Path, top: Path | None, limit: int, include: set[str], exclude: set[str]
):
    modules = submodules(top or root)
    paths = git_paths(root) if top else walk(root, modules)
    candidates = []
    scanned = 0
    safe = {root}
    for rel in paths:
        if rel.name in {".git", ".gitattributes", ".gitignore", ".gitmodules"}:
            continue
        if any(part in SKIP for part in rel.parts[:-1]):
            continue
        path = root / rel
        try:
            # A tracked directory can have been replaced by a symlink.
            for parent in reversed(rel.parents):
                directory = root / parent
                if directory in safe:
                    continue
                if directory in modules or not stat.S_ISDIR(directory.lstat().st_mode):
                    break
                safe.add(directory)
            if path.parent not in safe or path in modules:
                continue
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                path.stat()  # Diagnose broken links without reading their targets.
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            scanned += 1
            result = classify(path, info.st_size, limit, include, exclude)
            if result:
                reason, by_extension = result
                candidates.append(
                    {
                        "path": rel.as_posix(),
                        "size": info.st_size,
                        "reason": reason,
                        "pattern": pattern_for(rel, by_extension),
                    }
                )
        except OSError as error:
            warn(error)
    return scanned, sorted(candidates, key=lambda item: item["path"])
