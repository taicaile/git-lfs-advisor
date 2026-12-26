"""Git plumbing. Keep path records as bytes until Git's NUL delimiters are split."""

import os
import stat
import subprocess
import tempfile
from pathlib import Path


def git(root: Path, *args: str, **kwargs) -> bytes:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        stdout=kwargs.pop("stdout", subprocess.PIPE),
        env={**os.environ, "LC_ALL": "C"},
        **kwargs,
    )
    return result.stdout


def worktree(root: Path) -> Path | None:
    try:
        top = git(root, "rev-parse", "--show-toplevel", stderr=subprocess.PIPE)
    except FileNotFoundError as error:
        if any((folder / ".git").exists() for folder in (root, *root.parents)):
            raise OSError(
                "Git executable missing. Use --no-git to ignore Git rules."
            ) from error
        return None
    except subprocess.CalledProcessError as error:
        if b"not a git repository" in error.stderr:
            return None
        raise OSError(os.fsdecode(error.stderr).strip()) from error
    return Path(os.fsdecode(top.rstrip(b"\r\n"))).resolve()


def git_paths(root: Path):
    # A gitlink is normally a directory, but may be replaced by a file locally.
    links = {
        record.partition(b"\t")[2]
        for record in git(root, "ls-files", "--stage", "-z").split(b"\0")
        if record.startswith(b"160000 ")
    }
    names = git(
        root, "ls-files", "--cached", "--others", "--exclude-standard", "-z", timeout=60
    )
    for name in set(names.split(b"\0")) - links:
        if name and not name.endswith(b"/"):
            yield Path(os.fsdecode(name))


def check_control_files(root: Path, top: Path):
    # Git itself opens these files. A FIFO would block before we scan any files.
    for folder in (root, *root.parents):
        for name in (".gitignore", ".gitattributes"):
            path = folder / name
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                continue
            if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
                raise OSError(f"Refusing non-regular Git control file {path}")
        if folder == top:
            break


def lfs_paths(root: Path, paths: list[str]) -> set[str]:
    data = b"".join(os.fsencode(name) + b"\0" for name in paths)
    records = git(
        root, "check-attr", "-z", "--stdin", "filter", input=data, timeout=60
    ).split(b"\0")
    return {
        os.fsdecode(records[i])
        for i in range(0, len(records) - 1, 3)
        if records[i + 2] == b"lfs"
    }


def history(root: Path, limit: int) -> tuple[list[dict], str | None]:
    """Bound memory independently of the total number of objects in history."""
    blobs = []
    with tempfile.TemporaryFile() as objects, tempfile.TemporaryFile() as details:
        git(root, "rev-list", "--objects", "--all", stdout=objects)
        objects.seek(0)
        git(
            root,
            "cat-file",
            "--batch-check=%(objectname) %(objecttype) %(objectsize) %(rest)",
            stdin=objects,
            stdout=details,
        )
        objects.seek(0)
        details.seek(0)
        for original, record in zip(objects, details, strict=True):
            fields = record.removesuffix(b"\n").split(b" ", 3)
            if len(fields) != 4:
                raise OSError(f"Cannot inspect Git object {fields[0]!r}")
            oid, kind, size, _ = fields
            if kind == b"blob" and int(size) > limit:
                # %(rest) drops leading whitespace from the path.
                name = original.removesuffix(b"\n").partition(b" ")[2]
                blobs.append(
                    {
                        "oid": oid.decode("ascii"),
                        "size": int(size),
                        "path": os.fsdecode(name),
                    }
                )
    branch = git(root, "branch", "--show-current").removesuffix(b"\n")
    blobs.sort(key=lambda item: (-item["size"], item["oid"]))
    return blobs, os.fsdecode(branch) or None
