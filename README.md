# Git LFS Advisor

Find large and binary files that lack a Git LFS tracking rule. The default scan
is read-only. Requires Python 3.10+ and has no third-party Python dependencies.

## Install

```sh
python -m pip install git-lfs-advisor-cli
git-lfs-advisor --help
```

To try 0.2.0 before publication, run `python -m pip install .` in this checkout.
Both `git-lfs-advisor` and
`python -m git_lfs_advisor_cli` run the same CLI. Git enables repository-aware
scanning. Git LFS is only needed to use LFS filters or run the suggested commands.

## Scan a working tree

```sh
git-lfs-advisor
git-lfs-advisor assets -t 12.5 --include-ext .psd,.blend --exclude-ext .jpg
```

Example with a three-byte PNG fixture and a JPEG already covered by an LFS rule:

```text
Scanned 2 files (git).
Already tracked by LFS: 1
New recommendations: 1
  'assets/logo.png' (3 bytes, extension)
git lfs track -- '*.png'
```

| Argument | Behavior |
| --- | --- |
| `path` | Scan this directory and its descendants. Defaults to `.`. |
| `-t MB`, `--threshold MB` | Flag files strictly larger than this size in MiB (default 25). Accepts non-negative decimals. |
| `--include-ext .ext` | Treat this extension as binary. Repeat or use commas. |
| `--exclude-ext .ext` | Skip even large files of this type. Repeat or use commas. Exclusions win. |
| `--no-git` | Walk the filesystem without invoking Git or reading ignore rules. |
| `--apply` | Append new rules to `path/.gitattributes` and verify coverage. |
| `--check` | Fail CI on uncovered working-tree candidates. |
| `--json` | Write one JSON report to stdout. Diagnostics go to stderr. |
| `--history` | Also inspect large blobs across all refs in the repository. Requires Git. |
| `-h`, `--help`, `--version` | Show help or the installed version. |

Git mode uses `git ls-files --cached --others --exclude-standard -z`. Tracked
files remain eligible even if an ignore rule now matches them. Submodules,
dependency and build directories such as `node_modules`, `.venv`, `build` and
`dist`, Git control files, symlinks, special files and empty files are skipped.
Outside a repository the CLI uses the same filesystem walk as `--no-git`.

Known binary extensions and explicit inclusions produce case-preserving
extension patterns. Other files get a path-specific rule if they exceed the
threshold or contain a NUL in the first 8,192 bytes. Text formats including
SVG skip the NUL test. Extension options are case-insensitive.

## Review and apply

```sh
git-lfs-advisor --apply
git-lfs-advisor --check
git status --short
```

Review the patterns before applying them. An extension rule can cover other
files with the same suffix. The CLI appends missing rules without staging
files, converting existing content or rewriting commits. Run suggested tracking
commands from the scanned directory using a POSIX shell.

“Already tracked” means the effective Git attribute is `filter=lfs`, as reported
by `git check-attr`. It does not verify pointer contents or remote storage.
Filesystem mode recognizes basic patterns in the scanned directory's
`.gitattributes` only. If higher-priority rules override an appended rule,
`--apply` reports an error and leaves the additions for review.

## CI and history

```sh
git-lfs-advisor --check --json
git-lfs-advisor --history -t 50
```

With `--check`, exit status 1 means uncovered candidates and 0 means none
remain after any requested apply. Without `--check`, findings are informational.
Invalid arguments and fatal errors exit 2. Unreadable individual files produce
warnings and are skipped.

JSON includes `summary`, `new_patterns`, `already_tracked` (paths), `files`
(candidate paths, byte sizes, reasons, patterns and tracking status),
`history_blobs` and `commands`. Findings reflect the scan before any writes.
`summary.applied` counts added rules.

History uses `git rev-list --objects --all` and `git cat-file --batch-check`.
It reports each large blob once with an object ID, byte size and a path hint.
Only locally available history is visible in a shallow clone. Working-tree
extension options and `--check` do not affect historical findings.

**Migration rewrites history.** The suggested `git lfs migrate import` command
targets the current branch only, even when findings come from other refs.
Detached HEAD suppresses the suggestion. Review the scope and make a backup
before running any migration. The advisor never executes it.

## Development

```sh
python -m pip install -e . pytest ruff build
ruff check .
pytest -v
python -m build
```

## License

[MIT](LICENSE)
