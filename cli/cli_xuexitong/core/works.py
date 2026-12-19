"""Homework list: fetch + parse.

``GET /mooc2/work/list`` requires four query params: ``courseId``, ``classId``,
``cpi`` and a per-(course, student) ``stuenc``/``enc`` pair.  The pair is stable, so
it is cached once per course in ``enc_map.json`` instead of being re-scraped.

The response is HTML — each entry is an ``<li>`` whose ``data`` attribute carries the
detail URL (with ``workId`` / ``answerId``) and whose ``aria-label`` is
``"<title>;<status>"``.
"""

from __future__ import annotations

import datetime as _dt
import html as html_lib
import re
from urllib.parse import parse_qs, urlparse

from ..errors import NetworkError, NotFound, NotLoggedIn
from .session import WORK_LIST_API

_LI_TASK = re.compile(r'<li[^>]*(?:data|aria-label)\s*=\s*"[^"]*work/task[^"]*"[^>]*>', re.I)
_DATA_ATTR = re.compile(r'data\s*=\s*"([^"]*work/task[^"]*)"', re.I)
_ARIA = re.compile(r'aria-label\s*=\s*"([^"]*)"')
_REMAIN = re.compile(
    r"(剩余\s*[\d]+\s*(?:天|小时|分钟)(?:\s*[\d]+\s*(?:小时|分钟))?(?:\s*[\d]+\s*分钟)?|已过期|已结束)"
)
_DEADLINE = re.compile(r"(?:截止时间|截止日期)\s*[:：]?\s*(\d{4}-\d{1,2}-\d{1,2}(?:\s+\d{1,2}:\d{2})?)")
_DATE = re.compile(r"(\d{4}-\d{1,2}-\d{1,2}(?:\s+\d{1,2}:\d{2})?)")

STATUS_UNSUBMITTED = "未交"
STATUS_SUBMITTED = "已交"
KNOWN_STATUS = (STATUS_UNSUBMITTED, STATUS_SUBMITTED, "待批阅", "已批阅", "已完成", "未开始")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def normalize_url(url: str) -> str:
    url = _clean(url)
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return "https://mooc1.chaoxing.com" + url
    return url


def parse_work_list(html: str) -> list[dict]:
    """Return ``[{title, status, remaining, deadline, workId, answerId, url}]``."""
    if not html or "work/task" not in html:
        return []

    starts = [m.start() for m in _LI_TASK.finditer(html)]
    if not starts:
        # last resort: every occurrence of a work/task URL
        starts = [m.start() for m in re.finditer(r'data\s*=\s*"[^"]*work/task', html)]

    items: list[dict] = []
    seen: set[str] = set()
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(html)
        block = html[start:end]

        data_m = _DATA_ATTR.search(block)
        url = normalize_url(data_m.group(1)) if data_m else ""
        qs = parse_qs(urlparse(url).query) if url else {}
        work_id = (qs.get("workId") or qs.get("workid") or [""])[0]
        answer_id = (qs.get("answerId") or [""])[0]
        key = work_id or url
        if key and key in seen:
            continue
        if key:
            seen.add(key)

        aria_m = _ARIA.search(block)
        raw_label = _clean(aria_m.group(1)) if aria_m else ""
        parts = re.split(r"[;；]", raw_label) if raw_label else [""]
        title = parts[0].strip()
        status = parts[1].strip() if len(parts) > 1 else ""

        plain = re.sub(r"<[^>]+>", " ", block)
        plain = _clean(plain)
        remain = _REMAIN.search(plain)
        deadline = _DEADLINE.search(plain) or _DATE.search(plain)

        if not title:
            title = f"work-{work_id}" if work_id else "?"
        if not status:
            for known in KNOWN_STATUS:
                if known in plain:
                    status = known
                    break
        items.append(
            {
                "title": title,
                "status": status or "?",
                "remaining": _clean(remain.group(1)) if remain else "",
                "deadline": deadline.group(1) if deadline else "",
                "workId": work_id,
                "answerId": answer_id,
                "url": url,
            }
        )
    return items


