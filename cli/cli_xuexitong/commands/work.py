"""``work`` — homework dashboard, detail view, markdown export."""

from __future__ import annotations

import time
from pathlib import Path

import click

from ..core import enc as enc_mod
from ..core.page import is_passport_url, validate_chaoxing_url
from ..core.works import (
    STATUS_SUBMITTED,
    STATUS_UNSUBMITTED,
    describe,
    fetch_work_list,
    filter_items,
    item_due_minutes,
    parse_work_detail,
    sort_by_due,
)
from ..errors import NetworkError, NotFound, NotLoggedIn, UsageError
from ..paths import atomic_write_text, exports_dir
from ._common import app_of, emit, handle_errors


def _md_cell(value: str) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ").strip()


def _collect(app, course_query: str | None, scan_all: bool) -> tuple[list[dict], list[dict]]:
    """Return ``(items, skipped_courses)``; items carry a ``course`` field."""
    courses = app.courses()
    enc = app.enc_map()

    if course_query:
        targets = [app.resolve_course(course_query)]
    elif scan_all:
        targets = courses
    else:
        targets = []

    items: list[dict] = []
    skipped: list[dict] = []
    for c in targets:
        entry = enc_mod.get_for(enc, c["courseId"])
        if not entry:
            skipped.append({"courseId": c["courseId"], "course": c["name"]})
            continue
        try:
            got = fetch_work_list(app.session(), c, entry)
        except Exception as exc:  # one bad course must not kill the whole scan
            skipped.append({"courseId": c["courseId"], "course": c["name"], "error": str(exc)[:120]})
            continue
        for it in got:
            items.append({**it, "course": c["name"], "courseId": c["courseId"], "clazzId": c["clazzId"]})
        if scan_all:
            app.renderer.note(f"  scanned {c['name']} — {len(got)} entries")
    return items, skipped


@click.group()
def work():
    """Homework: list, inspect, export."""


@work.command("list")
@click.option("--course", help="Course name substring or courseId.")
@click.option("--all", "scan_all", is_flag=True, help="Scan every course that has a cached enc.")
@click.option("--status", default=None, help="Filter: 未交 / 已交 / 待批阅 / 已批阅.")
@click.pass_context
@handle_errors
def list_cmd(ctx, course, scan_all, status):
    """List homework entries.

    \b
    Examples:
      cli-xuexitong work list --course 数学
      cli-xuexitong --json work list --all --status 未交
    """
    app = app_of(ctx)
    if not course and not scan_all:
        raise NotFound(
            "nothing to scan",
            hint="pass --course <name> for one course, or --all for every course with a cached enc",
        )
    items, skipped = _collect(app, course, scan_all)
    items = filter_items(items, status=status)

    data = {
        "count": len(items),
        "unsubmitted": sum(1 for i in items if STATUS_UNSUBMITTED in i["status"]),
        "items": items,
        "skipped": skipped,
    }
    human = describe(items)
    missing_enc = [s for s in skipped if not s.get("error")]
    failed_scan = [s for s in skipped if s.get("error")]
    if failed_scan:
        human += "\n\nscan errors:\n" + "\n".join(
            f"  - {s['course']} ({s['courseId']}): {s['error']}" for s in failed_scan
        )
    if missing_enc:
        human += "\n\nno enc cached (run `enc seed`):\n" + "\n".join(
            f"  - {s['course']} ({s['courseId']})" for s in missing_enc
        )
    emit(app, data, human)


