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
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..errors import ConfigError
from ..paths import atomic_write_text, enc_path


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
    atomic_write_text(p, json.dumps(data, ensure_ascii=False, indent=1))
    return p


def parse_enc_url(url: str) -> tuple[str, str, str]:
    """Extract ``(course_id, stuenc, work_enc)`` from a ``mooc2/work/list`` URL."""
    cleaned = re.sub(r"&(?:amp|#0*38|#x0*26);", "&", (url or "").strip(), flags=re.I)
    qs = parse_qs(urlparse(cleaned).query)
    cid = (qs.get("courseId") or qs.get("courseid") or [""])[0].strip()
    stuenc = (qs.get("stuenc") or [""])[0].strip()
    work_enc = (qs.get("enc") or qs.get("work_enc") or [""])[0].strip()
    return cid, stuenc, work_enc


def import_file(root: str | Path, profile: str, src_path: str | Path) -> dict:
    """Import/merge an ``enc_map.json`` (e.g. from chaoxing-mcp) into this profile."""
    p = Path(src_path).expanduser()
    if not p.is_file():
        raise ConfigError(
            f"enc map file not found: {p}",
            hint="pass the path to an existing enc_map.json",
        )
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ConfigError(f"failed to parse {p.name}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{p.name} must contain a JSON object keyed by courseId")

    data = load(root, profile)
    imported = 0
    skipped = 0
    for cid, entry in raw.items():
        clean_cid = str(cid or "").strip()
        if clean_cid and _is_valid_entry(entry):
            assert isinstance(entry, dict)
            clean_name = str(entry.get("course_name") or "").strip()
            data[clean_cid] = {
                "stuenc": str(entry["stuenc"]).strip(),
                "work_enc": str(entry["work_enc"]).strip(),
                "added": str(entry.get("added") or time.strftime("%Y-%m-%d")),
                **({"course_name": clean_name} if clean_name else {}),
            }
            imported += 1
        else:
            skipped += 1
    save(root, profile, data)
    return {"imported": imported, "skipped": skipped, "total": len(data)}


def _is_valid_entry(entry: object) -> bool:
    return (
        isinstance(entry, dict)
        and bool(str(entry.get("stuenc") or "").strip())
        and bool(str(entry.get("work_enc") or "").strip())
    )


def seed(
    root: str | Path,
    profile: str,
    course_id: str,
    stuenc: str,
    work_enc: str,
    course_name: str = "",
) -> dict:
    cid = str(course_id or "").strip()
    clean_stuenc = str(stuenc or "").strip()
    clean_work_enc = str(work_enc or "").strip()
    clean_name = str(course_name or "").strip()
    if not cid or not clean_stuenc or not clean_work_enc:
        raise ConfigError(
            "seed needs course_id, stuenc and enc",
            hint=(
                "open the course's 作业 tab in a browser, copy `stuenc=` and `enc=` "
                "from the work/list URL, then re-run `enc seed`"
            ),
        )
    data = load(root, profile)
    prev = data.get(cid) if isinstance(data.get(cid), dict) else {}
    final_name = clean_name or str(prev.get("course_name") or "").strip()
    data[cid] = {
        "stuenc": clean_stuenc,
        "work_enc": clean_work_enc,
        "added": time.strftime("%Y-%m-%d"),
        **({"course_name": final_name} if final_name else {}),
    }
    save(root, profile, data)
    return data[cid]


def remove(root: str | Path, profile: str, course_id: str) -> bool:
    data = load(root, profile)
    if str(course_id) not in data:
        return False
    del data[str(course_id)]
    save(root, profile, data)
    return True


def get_for(data: dict, course_id: str) -> dict | None:
    entry = data.get(str(course_id))
    if not _is_valid_entry(entry):
        return None
    assert isinstance(entry, dict)
    return {
        **entry,
        "stuenc": str(entry["stuenc"]).strip(),
        "work_enc": str(entry["work_enc"]).strip(),
    }


def describe(data: dict, courses: list[dict] | None = None) -> str:
    from ..output import table

    names = {c["courseId"]: c["name"] for c in (courses or [])}
    rows = []
    for cid, entry in data.items():
        if isinstance(entry, dict):
            cname = str(entry.get("course_name") or names.get(cid) or "-")[:34]
            added = str(entry.get("added") or "-")
            state = "ok" if _is_valid_entry(entry) else "incomplete"
        else:
            cname = str(names.get(cid) or "-")[:34]
            added = "-"
            state = "corrupt"
        rows.append([cname, cid, added, state])
    return table(["course", "courseId", "seeded", "state"], rows)


__all__ = ["load", "save", "seed", "remove", "get_for", "describe", "parse_enc_url", "import_file"]
