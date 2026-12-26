import io
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from git_lfs_advisor.cli import main


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root).strip()


@pytest.fixture(autouse=True)
def isolate_git(monkeypatch, tmp_path):
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent.resolve()))


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "feature/demo")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.org")
    return tmp_path


def run(root, *args, status=0):
    proc = subprocess.run(
        [sys.executable, "-m", "git_lfs_advisor", *args],
        cwd=root,
        check=False,
        capture_output=True,
        timeout=20,
    )
    assert proc.returncode == status, (proc.stdout, proc.stderr)
    assert b"Traceback" not in proc.stderr
    return proc


def report(root, *args, status=0):
    return json.loads(run(root, "--json", *args, status=status).stdout)


def test_entry_point(repo):
    assert run(repo, "--version").stdout.strip() == b"git-lfs-advisor 0.2.1"
    output = run(repo, "--check").stdout
    assert b"New recommendations: 0" in output
    assert b"Already tracked by LFS: 0" in output


def test_help(repo):
    help_text = " ".join(run(repo, "--help").stdout.decode().split())
    assert "--threshold MIB" in help_text
    assert "report files larger than this many MiB (default: 25)" in help_text
    assert (
        "also report large blobs across all Git refs (informational; does not fail --check)"
        in help_text
    )
    assert "Examples: git-lfs-advisor " in help_text
    for flags in ("--apply", "--check --json", "--history"):
        assert f"git-lfs-advisor {flags}" in help_text


@pytest.mark.parametrize("flags", [("--apply", "--check"), ("--check", "--apply")])
def test_apply_and_check_are_mutually_exclusive(repo, flags):
    (repo / "data.bin").write_bytes(b"x")
    proc = run(repo, *flags, "--json", status=2)
    assert b"--apply" in proc.stderr and b"--check" in proc.stderr
    assert b"not allowed" in proc.stderr
    assert not proc.stdout
    assert not (repo / ".gitattributes").exists()


def test_cp1252_worktree_history_and_json(repo, monkeypatch):
    name = "图.png"
    (repo / name).write_bytes(b"png")
    git(repo, "add", "--", name)
    git(repo, "commit", "-qm", "image")
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252:surrogateescape")
    args = ("--history", "-t", "0", "--check")
    text = run(repo, *args, status=1).stdout
    assert text.count(rb"\u56fe.png") == 2
    raw = run(repo, *args, "--json", status=1).stdout
    assert raw.isascii()
    result = json.loads(raw)
    assert result["files"][0]["path"] == result["history_blobs"][0]["path"] == name


@pytest.mark.parametrize("errors", ["strict", "surrogateescape"])
def test_cp1252_stderr_before_and_after_parsing(tmp_path, monkeypatch, errors):
    path = tmp_path / "图.png"
    path.write_bytes(b"png")
    buffer = io.BytesIO()
    stderr = io.TextIOWrapper(
        buffer, encoding="cp1252", errors=errors, write_through=True
    )
    monkeypatch.setattr(sys, "stderr", stderr)
    with pytest.raises(SystemExit) as exc:
        main(["--include-ext", "图?"])
    assert exc.value.code == 2
    assert rb"\u56fe?" in buffer.getvalue()
    stderr.reconfigure(errors=errors)
    assert main([str(path)]) == 2
    assert rb"\u56fe.png" in buffer.getvalue()


