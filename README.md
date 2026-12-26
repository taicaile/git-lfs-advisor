# Git LFS Advisor

Find large and binary files that lack a Git LFS tracking rule. The default scan
is read-only. Requires Python 3.10+ and has no third-party Python dependencies.

## Install

Choose one option. For pip, activate a virtual environment first.

```sh
uvx git-lfs-advisor                # Run without installing
pipx install git-lfs-advisor       # Isolated global install
python -m pip install git-lfs-advisor
```

After installing with pipx or pip, run `git-lfs-advisor --help`.
With pip, you can also run `python -m git_lfs_advisor` in the same environment.

Git enables repository-aware scanning. Git LFS is only needed to use LFS
filters or run the suggested commands.

## Examples

```sh
git-lfs-advisor                 # Read-only scan
git-lfs-advisor assets -t 12.5 --include-ext .psd,.blend --exclude-ext .jpg
git-lfs-advisor --apply         # Append missing rules to .gitattributes
git-lfs-advisor --check --json  # Verify coverage in a separate read-only scan
git-lfs-advisor --history -t 50 # Also report historical blobs over 50 MiB
```

Here a three-byte PNG needs a rule and a JPEG already has one.

```text
Scanned 2 files (git).
Already tracked by LFS: 1
New recommendations: 1
  'assets/logo.png' (3 bytes, extension)
git lfs track -- '*.png'
```

## Options

| Argument | Behavior |
| --- | --- |
| `path` | Scan this directory and its descendants. Defaults to `.`. |
| `-t MIB`, `--threshold MIB` | Flag files strictly larger than this size in MiB (default 25). Accepts non-negative decimals. |
| `--include-ext .ext` | Treat this extension as binary. Repeat or use commas. |
| `--exclude-ext .ext` | Skip even large files of this type. Repeat or use commas. Exclusions win. |
| `--no-git` | Walk the filesystem without invoking Git or reading ignore rules. |
| `--apply` | Append new rules to `path/.gitattributes` and verify coverage. Mutually exclusive with `--check`. |
| `--check` | Read-only. Exit 1 for uncovered working-tree candidates. |
| `--json` | Write one JSON report to stdout. Diagnostics go to stderr. |
| `--history` | Also report large blobs across all Git refs. Requires a Git working tree. History findings never fail `--check`. |
| `-h`, `--help`, `--version` | Show help or the installed version. |

## What gets flagged

Git mode uses `git ls-files --cached --others --exclude-standard -z`. Tracked
files remain eligible even if an ignore rule now matches them. Submodules,
dependency and build directories such as `node_modules`, `.venv`, `build` and
`dist`, Git control files, symlinks, special files and empty files are skipped.
Outside a repository the CLI uses the same filesystem walk as `--no-git`.

The following extensions trigger a recommendation even below the size threshold.

| Category | Default binary extensions |
| --- | --- |
| Images | `.png`, `.jpg`, `.jpeg`, `.gif`, `.bmp`, `.ico`, `.webp` |
| Documents | `.pdf`, `.doc`, `.docx`, `.xls`, `.xlsx`, `.ppt`, `.pptx` |
| Archives | `.zip`, `.rar`, `.7z`, `.gz`, `.tar`, `.jar` |
| Programs and libraries | `.exe`, `.dll`, `.so`, `.a`, `.lib` |
| Audio and video | `.mp3`, `.wav`, `.ogg`, `.mp4`, `.mov`, `.avi` |
| Databases and data | `.db`, `.sqlite`, `.sqlite3`, `.bin`, `.dat` |

These extensions and `--include-ext` produce case-preserving patterns such as
`*.PNG`. Extension matching is case-insensitive. Other files get a path-specific
rule if they exceed the threshold or contain a NUL in the first 8,192 bytes.

Text formats such as `.svg`, `.txt`, `.md`, `.json`, `.xml`, `.csv`, `.yaml`,
`.py` and `.js` skip the NUL test. They only qualify by size or explicit
inclusion. Use `--exclude-ext .svg` to skip even large SVGs.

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

## For AI Agents & CI

```sh
git-lfs-advisor --check --json
```

| Exit code | Meaning |
| --- | --- |
| `0` | No uncovered working-tree candidates with `--check`. Without it, findings are informational. |
| `1` | `--check` found uncovered working-tree candidates. Read the report on stdout. |
| `2` | Invalid arguments (including `--apply --check`) or a fatal error. Read stderr. |

Unreadable individual files produce warnings on stderr and are skipped.
For a read-only GitHub Actions check, save this as `.github/workflows/lfs.yml`.

```yaml
on: [pull_request]
permissions: {contents: read}
jobs:
  lfs:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: '3.13'
      - run: python -m pip install git-lfs-advisor==0.2.1
      - run: git-lfs-advisor --check --json
```

For approved tracking changes in a trusted Git checkout, pass each reviewed
`track_commands` item directly to Python on Windows or POSIX with
`subprocess.run(item["argv"], cwd=report["root"], check=True)`. Keep the shell
disabled. The `shell` string is for POSIX display only.
**Never execute `migrate_command` automatically. It rewrites history.**

### JSON report

| Field | Contents |
| --- | --- |
| `schema_version`, `root` | Integer `1` and the absolute path of the scanned directory. |
| `summary` | `mode` (`git` or `filesystem`), `threshold_mib`, counts for `scanned`, `new_files`, `already_tracked`, `applied` and `history_blobs`, and `branch` (null without history or on detached HEAD). |
| `files` | Candidates with relative `path`, byte `size`, `reason`, `pattern` and boolean `tracked`. |
| `new_patterns`, `already_tracked` | Unique recommended patterns and covered candidate paths, respectively. |
| `track_commands` | One object per new pattern, e.g. `{"pattern":"*.png","argv":["git","lfs","track","--","*.png"],"shell":"git lfs track -- '*.png'"}`. |
| `history_blobs` | Objects with `oid`, byte `size` and a `path` hint. Empty unless requested. |
| `migrate_command` | `null` unless large history blobs and a current branch exist. Otherwise an object with `argv`, `shell`, `branch` and `rewrites_history: true`. |

Findings reflect the scan before any writes. `summary.applied` counts added
rules. Run `--check` separately after `--apply` for current tracking status.

## History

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

[MIT](https://github.com/taicaile/git-lfs-advisor/blob/master/LICENSE)
