"""Print the GitHub release notes for a version: its CHANGELOG.md section, then install steps.

    python scripts/release_notes.py v0.4.0 > notes.md

Exits with an error when CHANGELOG.md has no section for that version, so the release
workflow can't publish a version without saying what's new. Standard library only.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"

INSTALL = """## Install

**Claude Desktop (no terminal):** download **giu-mcp.mcpb** below. In Claude, open
**Settings → Desktop app → Extensions → Advanced settings → Install extension**, pick the file,
and enter your GIU username and password. Updating over an older version keeps your saved login.

**Other AI apps (Claude Code, Cursor, VS Code, …):** with [uv](https://docs.astral.sh/uv/)
installed, run `uvx giu-mcp login`, then `uvx giu-mcp config` for your app's setup snippet.

Full guide: [README](https://github.com/Youssef-Hany-codes/GIU-MCP#readme) ·
All changes: [CHANGELOG](https://github.com/Youssef-Hany-codes/GIU-MCP/blob/main/CHANGELOG.md)
"""


def section(version: str, text: str) -> str:
    """The body of the `## <version> ...` section (without its heading), or "" if missing."""
    version = version.strip().lstrip("v")
    start = re.search(rf"^## v?{re.escape(version)}(?![\w.]).*$", text, re.M)
    if not start:
        return ""
    rest = text[start.end() :]
    end = re.search(r"^## ", rest, re.M)
    return (rest[: end.start()] if end else rest).strip()


BLOCK_START = re.compile(r"^(?:[-*+] |\d+[.)] |#|>|\||```)")


def unwrap(md: str) -> str:
    """Join hard-wrapped lines back into whole paragraphs and list items, since GitHub
    release notes can show each line break as written."""
    out: list[str] = []
    for line in md.splitlines():
        stripped = line.strip()
        if out and out[-1].strip() and stripped and not BLOCK_START.match(stripped) and not out[-1].lstrip().startswith("#"):
            out[-1] = f"{out[-1].rstrip()} {stripped}"
        else:
            out.append(line.rstrip())
    return "\n".join(out) + "\n"


def notes(version: str, text: str) -> str:
    return unwrap(f"## What's new\n\n{section(version, text)}\n\n{INSTALL}")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        raise SystemExit("usage: release_notes.py <version or tag>")
    version = argv[1].strip().lstrip("v")
    text = CHANGELOG.read_text(encoding="utf-8")
    if not section(version, text):
        raise SystemExit(f"CHANGELOG.md has no section for {version}: add '## {version} (date)' with what's new.")
    sys.stdout.write(notes(version, text))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