def test_git_ignore_check_and_json(repo):
    (repo / "staged.bin").write_bytes(b"x")
    git(repo, "add", "staged.bin")
    (repo / ".gitignore").write_text("*.bin\nignored/\n")
    (repo / ".git/info/exclude").write_text("*.jpg\n")
    for name in (
        "local.bin",
        "local.jpg",
        "ignored/a.png",
        "assets/图 片.png",
        "build/b.png",
    ):
        path = repo / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"xx")
    result = report(repo, "--check", status=1)
    assert set(result) == {
        "schema_version",
        "root",
        "summary",
        "new_patterns",
        "already_tracked",
        "files",
        "history_blobs",
        "track_commands",
        "migrate_command",
    }
    assert result["schema_version"] == 1
    assert result["root"] == str(repo.resolve())
    assert result["summary"]["threshold_mib"] == 25
    assert "threshold_mb" not in result["summary"]
    assert result["summary"]["mode"] == "git"
    assert result["summary"]["new_files"] == 2
    assert result["new_patterns"] == ["*.bin", "*.png"]
    assert [file["path"] for file in result["files"]] == [
        "assets/图 片.png",
        "staged.bin",
    ]
    assert result["track_commands"] == [
        {
            "pattern": pattern,
            "argv": ["git", "lfs", "track", "--", pattern],
            "shell": f"git lfs track -- '{pattern}'",
        }
        for pattern in ("*.bin", "*.png")
    ]
    assert result["migrate_command"] is None
    assert report(repo, "--no-git")["summary"]["new_files"] == 5


@pytest.mark.parametrize("flags", [[], ["--no-git"]])
def test_submodules_and_noise(repo, flags):
    (repo / ".gitmodules").write_text(
        '[submodule "lib"]\n active\n path = "deps/my lib"\n[submodule "empty"]\n path\n'
    )
    for folder in (
        "deps/my lib",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
        ".tox",
        ".pytest_cache",
    ):
        path = repo / folder
        path.mkdir(parents=True)
        (path / "local.bin").write_bytes(b"x")
    git(repo, "commit", "-qm", "empty", "--allow-empty")
    oid = git(repo, "rev-parse", "HEAD").decode()
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{oid},linked")
    (repo / "linked").mkdir()
    (repo / "linked" / ".git").write_text("gitdir: ../.git/modules/linked\n")
    (repo / "linked" / "data.bin").write_bytes(b"x")
    assert report(repo, *flags)["files"] == []


def test_gitlink_replaced_by_regular_file(repo):
    git(repo, "commit", "-qm", "empty", "--allow-empty")
    oid = git(repo, "rev-parse", "HEAD").decode()
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{oid},linked.bin")
    (repo / "linked.bin").write_bytes(b"x")
    assert report(repo)["files"] == []


def test_git_attributes_including_nested_overrides_and_subdir(repo):
    (repo / ".gitattributes").write_text(
        "*.png filter=lfs\nassets/**/*.bin filter=lfs\n"
    )
    assets = repo / "assets"
    assets.mkdir()
    (assets / ".gitattributes").write_text("raw.png -filter\n")
    for name in ("logo.png", "raw.png", "ok.bin"):
        (assets / name).write_bytes(b"x")
    (repo / "other.zip").write_bytes(b"x")
    result = report(repo, "assets", "--check", status=1)
    assert result["root"] == str(assets.resolve())
    assert result["already_tracked"] == ["logo.png", "ok.bin"]
    assert result["new_patterns"] == ["*.png"]
    report(repo, "assets", "--apply")
    assert report(repo, "assets", "--check")["new_patterns"] == []
    assert report(repo)["new_patterns"] == ["*.zip"]


@pytest.mark.parametrize("flags", [[], ["--no-git"]])
def test_apply_preserves_existing_rules_and_is_idempotent(repo, flags):
    initial = b"# existing\r\n*.jpg filter=lfs"
    attrs = repo / ".gitattributes"
    attrs.write_bytes(initial)
    for name in ("a.jpg", "b.PNG", "c.PNG", "a file [1]", "#foo"):
        (repo / name).write_bytes(b"\0")
    result = report(repo, "--apply", *flags)
    assert result["already_tracked"] == ["a.jpg"]
    assert result["summary"]["applied"] == 3
    first = attrs.read_bytes()
    assert first.startswith(initial + b"\r\n")
    assert b"\r\r\n" not in first
    assert first.count(b"*.PNG filter=lfs") == 1
    assert report(repo, "--apply", *flags)["summary"]["applied"] == 0
    assert attrs.read_bytes() == first
    assert report(repo, "--check")["summary"]["already_tracked"] == 5
    assert git(repo, "diff", "--cached", "--name-only") == b""


