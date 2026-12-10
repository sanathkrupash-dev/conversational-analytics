"""Tiny .env loader, so no extra dependency is needed. Real environment variables win."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        value = value.strip()
        if value[:1] in "'\"" and value[:1] and value.count(value[0]) >= 2:
            value = value[1:value.index(value[0], 1)]
        else:
            value = "" if value.startswith("#") else value.split(" #", 1)[0].strip()  # inline comment
        os.environ.setdefault(key, os.path.expanduser(value) if value.startswith("~") else value)
