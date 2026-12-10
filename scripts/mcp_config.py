"""Print (or install) the settings an MCP client needs to start the semantic-view server.

  python scripts/mcp_config.py                  print the Claude Desktop JSON and Claude Code command
  python scripts/mcp_config.py --install-desktop  add the server to Claude Desktop's config file
                                                (keeps your other servers; saves a .bak copy first)
"""

from __future__ import annotations

import json
import shlex
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "snowflake-semantic-views"
# The virtualenv's python (not its resolved target), so the venv's packages are found.
PYTHON = str(ROOT / ".venv" / "bin" / "python")
SERVER = str(ROOT / "mcp_server" / "server.py")
DESKTOP_CONFIG = Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"


def entry() -> dict:
    return {"command": PYTHON, "args": [SERVER]}


def main():
    if "--install-desktop" in sys.argv:
        DESKTOP_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        cfg = {}
        if DESKTOP_CONFIG.exists() and DESKTOP_CONFIG.read_text().strip():
            cfg = json.loads(DESKTOP_CONFIG.read_text())
            shutil.copy(DESKTOP_CONFIG, DESKTOP_CONFIG.with_suffix(".json.bak"))
        cfg.setdefault("mcpServers", {})[NAME] = entry()
        DESKTOP_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")
        print(f"Added '{NAME}' to {DESKTOP_CONFIG}")
        print("Now quit Claude Desktop completely (Cmd+Q) and open it again.")
        return

    print("Claude Desktop: add this under \"mcpServers\" in")
    print(f"  {DESKTOP_CONFIG}")
    print("(or run `make mcp-install-desktop` to do it for you)\n")
    print(json.dumps({"mcpServers": {NAME: entry()}}, indent=2))
    print("\nClaude Code (terminal), from any folder:\n")
    print(f"  claude mcp add --scope user {NAME} -- {shlex.quote(PYTHON)} {shlex.quote(SERVER)}\n")
    print("MCP Inspector (a web page to try the tools by hand; needs Node.js):\n")
    print(f"  npx @modelcontextprotocol/inspector {shlex.quote(PYTHON)} {shlex.quote(SERVER)}")


if __name__ == "__main__":
    main()