def test_filesystem_types_and_threshold(tmp_path):
    for name, data in {
        "empty.png": b"",
        "small.svg": b"<svg/>",
        "large.svg": b"x" * 524289,
        "exact.txt": b"x" * 524288,
        "text.py": b"\0",
        "early": b"a" * 8191 + b"\0",
        "late": b"x" * 8192 + b"\0",
    }.items():
        (tmp_path / name).write_bytes(data)
    result = report(tmp_path, "-t", "0.5")
    assert result["summary"]["threshold_mib"] == 0.5
    assert result["summary"]["mode"] == "filesystem"
    assert [(f["path"], f["reason"]) for f in result["files"]] == [
        ("early", "binary"),
        ("large.svg", "large"),
    ]
    assert result["new_patterns"] == ["/early", "/large.svg"]


def test_include_exclude(repo):
    for name in ("a.png", "a.asset", "a.txt", "a.svg", "a.jpg"):
        (repo / name).write_bytes(b"x")
    result = report(
        repo,
        "--include-ext",
        ".asset,.txt",
        "--include-ext",
        "SVG",
        "--exclude-ext",
        "png,.JPG",
        "--exclude-ext",
        "txt",
    )
    assert result["new_patterns"] == ["*.asset", "*.svg"]
    assert (
        "*.png" not in report(repo, "-t", "0", "--exclude-ext", ".png")["new_patterns"]
    )


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_apply_with_history_only_writes_attributes(repo, monkeypatch, flags):
    data = repo / "data.bin"
    data.write_bytes(b"x" * 2048)
    git(repo, "add", "data.bin")
    git(repo, "commit", "-qm", "binary")
    head = git(repo, "rev-parse", "HEAD")
    oid = git(repo, "rev-parse", "HEAD:data.bin").decode()

    monkeypatch.setenv("GIT_TRACE", "1")
    proc = run(repo, "--apply", "--history", "-t", "0.001", *flags)
    assert b"rev-list" in proc.stderr
    assert b"lfs migrate" not in proc.stderr
    assert git(repo, "rev-parse", "HEAD") == head
    assert git(repo, "status", "--porcelain") == b"?? .gitattributes"
    assert data.read_bytes() == b"x" * 2048
    attrs = repo / ".gitattributes"
    assert attrs.read_text() == "*.bin filter=lfs diff=lfs merge=lfs -text\n"

    if "--json" in flags:
        result = json.loads(proc.stdout)
        assert result["summary"]["applied"] == 1
        assert result["history_blobs"] == [
            {"path": "data.bin", "oid": oid, "size": 2048}
        ]
        assert result["migrate_command"]["rewrites_history"] is True
    else:
        assert b"Rules added to .gitattributes: 1" in proc.stdout
        assert f"{oid} 2048 bytes 'data.bin'" in proc.stdout.decode()
        assert b"Warning:" in proc.stdout
        assert b"git lfs migrate import" in proc.stdout


def test_history_all_refs_and_detached_head(repo):
    git(repo, "commit", "-qm", "base", "--allow-empty")
    base = git(repo, "rev-parse", "HEAD").decode()
    name = "old 图.bin"
    (repo / name).write_bytes(b"x" * 2048)
    git(repo, "add", "--", name)
    git(repo, "commit", "-qm", "old")
    oid = git(repo, "rev-parse", f"HEAD:{name}").decode()
    git(repo, "rm", "-q", "--", name)
    git(repo, "commit", "-qm", "delete")
    assert report(repo, "--history")["migrate_command"] is None
    result = report(repo, "--history", "--check", "--threshold", "0.001")
    assert result["files"] == []
    assert result["history_blobs"] == [{"path": name, "oid": oid, "size": 2048}]
    assert not result["track_commands"]
    migration = result["migrate_command"]
    assert migration["rewrites_history"] is True
    assert migration["branch"] == "feature/demo"
    assert migration["argv"] == [
        "git",
        "lfs",
        "migrate",
        "import",
        "--above=1048",
        "--include-ref=refs/heads/feature/demo",
    ]
    assert migration["shell"] == shlex.join(migration["argv"])

    (repo / "it's new").write_bytes(b"\0")
    result = report(repo, "--history", "-t", "0.001", "--check", status=1)
    assert "commands" not in result
    assert result["migrate_command"] == migration
    (track,) = result["track_commands"]
    assert track["argv"] == ["git", "lfs", "track", "--", "/it's new"]
    assert shlex.split(track["shell"]) == track["argv"]
    output = run(repo, "--history", "-t", "0.001").stdout.decode()
    assert (
        output.index(track["shell"])
        < output.index("Warning:")
        < output.index(migration["shell"])
    )

    git(repo, "checkout", "-q", "--detach", base)
    result = report(repo, "--history", "-t", "0.001")
    assert result["history_blobs"] and result["migrate_command"] is None
    assert result["track_commands"] == [track]


