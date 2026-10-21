"""Per-course ``stuenc`` / ``enc`` cache.

The homework list endpoint rejects requests without this pair, and the pair is stable
for a given (course, class, student).  It can only be obtained from a real browser
session, so it is seeded once by hand and then reused forever:

    cli-xuexitong enc seed --course 高等数学 --stuenc <v> --enc <v>

File format (``enc_map.json``) is compatible with chaoxing-mcp's, so an existing
cache can be copied over as-is::

    {"<courseId>": {"stuenc": "...", "work_enc": "...", "added": "2026-09-19"}}
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from ..errors import ConfigError
from ..paths import enc_path


def load(root: str | Path, profile: str = "default") -> dict:
    p = enc_path(Path(root), profile)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save(root: str | Path, profile: str, data: dict) -> Path:
    p = enc_path(Path(root), profile)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def seed(
    root: str | Path,
    profile: str,
    course_id: str,
    stuenc: str,
    work_enc: str,
    course_name: str = "",
) -> dict:
    if not course_id or not stuenc or not work_enc:
        raise ConfigError(
            "seed needs course_id, stuenc and enc",
            hint=(
                "open the course's 作业 tab in a browser, copy `stuenc=` and `enc=` "
                "from the work/list URL, then re-run `enc seed`"
            ),
        )
    data = load(root, profile)
    data[str(course_id)] = {
        "stuenc": stuenc.strip(),
        "work_enc": work_enc.strip(),
        "added": time.strftime("%Y-%m-%d"),
        **({"course_name": course_name} if course_name else {}),
    }
    save(root, profile, data)
    return data[str(course_id)]


def remove(root: str | Path, profile: str, course_id: str) -> bool:
    data = load(root, profile)
    if str(course_id) not in data:
        return False
    del data[str(course_id)]
    save(root, profile, data)
    return True


def get_for(data: dict, course_id: str) -> dict | None:
    entry = data.get(str(course_id))
    if not entry:
        return None
    if not entry.get("stuenc") or not entry.get("work_enc"):
        return None
    return entry


def describe(data: dict, courses: list[dict] | None = None) -> str:
    from ..output import table

    names = {c["courseId"]: c["name"] for c in (courses or [])}
    rows = [
        [
            (entry.get("course_name") or names.get(cid) or "-")[:34],
            cid,
            entry.get("added", "-"),
            "ok" if entry.get("stuenc") and entry.get("work_enc") else "incomplete",
        ]
        for cid, entry in data.items()
    ]
    return table(["course", "courseId", "seeded", "state"], rows)


__all__ = ["load", "save", "seed", "remove", "get_for", "describe"]
