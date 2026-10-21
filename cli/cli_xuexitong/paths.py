"""Filesystem layout for cli-xuexitong.

Two storage modes, resolved on every invocation:

  project mode   a ``.xuexitong/`` directory found in the current directory or any
                 parent.  Everything (cookies, enc cache, exports) stays next to the
                 project, so several courses/projects can be kept apart.
  user mode      ``~/.xuexitong-cli/`` (override with ``XT_CLI_HOME``).

Inside the root, each account lives in ``profiles/<name>/``:

  cookies.json   persisted requests cookie jar
  enc_map.json   per-course ``stuenc`` / ``work_enc`` pairs
  meta.json      profile bookkeeping (last login, phone tail, created)
  exports/       generated markdown reports
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_DIR_NAME = ".xuexitong"
USER_DIR_NAME = ".xuexitong-cli"
DEFAULT_PROFILE = "default"


def find_project_root(start: Path | None = None) -> Path | None:
    """Walk up from *start* looking for a ``.xuexitong/`` directory."""
    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        marker = candidate / PROJECT_DIR_NAME
        if marker.is_dir():
            return marker
    return None


def home_root() -> Path:
    override = os.environ.get("XT_CLI_HOME")
    if override:
        return Path(override).expanduser().resolve()
    return Path.home() / USER_DIR_NAME


def resolve_root(project: str | None = None) -> Path:
    """Return the storage root.

    ``--project <path>`` wins, then a discovered ``.xuexitong/``, then the user dir.
    """
    if project:
        p = Path(project).expanduser()
        if p.name == PROJECT_DIR_NAME or p.is_dir() and (p / "profiles").is_dir():
            root = p
        else:
            root = p / PROJECT_DIR_NAME
        root.mkdir(parents=True, exist_ok=True)
        return root.resolve()

    found = find_project_root()
    if found is not None:
        return found

    root = home_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def profile_dir(root: Path, profile: str = DEFAULT_PROFILE) -> Path:
    safe = "".join(c for c in profile if c.isalnum() or c in "-_") or DEFAULT_PROFILE
    p = root / "profiles" / safe
    p.mkdir(parents=True, exist_ok=True)
    return p


def cookies_path(root: Path, profile: str = DEFAULT_PROFILE) -> Path:
    return profile_dir(root, profile) / "cookies.json"


def enc_path(root: Path, profile: str = DEFAULT_PROFILE) -> Path:
    return profile_dir(root, profile) / "enc_map.json"


def meta_path(root: Path, profile: str = DEFAULT_PROFILE) -> Path:
    return profile_dir(root, profile) / "meta.json"


def exports_dir(root: Path, profile: str = DEFAULT_PROFILE) -> Path:
    d = profile_dir(root, profile) / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_profiles(root: Path) -> list[str]:
    base = root / "profiles"
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir())
