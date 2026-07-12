"""Memory layer for agentic coding.

Two kinds, deliberately different in storage:

1. **Project memory** — durable facts about a project (conventions, decisions,
   gotchas). Lives IN the project as `.myagent/memory.md`, so it's transparent,
   editable with any editor, and versioned with the project's own git. Loaded
   into the Builder's instructions each session (small, capped) and appended
   via the agent's `remember` tool.

2. **Chat sessions** — full pydantic-ai message history per project, persisted
   to a local SQLite file so a conversation survives an app restart.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from pydantic_core import to_json

from core.config import PROJECT_ROOT

MEMORY_REL_PATH = Path(".myagent") / "memory.md"
SESSIONS_DB = PROJECT_ROOT / "sessions.sqlite3"

# beyond this the memory file starts costing real tokens on every single call
MEMORY_SOFT_LIMIT_CHARS = 4_000


# ---------------------------------------------------------------------------
# project memory (.myagent/memory.md inside each project)
# ---------------------------------------------------------------------------

def memory_path(project_dir: Path) -> Path:
    return project_dir / MEMORY_REL_PATH


def read_memory(project_dir: Path) -> str:
    p = memory_path(project_dir)
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


def write_memory(project_dir: Path, content: str) -> None:
    p = memory_path(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content.strip() + "\n", encoding="utf-8")


def append_memory(project_dir: Path, note: str) -> None:
    existing = read_memory(project_dir)
    if note.strip() and note.strip() in existing:
        return  # models sometimes re-save known facts — keep memory deduplicated
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    entry = f"- [{stamp}] {note.strip()}"
    write_memory(project_dir, f"{existing}\n{entry}" if existing else f"# Project memory\n\n{entry}")


def memory_instructions(project_dir: Path) -> str:
    """The memory block injected into the Builder's instructions (or '')."""
    content = read_memory(project_dir)
    if not content:
        return (
            "No project memory yet. When you learn a durable fact about this project "
            "(conventions, decisions, gotchas), save it with the remember tool."
        )
    return (
        "PROJECT MEMORY (durable notes from earlier sessions — trust but verify paths still exist):\n"
        f"{content}\n"
        "Add new durable facts with the remember tool; don't re-save what's already here."
    )


# ---------------------------------------------------------------------------
# chat session persistence (SQLite)
# ---------------------------------------------------------------------------

def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(SESSIONS_DB)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS sessions (
            project TEXT PRIMARY KEY, ts TEXT,
            messages_json BLOB, display_json BLOB, last_input_tokens INTEGER
        )"""
    )
    return conn


def save_session(project_dir: Path, messages: list, display: list[dict], last_input_tokens: int) -> None:
    import json

    with _conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO sessions VALUES (?, ?, ?, ?, ?)",
            (
                str(project_dir),
                datetime.now(timezone.utc).isoformat(),
                to_json(messages),
                json.dumps(display),
                last_input_tokens,
            ),
        )


def load_session(project_dir: Path) -> dict | None:
    """Returns {'messages': [...], 'display': [...], 'last_input_tokens': int} or None."""
    import json

    from pydantic_ai.messages import ModelMessagesTypeAdapter

    with _conn() as conn:
        row = conn.execute(
            "SELECT messages_json, display_json, last_input_tokens FROM sessions WHERE project = ?",
            (str(project_dir),),
        ).fetchone()
    if row is None:
        return None
    try:
        return {
            "messages": ModelMessagesTypeAdapter.validate_json(row[0]),
            "display": json.loads(row[1]),
            "last_input_tokens": row[2] or 0,
        }
    except Exception:
        return None  # schema drift after an upgrade — start fresh rather than crash


def clear_session(project_dir: Path) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM sessions WHERE project = ?", (str(project_dir),))
