"""``enc`` — manage the per-course stuenc/enc cache."""

from __future__ import annotations

import click

from ..core import enc as enc_mod
from ..errors import ConfigError, NotFound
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
    if app.peek_session().is_logged_in():
        try:
            courses = app.courses(auto_login=False)
        except Exception:
            pass
    emit(app, {"count": len(data), "entries": data}, enc_mod.describe(data, courses))


@enc.command("seed")
@click.option("--url", "work_url", default=None, help="Full mooc2/work/list URL (auto-extracts courseId, stuenc, enc).")
@click.option("--course", default=None, help="Course name substring or courseId.")
@click.option("--stuenc", default=None, help="stuenc value from the work/list URL.")
@click.option("--enc", "work_enc", default=None, help="enc value from the work/list URL.")
@click.pass_context
@handle_errors
def seed_cmd(ctx, work_url, course, stuenc, work_enc):
    """Cache one course's enc pair (one-time, stable afterwards).

    \b
    Examples:
      cli-xuexitong enc seed --url "https://mooc1.chaoxing.com/mooc2/work/list?courseId=...&stuenc=...&enc=..."
      cli-xuexitong enc seed --course 高等数学 --stuenc XXX --enc YYY
    """
    app = app_of(ctx)
    course = (course or "").strip()
    stuenc = (stuenc or "").strip()
    work_enc = (work_enc or "").strip()
    if work_url:
        u_cid, u_stuenc, u_enc = enc_mod.parse_enc_url(work_url)
        course = course or u_cid
        stuenc = stuenc or u_stuenc
        work_enc = work_enc or u_enc
    if not course or not stuenc or not work_enc:
        raise ConfigError(
            "seed needs course_id, stuenc and enc",
            hint=(
                "pass --url '<work/list URL>', or pass --course <name|id> --stuenc <v> --enc <v>"
            ),
        )
    course_id, name = course, ""
    if course_id.isdigit():
        # Numeric courseId works fully offline without prompting for login;
        # only enrich course_name if an authenticated session is already active.
        if app.peek_session().is_logged_in():
            try:
                hit = app.resolve_course(course_id)
                course_id, name = hit["courseId"], hit["name"]
            except Exception:
                pass
    else:
        # Non-numeric course query MUST resolve to a real numeric courseId.
        hit = app.resolve_course(course_id)
        course_id, name = hit["courseId"], hit["name"]
    entry = enc_mod.seed(app.root, app.profile, course_id, stuenc, work_enc, name)
    emit(
        app,
        {"courseId": course_id, "course": name, **entry},
        f"enc cached for {name or course_id} (courseId={course_id})",
    )


@enc.command("import")
@click.argument("src", type=click.Path(dir_okay=False))
@click.pass_context
@handle_errors
def import_cmd(ctx, src):
    """Import/merge an existing enc_map.json (e.g. from chaoxing-mcp).

    \b
    Example:
      cli-xuexitong enc import ~/chaoxing-mcp/enc_map.json
    """
    app = app_of(ctx)
    res = enc_mod.import_file(app.root, app.profile, src)
    emit(
        app,
        res,
        f"imported {res['imported']} enc entries (skipped {res['skipped']}, total {res['total']})",
    )


@enc.command("rm")
@click.argument("course")
@click.pass_context
@handle_errors
def rm_cmd(ctx, course):
    """Drop a cached enc pair."""
    app = app_of(ctx)
    course_id = course.strip()
    if course_id not in app.enc_map():
        try:
            if app.peek_session().is_logged_in():
                course_id = app.resolve_course(course)["courseId"]
        except Exception:
            pass
    if not enc_mod.remove(app.root, app.profile, course_id):
        raise NotFound(f"no cached enc for '{course}'", hint="run `enc list`")
    emit(app, {"removed": course_id}, f"enc removed for {course_id}")


__all__ = ["enc"]
