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
import tempfile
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

    Precedence:
      1. explicit ``--project <path>``
      2. explicit ``XT_CLI_HOME`` environment override
      3. auto-discovered ``.xuexitong/`` in cwd or any ancestor
      4. default ``~/.xuexitong-cli/``
    """
    if project:
        p = Path(project).expanduser()
        if p.name == PROJECT_DIR_NAME or p.is_dir() and (p / "profiles").is_dir():
            root = p
        else:
            root = p / PROJECT_DIR_NAME
        root.mkdir(parents=True, exist_ok=True)
        return root.resolve()

    override = os.environ.get("XT_CLI_HOME")
    if override:
        root = Path(override).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    found = find_project_root()
    if found is not None:
        return found

    root = home_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_profile(profile: str) -> str:
    """Strip unsafe path characters from a profile name (returns '' if none remain)."""
    return "".join(c for c in (profile or "") if c.isalnum() or c in "-_")


def profile_dir(root: Path, profile: str = DEFAULT_PROFILE, *, create: bool = True) -> Path:
    safe = sanitize_profile(profile) or DEFAULT_PROFILE
    p = root / "profiles" / safe
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def atomic_write_text(path: Path, content: str, *, mode: int | None = None) -> None:
    """Write UTF-8 text atomically via temp file + os.replace; optionally chmod (POSIX)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".part")
    try:
        if mode is not None and os.name == "posix":
            os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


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