@work.command("show")
@click.argument("work_id")
@click.option("--course", help="Course name substring or courseId (speeds up the lookup).")
@click.option("--raw", is_flag=True, help="Print the whole page as plain text instead of structured questions.")
@click.option("--max-chars", default=6000, show_default=True, help="Truncate raw page text.")
@click.pass_context
@handle_errors
def show_cmd(ctx, work_id, course, raw, max_chars):
    """Fetch one homework and parse its questions.

    \b
    Example:
      cli-xuexitong work show 12345678 --course 数学
      cli-xuexitong --json work show 12345678 --course 数学
    """
    app = app_of(ctx)
    if max_chars <= 0:
        raise UsageError("--max-chars must be a positive integer")
    items, _ = _collect(app, course, scan_all=not course)
    hit = next((i for i in items if i["workId"] == str(work_id)), None)
    if hit is None:
        raise NotFound(
            f"workId {work_id} not found in the scanned courses",
            hint="run `work list --all` to see valid ids; unscanned courses need `enc seed` first",
        )
    target_url = validate_chaoxing_url(hit["url"])
    resp = app.session().get_chaoxing(target_url)
    if is_passport_url(str(resp.url)):
        raise NotLoggedIn(
            "work detail redirected to the login page",
            hint="run `cli-xuexitong auth login`",
        )
    if resp.status_code != 200:
        raise NetworkError(
            f"work detail returned HTTP {resp.status_code}",
            hint="try `auth login --force` or open the URL in a browser",
        )
    detail = parse_work_detail(resp.text, max_chars=max_chars)
    data = {
        "workId": hit["workId"],
        "course": hit["course"],
        "status": hit["status"],
        "deadline": hit["deadline"],
        "url": hit["url"],
        "title": detail["title"] or hit["title"],
        "meta": detail["meta"],
        "groups": detail["groups"],
        "questions": detail["questions"],
        "text": detail["text"][:max_chars] if raw else "",
    }

    if raw:
        human = detail["text"][:max_chars]
    else:
        lines = [
            f"  {data['title']}",
            f"  course   {data['course']}",
            f"  status   {data['status']}",
        ]
        if detail["meta"]:
            lines.append("  " + "  ".join(f"{k} {v}" for k, v in detail["meta"].items()))
        lines.append(f"  url      {data['url']}")
        if detail["groups"]:
            lines.append("")
            for g in detail["groups"]:
                lines.append(f"  {g}")
        if detail["questions"]:
            lines.append("")
            for q in detail["questions"]:
                head = f"  {q['no']}. " + (f"({q['type']}) " if q["type"] else "")
                lines.append(head + q["stem"].replace("\n", "\n     "))
                for opt in q.get("options") or []:
                    mark = " [已选]" if opt.get("selected") else ""
                    label = f"{opt['choice']}. {opt['text']}" if opt.get("choice") else opt["text"]
                    lines.append(f"     {label}{mark}")
                lines.append(f"     → {'已作答: ' + q['answer'][:80] if q['answer'] else '未作答'}")
        else:
            lines += ["", "  (no question blocks recognised — try --raw)", "", detail["text"][:max_chars]]
        human = "\n".join(lines)
    emit(app, data, human)


