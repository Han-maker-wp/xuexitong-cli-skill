"""Course list: fetch + parse.

The endpoint is a fragment endpoint (``POST /visit/courselistdata``) that returns an
HTML ``<ul>`` of ``<li class="course ...">`` items.  There is no JSON API, so parsing
is unavoidable — but it is kept in one place and covered by fixtures, so a markup
change breaks exactly one test instead of every command.
"""

from __future__ import annotations

import html as html_lib
import re

from ..errors import NetworkError, NotLoggedIn, ParseError
from . import enc as enc_mod
from .page import is_passport_url
from .session import COURSE_LIST_API

# ``class="course clearfix"`` starts a card; ``class="quit-course ..."`` must NOT match,
# hence the whitespace boundary instead of \b (a hyphen is a word boundary too).
_LI_COURSE = re.compile(r'<li[^>]*\sclass="(?:[^"]*\s)?course(?:\s[^"]*)?"[^>]*>', re.I)
_COURSE_ID = re.compile(r'courseId\s*=\s*["\']?(\d+)', re.I)
_CLAZZ_ID = re.compile(r'clazzId\s*=\s*["\']?(\d+)', re.I)
_PERSON_ID = re.compile(r'personId\s*=\s*["\']?(\d+)', re.I)
# The course name lives on <span class="course-name" title="...">NAME</span>.
_NAME_TAG = re.compile(r'<span[^>]*class="[^"]*course-name[^"]*"[^>]*>', re.I)
_ATTR_TITLE = re.compile(r'\btitle="([^"]{1,160})"', re.I)
_NAME_SPAN = re.compile(r'class="[^"]*course-name[^"]*"[^>]*>([^<]{1,160})<', re.I)
_NAME_ANCHOR = re.compile(r'<h3[^>]*>.*?<a[^>]*>\s*([^<]{1,160})\s*</a>', re.I | re.S)
_TEACHER = re.compile(r'<p\s+class="line2"\s+title="([^"]{1,60})"', re.I)
_SCHOOL = re.compile(r'<p\s+class="[^"]*margint10[^"]*"\s+title="([^"]{1,80})"', re.I)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def parse_courses(html: str) -> list[dict]:
    """Return ``[{courseId, clazzId, cpi, name, teacher, url}]`` in page order."""
    if not html or "<li" not in html:
        return []

    starts = [m.start() for m in _LI_COURSE.finditer(html)]
    if not starts:
        # Fallback: some deployments drop the class attribute but keep the anchors.
        starts = [m.start() for m in re.finditer(r'<li[^>]*courseId\s*=', html)]

    courses: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(html)
        block = html[start:end]

        cid = _COURSE_ID.search(block)
        clz = _CLAZZ_ID.search(block)
        if not (cid and clz):
            continue
        key = (cid.group(1), clz.group(1))
        if key in seen:
            continue
        seen.add(key)

        pid = _PERSON_ID.search(block)
        name = ""
        name_tag = _NAME_TAG.search(block)
        if name_tag:
            tm = _ATTR_TITLE.search(name_tag.group(0))
            if tm:
                name = _clean(tm.group(1))
        if not name:
            for pattern in (_NAME_SPAN, _NAME_ANCHOR):
                m = pattern.search(block)
                if m:
                    name = _clean(m.group(1))
                    if name:
                        break
        if not name:
            name = f"course-{cid.group(1)}"

        teacher = _TEACHER.search(block)
        school = _SCHOOL.search(block)
        courses.append(
            {
                "courseId": cid.group(1),
                "clazzId": clz.group(1),
                "cpi": pid.group(1) if pid else "",
                "name": name,
                "teacher": _clean(teacher.group(1)) if teacher else "",
                "school": _clean(school.group(1)) if school else "",
                "url": (
                    "https://mooc1.chaoxing.com/visit/stucoursemiddle"
                    f"?courseid={cid.group(1)}&clazzid={clz.group(1)}&vc=1"
                ),
            }
        )
    return courses


def find_course(courses: list[dict], query: str) -> dict | None:
    """Match by exact courseId, then exact name, then case-insensitive substring."""
    q = (query or "").strip()
    if not q:
        return None
    for c in courses:
        if c["courseId"] == q:
            return c
    for c in courses:
        if c["name"] == q:
            return c
    ql = q.lower()
    for c in courses:
        if ql in c["name"].lower():
            return c
    return None


def fetch_courses(session) -> list[dict]:
    requester = getattr(session, "post_chaoxing", session.post)
    resp = requester(
        COURSE_LIST_API,
        data={
            "courseType": "1",
            "courseFolderId": "0",
            "courseFolderSize": "-1",
            "digest": "_all",
        },
    )
    if is_passport_url(str(resp.url)):
        raise NotLoggedIn(
            "course list redirected to the login page",
            hint="run `cli-xuexitong auth login`",
        )
    if resp.status_code != 200:
        raise NetworkError(
            f"course list returned HTTP {resp.status_code}",
            hint="the session may have expired; run `auth login --force`",
        )
    return parse_courses(resp.text)


def describe(courses: list[dict], enc_map: dict | None = None) -> str:
    enc_map = enc_map or {}
    from ..output import table

    rows = [
        [
            c["name"][:34],
            c["courseId"],
            c["clazzId"],
            "yes" if enc_mod.get_for(enc_map, c["courseId"]) else "-",
        ]
        for c in courses
    ]
    return table(["course", "courseId", "clazzId", "enc"], rows)


__all__ = ["parse_courses", "find_course", "fetch_courses", "describe", "ParseError"]
