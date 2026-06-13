# Python Sandbox Reference

The `run_python_sandbox` tool executes a small, self-contained Python snippet
in a **pure runtime sandbox** and returns its captured `print()` output.

**There is NO filesystem.** You cannot read, write, or create files. All results
must be emitted via `print()`. Do not attempt to save output to files — there is
nowhere to store them.

## Restrictions

The following are **not allowed** and will return `success=false`:

| Denied pattern | Reason |
|---|---|
| `import os` | Filesystem and process access |
| `import sys` | Interpreter internals |
| `import subprocess` | Process spawning |
| `import pathlib` / `from pathlib` | Filesystem paths |
| `import shutil` | File copy/move operations |
| `import tempfile` | Temporary file creation |
| `import io` | File-like I/O streams |
| `import csv` | File-based CSV reading/writing |
| `import pickle` | File-based object serialization |
| `import shelve` | File-based persistent storage |
| `open(` | Direct file access |
| `__import__` | Dynamic import bypass |
| `.write_text(` / `.write_bytes(` | Filesystem write operations |
| `globals` / `locals` / `vars(` | Scope introspection |
| `compile(` / `getattr(` / `setattr(` / `delattr(` | Runtime code manipulation |

Code exceeding **4 000 characters** is also rejected.
Stdout is capped at **50 000 characters**.
Execution timeout is **15 seconds**.

## Usage Guidance

- This is a **runtime-only sandbox** — no filesystem, no network, no persistence.
- Use for arithmetic, string formatting, date calculations, or small data transformations.
- All output **must** be emitted via `print()` — the return value of the snippet is ignored.
- Do **not** generate code that writes to files, creates CSVs, or saves output to disk.
- Do not use for anything requiring live system data or external network calls.
- Prefer a registered script if one already covers the operation.

## Output Fields

| Field | Description |
|---|---|
| `stdout` | Captured `print()` output (empty string if nothing was printed) |
| `stderr` | Exception message on failure, empty on success |
| `success` | `true` if execution completed without error or denylist violation |
