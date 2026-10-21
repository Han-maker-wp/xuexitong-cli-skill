"""``enc`` — manage the per-course stuenc/enc cache."""

from __future__ import annotations

import click

from ..core import enc as enc_mod
from ..errors import NotFound
from ._common import app_of, emit, handle_errors


@click.group()
def enc():
    """Per-course stuenc/enc pairs required by the homework list endpoint."""


@enc.command("list")
@click.pass_context
@handle_errors
def list_cmd(ctx):
    """Show every cached enc pair."""
    app = app_of(ctx)
    data = app.enc_map()
    if not data:
        emit(
            app,
            {"count": 0, "entries": {}},
            "no cached enc yet\n"
            "  → open a course's 作业 tab in a browser, copy stuenc= and enc= from the work/list URL,\n"
            "    then: cli-xuexitong enc seed --course <name|id> --stuenc <v> --enc <v>",
        )
        return
    courses = []
    try:
        courses = app.courses()
    except Exception:
        pass
    emit(app, {"count": len(data), "entries": data}, enc_mod.describe(data, courses))


@enc.command("seed")
@click.option("--course", required=True, help="Course name substring or courseId.")
@click.option("--stuenc", required=True, help="stuenc value from the work/list URL.")
@click.option("--enc", "work_enc", required=True, help="enc value from the work/list URL.")
@click.pass_context
@handle_errors
def seed_cmd(ctx, course, stuenc, work_enc):
    """Cache one course's enc pair (one-time, stable afterwards).

    \b
    Where to get the values:
      1. Open the course's 作业 tab in a logged-in browser
      2. Look at the address bar: .../mooc2/work/list?courseId=..&stuenc=XXX&enc=YYY
      3. Copy stuenc and enc
    """
    app = app_of(ctx)
    course_id, name = course, ""
    try:
        hit = app.resolve_course(course)
        course_id, name = hit["courseId"], hit["name"]
    except Exception:
        pass  # allow seeding by raw id while offline
    entry = enc_mod.seed(app.root, app.profile, course_id, stuenc, work_enc, name)
    emit(
        app,
        {"courseId": course_id, "course": name, **entry},
        f"enc cached for {name or course_id} (courseId={course_id})",
    )


@enc.command("rm")
@click.argument("course")
@click.pass_context
@handle_errors
def rm_cmd(ctx, course):
    """Drop a cached enc pair."""
    app = app_of(ctx)
    course_id = course
    try:
        course_id = app.resolve_course(course)["courseId"]
    except Exception:
        pass
    if not enc_mod.remove(app.root, app.profile, course_id):
        raise NotFound(f"no cached enc for '{course}'", hint="run `enc list`")
    emit(app, {"removed": course_id}, f"enc removed for {course_id}")


__all__ = ["enc"]
