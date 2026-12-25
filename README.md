# Git LFS Advisor

A lightweight, zero-dependency Python CLI tool that scans a Git repository for large or binary files and generates ready-to-run `git lfs track` and `git lfs migrate` commands.

## Features

- **Large & Binary File Detection**: Flags files exceeding the size threshold (default: `25 MB`), matching common binary extensions, or containing null bytes.
- **Text File Safeguard**: Explicitly skips common source code and text extensions (`.c`, `.cpp`, `.py`, `.ts`, `.md`, `.json`, etc.).
- **Submodule-Aware**: Automatically parses `.gitmodules` and excludes Git submodule paths from scanning.
- **Actionable Output**: Prints copy-pasteable `git lfs track` rules for `.gitattributes` and `git lfs migrate import` options for history migration.
- **Zero External Dependencies**: Uses only the Python standard library across Linux, macOS, and Windows.

## Installation

```bash
pip install git-lfs-advisor-cli
```

Or install directly from source:

```bash
git clone https://github.com/taicaile/git-lfs-advisor.git
cd git-lfs-advisor
pip install .
```

## Usage

Run the CLI from the root of any Git repository:

```bash
git-lfs-advisor
```

### Example Output

```text
Scanning for files larger than 25MB or binary files...
----------------------------------------
Found binary file: 'assets/logo.png' (Reason: Binary content)
Found large file: 'data/sample.bin' (Size: 42.10MB)
----------------------------------------
Scan complete.

--- Suggested git lfs track commands (for .gitattributes) ---
# Run these commands to update your .gitattributes file.
git lfs track "*.bin"
git lfs track "*.png"

--- Suggested git lfs migrate command (for rewriting history) ---
git lfs migrate import --include="*.bin,*.png"
```

## License

Released under the [MIT License](LICENSE).
