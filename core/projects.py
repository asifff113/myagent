"""Project registry — work on ANY folder on disk, like "Open Folder" in an IDE.

Two sources, merged:
- subfolders of the workspace root ([workspace] in models.toml), discovered
  automatically;
- folders registered explicitly (any absolute path), stored in
  config/projects.toml so they survive restarts.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from core.config import CONFIG_DIR, Settings

REGISTRY_PATH = CONFIG_DIR / "projects.toml"

_HEADER = """# Registered project folders — anything listed here shows up on the Code page.
# Managed by the UI; safe to edit by hand. Paths may live anywhere on disk.
"""


def _load_registry() -> dict[str, str]:
    if not REGISTRY_PATH.exists():
        return {}
    data = tomllib.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return {name: entry["path"] for name, entry in data.get("projects", {}).items()}


def _save_registry(registry: dict[str, str]) -> None:
    lines = [_HEADER]
    for name, path in sorted(registry.items()):
        # forward slashes keep the TOML free of escape headaches on Windows
        lines.append(f'[projects."{name}"]\npath = "{Path(path).as_posix()}"\n')
    REGISTRY_PATH.write_text("\n".join(lines), encoding="utf-8")


def add_project(path: str | Path) -> tuple[str | None, str | None]:
    """Register a folder. Returns (name, error) — exactly one is set."""
    p = Path(path).expanduser()
    if not p.is_absolute():
        return None, "Use an absolute path (e.g. D:/projects/my-app)."
    if not p.is_dir():
        return None, f"Folder does not exist: {p}"
    if str(p) == p.anchor:
        return None, "Refusing a drive root — the agent would get shell access to the entire drive."
    if p == Path.home():
        return None, "Refusing your home directory — pick a specific project folder inside it."

    registry = _load_registry()
    resolved = str(p.resolve())
    for name, existing in registry.items():
        if str(Path(existing).resolve()) == resolved:
            return name, None  # already registered — idempotent

    name = p.name
    suffix = 2
    while name in registry:
        name = f"{p.name}-{suffix}"
        suffix += 1
    registry[name] = resolved
    _save_registry(registry)
    return name, None


def remove_project(name: str) -> None:
    registry = _load_registry()
    registry.pop(name, None)
    _save_registry(registry)


def list_projects(settings: Settings) -> dict[str, Path]:
    """name -> path: workspace subfolders first, then registered folders."""
    projects: dict[str, Path] = {}
    ws = settings.workspace_path()
    if ws.is_dir():
        for d in sorted(ws.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                projects[d.name] = d
    for name, path in sorted(_load_registry().items()):
        p = Path(path)
        if p.is_dir():
            projects.setdefault(f"{name} (external)", p)
    return projects


def registered_projects() -> dict[str, str]:
    return _load_registry()
