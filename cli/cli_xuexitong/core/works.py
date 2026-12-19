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
from .page import is_passport_url
from .session import WORK_LIST_API

_WORK_PATH_RE = r"work/(?:task|dowork|view|doHomeWorkNew|selectWorkQuestion\w*)"
_LI_TASK = re.compile(rf'<li[^>]*(?:data|aria-label)\s*=\s*"[^"]*{_WORK_PATH_RE}[^"]*"[^>]*>', re.I)
_DATA_ATTR = re.compile(rf'data\s*=\s*"([^"]*{_WORK_PATH_RE}[^"]*)"', re.I)
_ARIA = re.compile(r'aria-label\s*=\s*"([^"]*)"')
_REMAIN = re.compile(
    r"(剩余\s*[\d]+\s*(?:天|小时|时|分钟|分)(?:\s*[\d]+\s*(?:小时|时|分钟|分))?(?:\s*[\d]+\s*(?:分钟|分))?|已过期|已结束)"
)
_DEADLINE = re.compile(r"(?:截止时间|截止日期)\s*[:：]?\s*(\d{4}-\d{1,2}-\d{1,2}(?:\s+\d{1,2}:\d{2})?)")
_DATE = re.compile(r"(\d{4}-\d{1,2}-\d{1,2}(?:\s+\d{1,2}:\d{2})?)")

STATUS_UNSUBMITTED = "未交"
STATUS_SUBMITTED = "已交"
KNOWN_STATUS = (STATUS_UNSUBMITTED, STATUS_SUBMITTED, "待批阅", "已批阅", "已完成", "未开始")


_HTML_ENTITY_SEMI = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]+);")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _unescape_html_attr(text: str) -> str:
    """Unescape semicolon-terminated HTML entities (safe for URL attributes with &times=/&reg=)."""
    return _HTML_ENTITY_SEMI.sub(lambda m: html_lib.unescape(m.group(0)), text)


def normalize_url(url: str) -> str:
    url = re.sub(r"\s+", " ", url or "").strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return "https://mooc1.chaoxing.com" + url
    return url