@work.command("export")
@click.option("--course", help="Limit to one course.")
@click.option("--all", "scan_all", is_flag=True, help="Scan every course with a cached enc (default when --course is omitted).")
@click.option("--out", type=click.Path(dir_okay=False), help="Output path (default: <store>/exports/).")
@click.pass_context
@handle_errors
def export_cmd(ctx, course, scan_all, out):
    """Write a markdown todo report and print its path.

    \b
    Example:
      cli-xuexitong work export --all
    """
    app = app_of(ctx)
    items, skipped = _collect(app, course, scan_all=scan_all or not course)
    stamp = time.strftime("%Y-%m-%d %H:%M")
    unsub = sort_by_due([i for i in items if STATUS_UNSUBMITTED in i["status"]])
    done = [
        i
        for i in items
        if STATUS_UNSUBMITTED not in i["status"]
        and (STATUS_SUBMITTED in i["status"] or "批阅" in i["status"] or "已完成" in i["status"])
    ]
    done_ids = {id(i) for i in unsub} | {id(i) for i in done}
    others = [i for i in items if id(i) not in done_ids]

    lines = [
        f"# 学习通作业待办 · {stamp}",
        "",
        f"> 由 `cli-xuexitong work export` 生成 · 共 {len(items)} 条 · 未交 {len(unsub)} 条",
        "",
        f"## 未交（{len(unsub)}）",
        "",
    ]
    if unsub:
        lines += ["| 课程 | 作业 | 截止 / 剩余 | workId |", "|---|---|---|---|"]
        for i in unsub:
            when = i["deadline"] or i["remaining"] or "-"
            lines.append(
                f"| {_md_cell(i['course'])} | {_md_cell(i['title'])} | {_md_cell(when)} | {_md_cell(i['workId'])} |"
            )
    else:
        lines.append("（无）")

    lines += ["", f"## 已交 / 已完成 / 待批阅（{len(done)}）", ""]
    if done:
        lines += ["| 课程 | 作业 | 状态 |", "|---|---|---|"]
        for i in done:
            lines.append(f"| {_md_cell(i['course'])} | {_md_cell(i['title'])} | {_md_cell(i['status'])} |")
    else:
        lines.append("（无）")

    if others:
        lines += ["", f"## 其他状态（{len(others)}）", ""]
        lines += ["| 课程 | 作业 | 状态 |", "|---|---|---|"]
        for i in others:
            lines.append(f"| {_md_cell(i['course'])} | {_md_cell(i['title'])} | {_md_cell(i['status'])} |")

    failed_scan = [s for s in skipped if s.get("error")]
    missing_enc = [s for s in skipped if not s.get("error")]
    if failed_scan:
        lines += ["", "## 扫描失败", ""]
        for s in failed_scan:
            lines.append(f"- {s['course']}（courseId={s['courseId']}）：{s['error']}")
    if missing_enc:
        lines += ["", "## 未扫描（缺 enc）", ""]
        for s in missing_enc:
            lines.append(f"- {s['course']}（courseId={s['courseId']}）")

    lines += ["", "---", "", "生成命令：`cli-xuexitong work export --all`", ""]

    if out:
        path = Path(out).expanduser()
    else:
        path = exports_dir(app.root, app.profile) / f"学习通作业-{time.strftime('%Y-%m-%d')}.md"
    atomic_write_text(path, "\n".join(lines))

    data = {
        "path": str(path),
        "total": len(items),
        "unsubmitted": len(unsub),
        "submitted": len(done),
        "other": len(others),
        "skipped": skipped,
    }
    emit(app, data, f"exported {len(items)} entries ({len(unsub)} unsubmitted)\n  → {path}")


@work.command("due")
@click.option("--days", type=int, default=None, help="Only show items due within N days (omit for all unsubmitted).")
@click.pass_context
@handle_errors
def due_cmd(ctx, days):
    """Unsubmitted homework, nearest deadline first."""
    app = app_of(ctx)
    if days is not None and days < 0:
        raise UsageError("--days must be >= 0")
    items, skipped = _collect(app, None, scan_all=True)
    pending = filter_items(items, status=STATUS_UNSUBMITTED, due_days=days)
    pending = sort_by_due(pending)
    urgent = sum(
        1
        for it in pending
        if (m := item_due_minutes(it)) is not None and 0 <= m <= 24 * 60
    )
    data = {
        "count": len(pending),
        "urgent": urgent,
        "days": days,
        "items": pending,
        "skipped": skipped,
    }
    failed_scan = [s for s in skipped if s.get("error")]
    missing_enc = [s for s in skipped if not s.get("error")]
    if pending:
        human = describe(pending)
    elif skipped:
        human = f"no unsubmitted items found in scanned courses ({len(skipped)} courses were not scanned)"
    else:
        human = "nothing unsubmitted — clean slate"
    if failed_scan:
        human += "\n\nscan errors:\n" + "\n".join(
            f"  - {s['course']} ({s['courseId']}): {s['error']}" for s in failed_scan
        )
    if missing_enc:
        human += "\n\nno enc cached (run `enc seed`):\n" + "\n".join(
            f"  - {s['course']} ({s['courseId']})" for s in missing_enc
        )
    emit(app, data, human)


__all__ = ["work"]