def test_missing_git_requires_explicit_fallback_in_repo(repo, monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert b"--no-git" in run(repo, "--check", status=2).stderr
    assert report(repo, "--no-git")["summary"]["mode"] == "filesystem"


def test_no_git_path_globs_and_overrides(tmp_path):
    (tmp_path / ".gitattributes").write_text(
        "assets/**/*.bin filter=lfs\nassets/raw.bin -filter\n"
    )
    for name in ("assets/ok.bin", "assets/raw.bin", "assets/icons/ok.bin", "other.bin"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    result = report(tmp_path, "--no-git")
    assert result["already_tracked"] == ["assets/icons/ok.bin", "assets/ok.bin"]
    assert result["summary"]["new_files"] == 2


def test_apply_detects_higher_priority_override(repo):
    (repo / ".git/info/attributes").write_text("*.bin -filter\n")
    (repo / "data.bin").write_bytes(b"x")
    for _ in range(2):
        assert b"overridden" in run(repo, "--apply", status=2).stderr
    assert (repo / ".gitattributes").read_bytes().count(b"*.bin") == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX FIFO")
@pytest.mark.parametrize("name", [".gitattributes", ".gitignore"])
def test_control_fifo_is_rejected_before_git_can_block(repo, name):
    os.mkfifo(repo / name)
    (repo / "data.bin").write_bytes(b"x")
    assert b"non-regular" in run(repo, "--apply", status=2).stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks and FIFO")
def test_special_files_and_linked_attributes(repo):
    (repo / "missing.png").symlink_to("missing")
    os.mkfifo(repo / "pipe.bin")
    (repo / "data.bin").write_bytes(b"x")
    (repo / "alias.png").symlink_to("data.bin")
    proc = run(repo, "--json")
    assert b"missing.png" in proc.stderr
    assert json.loads(proc.stdout)["new_patterns"] == ["*.bin"]
    (repo / ".gitattributes").symlink_to("data.bin")
    assert b"Refusing" in run(repo, "--apply", status=2).stderr
    assert (repo / "data.bin").read_bytes() == b"x"


def test_read_failure_warns_and_continues(tmp_path, monkeypatch, capsys):
    (tmp_path / "secret").write_bytes(b"x")
    (tmp_path / "ok.png").write_bytes(b"x")
    original = Path.open

    def denied(path, *args, **kwargs):
        if path.name == "secret":
            raise PermissionError("secret denied")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    assert main([str(tmp_path), "--no-git", "--json"]) == 0
    output = capsys.readouterr()
    assert "warning: secret denied" in output.err
    assert json.loads(output.out)["new_patterns"] == ["*.png"]


@pytest.mark.parametrize(
    "args",
    [
        ["--threshold", "-1"],
        ["-t", "nan"],
        ["-t", "inf"],
        ["--include-ext", ".png,"],
        ["missing"],
        ["--history"],
        ["--history", "--no-git"],
    ],
)
def test_errors_are_not_check_failures(tmp_path, args):
    assert b"error:" in run(tmp_path, *args, status=2).stderr