def fetch_work_list(session, course: dict, enc: dict) -> list[dict]:
    resp = session.get(
        WORK_LIST_API,
        params={
            "courseId": course["courseId"],
            "classId": course["clazzId"],
            "cpi": course.get("cpi", ""),
            "ut": "s",
            "stuenc": enc["stuenc"],
            "enc": enc["work_enc"],
        },
    )
    if resp.status_code != 200:
        raise NetworkError(
            f"work list returned HTTP {resp.status_code} for {course['name']}",
            hint="the enc pair may be stale; re-seed it with `enc seed`",
        )
    items = parse_work_list(resp.text)
    if not items and "passport2" in str(resp.url):
        raise NotLoggedIn(
            "work list redirected to the login page",
            hint="run `cli-xuexitong auth login`",
        )
    return items


def require_course(courses: list[dict], query: str) -> dict:
    from .courses import find_course

    hit = find_course(courses, query)
    if hit is None:
        names = ", ".join(c["name"] for c in courses[:8]) or "(none)"
        raise NotFound(
            f"course '{query}' not found",
            hint=f"available: {names}",
        )
    return hit


def parse_remaining_minutes(text: str) -> int | None:
    """Convert ``剩余2天3小时15分钟`` → total minutes; ``已过期``/``已结束`` → ``-1``; else ``None``."""
    if not text:
        return None
    if "已过期" in text or "已结束" in text:
        return -1
    if "剩余" not in text:
        return None
    days = re.search(r"(\d+)\s*天", text)
    hours = re.search(r"(\d+)\s*小时", text)
    mins = re.search(r"(\d+)\s*分钟", text)
    if not (days or hours or mins):
        return None
    return (
        (int(days.group(1)) * 1440 if days else 0)
        + (int(hours.group(1)) * 60 if hours else 0)
        + (int(mins.group(1)) if mins else 0)
    )