def parse_work_list(html: str) -> list[dict]:
    """Return ``[{title, status, remaining, deadline, workId, answerId, url}]``."""
    if not html or not re.search(_WORK_PATH_RE, html, re.I):
        return []

    starts = [m.start() for m in _LI_TASK.finditer(html)]
    if not starts:
        # last resort: every occurrence of a work URL
        starts = [m.start() for m in re.finditer(rf'data\s*=\s*"[^"]*{_WORK_PATH_RE}', html, re.I)]

    items: list[dict] = []
    seen: set[str] = set()
    for idx, start in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(html)
        block = html[start:end]

        data_m = _DATA_ATTR.search(block)
        url = normalize_url(_unescape_html_attr(data_m.group(1))) if data_m else ""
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
    requester = getattr(session, "get_chaoxing", session.get)
    resp = requester(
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
    if is_passport_url(str(resp.url)):
        raise NotLoggedIn(
            "work list redirected to the login page",
            hint="run `cli-xuexitong auth login`",
        )
    if resp.status_code != 200:
        raise NetworkError(
            f"work list returned HTTP {resp.status_code} for {course['name']}",
            hint="the enc pair may be stale; re-seed it with `enc seed`",
        )
    return parse_work_list(resp.text)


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
    """Convert ``剩余2天3小时15分钟`` (or ``剩余5小时30分``) → total minutes; ``已过期``/``已结束`` → ``-1``; else ``None``."""
    if not text:
        return None
    if "已过期" in text or "已结束" in text:
        return -1
    if "剩余" not in text:
        return None
    days = re.search(r"(\d+)\s*天", text)
    hours = re.search(r"(\d+)\s*小?时", text)
    mins = re.search(r"(\d+)\s*分钟?", text)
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
_Q_OPEN = re.compile(r'<(div)[^>]*class="[^"]*(?:questionLi|singleQuesId)[^"]*"[^>]*>', re.I)
_Q_DATA = re.compile(r'\bdata="(\d+)"', re.I)
_Q_ARIA = re.compile(r'aria-label="题目\s*([^"]*)"', re.I)
_Q_TYPENAME = re.compile(r'\btypeName="([^"]{1,20})"', re.I)
_H3 = re.compile(r'<h3[^>]*class="[^"]*mark_name[^"]*"[^>]*>(.*?)</h3>', re.S | re.I)
_STEM_FALLBACK_OPEN = re.compile(
    r'<(div|h3|h4|p|span)[^>]*class="(?:[^"]*\s)?(?:Zy_TItle|Cy_TItle|qtContent|mark_name)(?:\s[^"]*)?"[^>]*>',
    re.I,
)
_NEW_ZY_OPEN = re.compile(r'<([a-z0-9]+)[^>]*class="[^"]*newZy_TItle[^"]*"[^>]*>', re.I)
_Q_TYPE = re.compile(r'<span[^>]*class="[^"]*colorShallow[^"]*"[^>]*>\s*[（(]([^）)]{1,20})[）)]\s*</span>', re.I)
_TEXTAREA = re.compile(r"<textarea[^>]*>(.*?)</textarea>", re.S | re.I)
_ANSWER_DIV_OPEN = re.compile(r'<(div)[^>]*class="[^"]*eidtDiv[^"]*"[^>]*>', re.I)
_OPT_OPEN = re.compile(r'<(div)[^>]*class="[^"]*clearfix[^"]*"[^>]*>', re.I)
_OPT_NUM = re.compile(
    r'<span[^>]*class="([^"]*num_option[^"]*)"[^>]*>\s*([A-Ja-j]|对|错|√|×|T|F)\s*</span>',
    re.S | re.I,
)
_OPT_TEXT_OPEN = re.compile(r'<(div|p|span)[^>]*class="[^"]*answer_p[^"]*"[^>]*>', re.I)
_CY_UL_OPEN = re.compile(r'<(ul)[^>]*class="[^"]*Cy_ul[^"]*"[^>]*>', re.I)
_INLINE_OPT = re.compile(r'(?:^|\s)([A-J])[.、．]\s*([^\s].*?)(?=\s+[A-J][.、．]\s|$)', re.S)
_IMG_TAG = re.compile(r"""<img\b(?:"[^"]*"|'[^']*'|[^>"'])*>""", re.I)
_IMG_SRC = re.compile(r'\bsrc\s*=\s*["\']([^"\']+)["\']', re.I)
_IMG_ALT = re.compile(r'\balt\s*=\s*["\']([^"\']*)["\']', re.I)
_SCRIPT_BLOCK = re.compile(r"<script\b.*?</script>", re.S | re.I)
_JS_NOISE = re.compile(r"\b(var\s+\w+\s*=|function\s*\(|document\.|window\.|<%)")
_HTML_TAG_RE = re.compile(
    r"</?(?:p|br|div|span|strong|em|b|i|u|s|del|ins|sub|sup|font|a|img|ul|ol|li|"
    r"dl|dt|dd|table|thead|tbody|tfoot|tr|td|th|h[1-6]|pre|code|blockquote|hr|"
    r"section|article|header|footer|figure|figcaption|script|style|noscript|"
    r"iframe|label|input|textarea|math|mrow|mi|mo|mn|msup|msub|mfrac|mspace)\b[^>]*>",
    re.I,
)


def _clean_answer(raw: str, *, is_textarea: bool = False) -> str:
    """Editor templates ship inside <textarea>; strip escaped UEditor HTML and drop JS noise."""
    content = _unescape_html_attr(raw) if is_textarea else raw
    if is_textarea and not _HTML_TAG_RE.search(content):
        text = re.sub(r"[ \t\u00a0]+", " ", content)
        text = re.sub(r" *\n *", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
    else:
        text = _strip_tags(_SCRIPT_BLOCK.sub(" ", content), keep_imgs=True)
    if not text:
        return ""
    if _JS_NOISE.search(text) and len(text) < 400:
        return ""
    return text


_TAG_ALL = re.compile(r"<!--.*?-->|</?[a-zA-Z][^>]*>", re.S)


def _replace_img(m: re.Match) -> str:
    tag = m.group(0)
    src_m = _IMG_SRC.search(tag)
    alt_m = _IMG_ALT.search(tag)
    src = _unescape_html_attr(src_m.group(1)).strip() if src_m else ""
    alt = _clean(alt_m.group(1)) if alt_m else ""
    if src.startswith("//"):
        src = "https:" + src
    if alt and src:
        return f" [img: {alt} ({src})] "
    if src:
        return f" [img: {src}] "
    if alt:
        return f" [img: {alt}] "
    return " "


def _strip_tags(fragment: str, *, keep_imgs: bool = False) -> str:
    img_tokens: list[str] = []
    if keep_imgs and "<img" in fragment.lower():
        def _hold_img(m: re.Match) -> str:
            idx = len(img_tokens)
            img_tokens.append(_replace_img(m))
            return f"\x00IMG{idx}\x00"

        fragment = _IMG_TAG.sub(_hold_img, fragment)
    text = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = _TAG_ALL.sub(" ", text)
    text = html_lib.unescape(text)
    for idx, token in enumerate(img_tokens):
        text = text.replace(f"\x00IMG{idx}\x00", token, 1)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _extract_tag_span(fragment: str, open_match: re.Match) -> tuple[int, int, str]:
    """Return ``(outer_start, outer_end, inner_html)`` respecting nested same-name tags."""
    tag = open_match.group(1).lower()
    inner_start = open_match.end()
    depth = 1
    token_re = re.compile(rf"<(/?){tag}\b[^>]*>", re.I)
    for m in token_re.finditer(fragment, inner_start):
        if m.group(1):
            depth -= 1
            if depth == 0:
                return open_match.start(), m.end(), fragment[inner_start : m.start()]
        elif not m.group(0).endswith("/>"):
            depth += 1
    return open_match.start(), len(fragment), fragment[inner_start:]


def _find_question_blocks(body: str) -> list[str]:
    spans = [(*_extract_tag_span(body, m)[:2], m) for m in _Q_OPEN.finditer(body)]
    if not spans:
        return []
    blocks: list[str] = []
    covered_end = -1
    for i, (start, end, m) in enumerate(spans):
        if start < covered_end:
            continue
        nested = [s for s in spans[i + 1 :] if s[0] < end]
        if len(nested) >= 2:
            continue
        if len(nested) == 1:
            prefix = body[start : nested[0][0]]
            outer_has_own = bool(
                _Q_DATA.search(m.group(0))
                or _H3.search(prefix)
                or _STEM_FALLBACK_OPEN.search(prefix)
            )
            if not outer_has_own:
                continue
        blocks.append(body[start:end])
        covered_end = end
    return blocks


def _extract_options(block: str) -> list[dict]:
    options: list[dict] = []
    covered_end = -1
    for m in _OPT_OPEN.finditer(block):
        if m.start() < covered_end:
            continue
        start, end, _inner = _extract_tag_span(block, m)
        row = block[start:end]
        num_matches = list(_OPT_NUM.finditer(row))
        if not num_matches:
            continue
        if len(num_matches) > 1:
            continue
        covered_end = end
        num_m = num_matches[0]
        cls, raw_choice = num_m.group(1), _clean(num_m.group(2))
        choice = raw_choice.upper() if re.fullmatch(r"[A-Ja-j]|T|F", raw_choice) else raw_choice
        txt_m = _OPT_TEXT_OPEN.search(row)
        text = _strip_tags(_extract_tag_span(row, txt_m)[2], keep_imgs=True) if txt_m else ""
        selected = bool(re.search(r"check_answ|check_answer|\bcur\b|\bactive\b", cls, re.I))
        options.append({"choice": choice, "text": text, "selected": selected})
    if options:
        return options

    # Legacy template: <ul class="Cy_ul"><li>A. ...</li></ul>
    ul_m = _CY_UL_OPEN.search(block)
    if ul_m:
        ul_inner = _extract_tag_span(block, ul_m)[2]
        for li_m in re.finditer(r"<(li)\b([^>]*)>", ul_inner, re.I):
            _s, _e, li_inner = _extract_tag_span(ul_inner, li_m)
            li_attrs = li_m.group(2)
            plain = _strip_tags(li_inner, keep_imgs=True)
            if not plain:
                continue
            cm = re.match(r"^([A-Ja-j])[.、．\s]+(.*)$", plain, re.S)
            if cm:
                ch, txt = cm.group(1).upper(), cm.group(2).strip()
            elif plain in ("对", "错", "正确", "错误", "√", "×"):
                ch, txt = plain, plain
            else:
                ch, txt = "", plain
            selected = bool(
                re.search(r"\b(?:check\w*|cur|active)\b", li_attrs, re.I)
                or re.search(r"\bchecked\b", li_inner, re.I)
            )
            options.append({"choice": ch, "text": txt, "selected": selected})
        if options:
            return options

    ad_m = _ANSWER_DIV_OPEN.search(block)
    if ad_m:
        plain = _strip_tags(_extract_tag_span(block, ad_m)[2], keep_imgs=True)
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

    # Slice out the answer form: from the first details/mark container past the last question to </form>.
    starts = [m.start() for m in (_DETAIL_HEAD.search(html), _DETAIL_TABLE.search(html)) if m]
    body = ""
    if starts:
        begin = min(starts)
        slice_tail = html[begin:]
        last_q_end = 0
        for qm in _Q_OPEN.finditer(slice_tail):
            last_q_end = max(last_q_end, _extract_tag_span(slice_tail, qm)[1])
        end_m = _FORM_END.search(slice_tail, last_q_end) if last_q_end else _FORM_END.search(slice_tail)
        body = slice_tail[: end_m.end()] if end_m else slice_tail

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
    q_blocks = _find_question_blocks(body or html)
    for idx, block in enumerate(q_blocks):
        open_tag = _Q_OPEN.search(block)
        head = open_tag.group(0) if open_tag else ""
        qid_m = _Q_DATA.search(head)
        no_m = _Q_ARIA.search(head)
        tname_m = _Q_TYPENAME.search(head)
        qid = qid_m.group(1) if qid_m else ""
        no = _strip_tags(no_m.group(1)) if no_m else str(idx + 1)
        no = re.sub(r"[.．、]\s*$", "", no).strip() or str(idx + 1)

        h3 = _H3.search(block)
        if h3:
            stem_html = h3.group(1)
        else:
            fb = _STEM_FALLBACK_OPEN.search(block)
            stem_html = _extract_tag_span(block, fb)[2] if fb else ""

        type_m = _Q_TYPE.search(stem_html)
        new_zy_m = _NEW_ZY_OPEN.search(block)
        qtype = (
            _strip_tags(type_m.group(1))
            if type_m
            else (_clean(tname_m.group(1)) if tname_m else "")
        )
        if not qtype and new_zy_m:
            qtype = re.sub(r"[【】\s]", "", _strip_tags(_extract_tag_span(block, new_zy_m)[2]))

        stem = _strip_tags(stem_html, keep_imgs=True)
        stem = re.sub(r"^\d{1,3}(?:\.(?!\d)\s*|[、．]\s*|\s+(?=[(（]))", "", stem)
        if qtype:
            stem = stem.replace(f"({qtype})", "").replace(f"（{qtype}）", "").strip()

        options = _extract_options(block)

        ta_answers = [
            cleaned
            for ta in _TEXTAREA.finditer(block)
            if (cleaned := _clean_answer(ta.group(1), is_textarea=True))
        ]
        answer = " | ".join(ta_answers)
        if not answer and options:
            chosen = [o["choice"] for o in options if o["selected"]]
            if chosen:
                answer = "".join(chosen)
        if not answer and not options:
            ad_answers: list[str] = []
            ad_covered = -1
            for ad_m in _ANSWER_DIV_OPEN.finditer(block):
                if ad_m.start() < ad_covered:
                    continue
                _s, end, inner = _extract_tag_span(block, ad_m)
                ad_covered = end
                cleaned = _clean_answer(inner)
                if cleaned:
                    ad_answers.append(cleaned)
            answer = " | ".join(ad_answers)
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