def item_due_minutes(item: dict, now: _dt.datetime | None = None) -> int | None:
    """Return minutes until due (negative if expired), or ``None`` if unknown."""
    rem = parse_remaining_minutes(item.get("remaining", ""))
    if rem is not None:
        return rem
    dl = (item.get("deadline") or "").strip()
    if not dl:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = _dt.datetime.strptime(dl, fmt)
            if fmt == "%Y-%m-%d":
                dt = dt.replace(hour=23, minute=59)
            ref = now or _dt.datetime.now()
            return int((dt - ref).total_seconds() // 60)
        except ValueError:
            continue
    return None


def sort_by_due(items: list[dict], now: _dt.datetime | None = None) -> list[dict]:
    """Order items with soonest upcoming deadline first, then expired, then unknown."""

    def key(it: dict):
        mins = item_due_minutes(it, now=now)
        if mins is None:
            return (2, 0, it.get("title", ""))
        if mins < 0:
            return (1, mins, it.get("title", ""))
        return (0, mins, it.get("title", ""))

    return sorted(items, key=key)


def filter_items(
    items: list[dict],
    status: str | None = None,
    due_days: int | None = None,
    *,
    now: _dt.datetime | None = None,
) -> list[dict]:
    out = list(items)
    if status and status != "全部":
        out = [i for i in out if status in i["status"]]
    if due_days is not None:
        limit = due_days * 1440
        filtered: list[dict] = []
        for it in out:
            mins = item_due_minutes(it, now=now)
            if mins is not None and 0 <= mins <= limit:
                filtered.append(it)
        out = filtered
    return out


def describe(items: list[dict]) -> str:
    from ..output import table

    rows = []
    for it in items:
        when = it["deadline"] or it["remaining"] or ""
        rows.append([it["status"], it["title"][:40], when, it["workId"]])
    return table(["status", "title", "deadline / remaining", "workId"], rows)


# --------------------------------------------------------------------- detail page
# The detail page is server-rendered, but 90% of the markup is hidden modal templates
# and toolbar buttons.  Blindly converting the whole document to text buries the actual
# questions under ~500 characters of "提示 / 知道了 / 暂时保存".  So we anchor on the
# real containers instead.

_DETAIL_TITLE = re.compile(r'<h2[^>]*class="[^"]*mark_title[^"]*"[^>]*>(.*?)</h2>', re.S | re.I)
_DETAIL_HEAD = re.compile(r'<div[^>]*class="[^"]*detailsHead[^"]*"[^>]*>', re.I)
_DETAIL_TABLE = re.compile(r'<div[^>]*class="[^"]*mark_table[^"]*"[^>]*>', re.I)
_FORM_END = re.compile(r"</form>", re.I)
_META_ROW = re.compile(r"<span[^>]*>([^<]{1,40})</span>", re.I)
_META_TIME = re.compile(r"作答开始时间\s*[:：]?\s*<em>([^<]+)</em>", re.I)
_GROUP = re.compile(r"([一二三四五六七八九十]+\.\s*[^<（(]{1,24}[（(]\s*共\s*\d+\s*题[^）)]*[）)])")
# Each question is a <div class="... questionLi|singleQuesId ..." data="<qid>" aria-label="题目 N.">
_Q_OPEN = re.compile(r'<div[^>]*class="[^"]*(?:questionLi|singleQuesId)[^"]*"[^>]*>', re.I)
_Q_DATA = re.compile(r'\bdata="(\d+)"', re.I)
_Q_ARIA = re.compile(r'aria-label="题目\s*([^"]*)"', re.I)
_Q_TYPENAME = re.compile(r'\btypeName="([^"]{1,20})"', re.I)
_H3 = re.compile(r'<h3[^>]*class="[^"]*mark_name[^"]*"[^>]*>(.*?)</h3>', re.S | re.I)
_NEW_ZY_TITLE = re.compile(r'class="[^"]*newZy_TItle[^"]*"[^>]*>(.*?)</', re.S | re.I)
_Q_TYPE = re.compile(r'<span[^>]*class="[^"]*colorShallow[^"]*"[^>]*>\s*[（(]([^）)]{1,20})[）)]\s*</span>', re.I)
_TEXTAREA = re.compile(r"<textarea[^>]*>(.*?)</textarea>", re.S | re.I)
_ANSWER_DIV = re.compile(r'<div[^>]*class="[^"]*eidtDiv[^"]*"[^>]*>(.*?)</div>', re.S | re.I)
_OPT_OPEN = re.compile(r'<div[^>]*class="[^"]*clearfix[^"]*"[^>]*>', re.I)
_OPT_NUM = re.compile(r'<span[^>]*class="([^"]*num_option[^"]*)"[^>]*>\s*([A-G])\s*</span>', re.S | re.I)
_OPT_TEXT_OPEN = re.compile(r'<(div|p|span)[^>]*class="[^"]*answer_p[^"]*"[^>]*>', re.I)
_INLINE_OPT = re.compile(r'(?:^|\s)([A-G])[.、．]\s*([^\s].*?)(?=\s+[A-G][.、．]\s|$)')
_SCRIPT_BLOCK = re.compile(r"<script\b.*?</script>", re.S | re.I)
_JS_NOISE = re.compile(r"\b(var\s+\w+\s*=|function\s*\(|document\.|window\.|<%)")


def _clean_answer(raw: str) -> str:
    """Editor templates ship inside <textarea>; drop anything that is really JS."""
    text = _strip_tags(_SCRIPT_BLOCK.sub(" ", raw))
    if not text:
        return ""
    if _JS_NOISE.search(text) and len(text) < 400:
        return ""
    return text


_TAG_ALL = re.compile(r"<[^>]+>")


def _strip_tags(fragment: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = _TAG_ALL.sub(" ", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _extract_tag_inner(fragment: str, open_match: re.Match) -> str:
    """Return inner HTML of *open_match*, respecting nested tags of the same name."""
    tag = open_match.group(1).lower()
    start = open_match.end()
    depth = 1
    token_re = re.compile(rf"<(/?){tag}\b[^>]*>", re.I)
    for m in token_re.finditer(fragment, start):
        if m.group(1):
            depth -= 1
            if depth == 0:
                return fragment[start : m.start()]
        elif not m.group(0).endswith("/>"):
            depth += 1
    return fragment[start:]


def _extract_options(block: str) -> list[dict]:
    options: list[dict] = []
    starts = [m.start() for m in _OPT_OPEN.finditer(block)]
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(block)
        row = block[start:end]
        num_m = _OPT_NUM.search(row)
        if not num_m:
            continue
        cls, choice = num_m.group(1), num_m.group(2).upper()
        txt_m = _OPT_TEXT_OPEN.search(row)
        text = _strip_tags(_extract_tag_inner(row, txt_m)) if txt_m else ""
        selected = bool(re.search(r"check_answ|check_answer|\bcur\b|\bactive\b", cls, re.I))
        options.append({"choice": choice, "text": text, "selected": selected})
    if options:
        return options
    ad = _ANSWER_DIV.search(block)
    if ad:
        plain = _strip_tags(ad.group(1))
        found = _INLINE_OPT.findall(plain)
        if len(found) >= 2:
            return [{"choice": ch.upper(), "text": txt.strip(), "selected": False} for ch, txt in found]
    return []


def parse_work_detail(html: str, max_chars: int = 12000) -> dict:
    """Structured view of a homework detail page.

    Returns ``{title, meta, groups, questions, text}`` where ``questions`` is
    ``[{qid, no, type, stem, options, answer}]``.  Falls back to the whole-document text
    when the expected containers are missing (the page layout does change).
    """
    from .page import html_to_text

    title_m = _DETAIL_TITLE.search(html)
    title = _strip_tags(title_m.group(1)) if title_m else ""

    # Slice out the answer form: from the first details/mark container to </form>.
    starts = [m.start() for m in (_DETAIL_HEAD.search(html), _DETAIL_TABLE.search(html)) if m]
    body = ""
    if starts:
        begin = min(starts)
        end_m = _FORM_END.search(html, begin)
        body = html[begin : end_m.end() if end_m else begin + 60000]

    meta: dict[str, str] = {}
    for m in _META_ROW.finditer(body or html):
        label = _strip_tags(m.group(1))
        if ":" in label or "：" in label:
            parts = re.split(r"[:：]", label, maxsplit=1)
            meta[parts[0].strip()] = parts[1].strip() if len(parts) > 1 else ""
    t_m = _META_TIME.search(body or html)
    if t_m:
        meta["作答开始时间"] = _strip_tags(t_m.group(1))

    groups = [g.group(1).strip() for g in _GROUP.finditer(_strip_tags(body or html))]

    questions: list[dict] = []
    starts_q = [m.start() for m in _Q_OPEN.finditer(body)]
    for idx, start in enumerate(starts_q):
        end = starts_q[idx + 1] if idx + 1 < len(starts_q) else len(body)
        block = body[start:end]
        open_tag = _Q_OPEN.search(block)
        head = open_tag.group(0) if open_tag else ""
        qid_m = _Q_DATA.search(head)
        no_m = _Q_ARIA.search(head)
        tname_m = _Q_TYPENAME.search(head)
        qid = qid_m.group(1) if qid_m else ""
        no = _strip_tags(no_m.group(1)) if no_m else str(idx + 1)
        no = re.sub(r"[.．、]\s*$", "", no).strip() or str(idx + 1)
        h3 = _H3.search(block)
        stem_html = h3.group(1) if h3 else ""
        type_m = _Q_TYPE.search(stem_html)
        new_zy = _NEW_ZY_TITLE.search(block)
        qtype = (
            _strip_tags(type_m.group(1))
            if type_m
            else (_clean(tname_m.group(1)) if tname_m else "")
        )
        if not qtype and new_zy:
            qtype = re.sub(r"[【】\s]", "", _strip_tags(new_zy.group(1)))
        stem = _strip_tags(stem_html)
        stem = re.sub(r"^\d+\s*[.、]?\s*", "", stem)
        if qtype:
            stem = stem.replace(f"({qtype})", "").replace(f"（{qtype}）", "").strip()

        options = _extract_options(block)

        answer = ""
        ta = _TEXTAREA.search(block)
        if ta:
            answer = _clean_answer(ta.group(1))
        if not answer and options:
            chosen = [o["choice"] for o in options if o["selected"]]
            if chosen:
                answer = "".join(chosen)
        if not answer and not options:
            ad = _ANSWER_DIV.search(block)
            if ad:
                answer = _clean_answer(ad.group(1))
        questions.append(
            {
                "qid": qid,
                "no": no,
                "type": qtype,
                "stem": stem,
                "options": options,
                "answer": answer,
            }
        )

    text = html_to_text(body, max_chars=max_chars) if body else html_to_text(html, max_chars=max_chars)
    return {"title": title, "meta": meta, "groups": groups, "questions": questions, "text": text}


__all__ = [
    "parse_work_list",
    "parse_work_detail",
    "parse_remaining_minutes",
    "item_due_minutes",
    "sort_by_due",
    "fetch_work_list",
    "normalize_url",
    "require_course",
    "filter_items",
    "describe",
    "STATUS_UNSUBMITTED",
    "STATUS_SUBMITTED",
]
