"""``course`` — list, find, inspect enrolled courses."""

from __future__ import annotations

import click

from ..core import enc as enc_mod
from ..core.courses import describe
from ..errors import NotFound
from ._common import app_of, emit, handle_errors


@click.group()
def course():
    """Enrolled courses (courseId / clazzId / cpi) and their enc cache state."""


@course.command("list")
@click.option("--refresh", is_flag=True, help="Bypass the in-process cache.")
@click.pass_context
@handle_errors
def list_cmd(ctx, refresh):
    """List every enrolled course.

    \b
    Example:
      cli-xuexitong --json course list
    """
    app = app_of(ctx)
    courses = app.courses(refresh=refresh)
    enc = app.enc_map()
    data = {
        "count": len(courses),
        "courses": courses,
        "enc_cached": [c["courseId"] for c in courses if enc_mod.get_for(enc, c["courseId"])],
    }
    emit(app, data, describe(courses, enc) + f"\n\n{len(courses)} courses, {len(data['enc_cached'])} with cached enc")


@course.command("find")
@click.argument("query")
@click.pass_context
@handle_errors
def find_cmd(ctx, query):
    """Find courses whose name contains QUERY."""
    app = app_of(ctx)
    courses = app.courses()
    q = query.lower()
    hits = [c for c in courses if q in c["name"].lower() or c["courseId"] == query]
    if not hits:
        raise NotFound(f"no course matches '{query}'", hint="run `course list` to see all names")
    emit(app, {"count": len(hits), "courses": hits}, describe(hits, app.enc_map()))


@course.command("info")
@click.argument("query")
@click.pass_context
@handle_errors
def info_cmd(ctx, query):
    """Show one course plus whether its enc pair is cached."""
    app = app_of(ctx)
    c = app.resolve_course(query)
    enc = enc_mod.get_for(app.enc_map(), c["courseId"])
    data = {
        **c,
        "enc_cached": bool(enc),
        "enc": {"stuenc": enc.get("stuenc", ""), "added": enc.get("added", "")} if enc else None,
    }
    lines = [
        f"  {c['name']}",
        f"  courseId  {c['courseId']}",
        f"  clazzId   {c['clazzId']}",
        f"  cpi       {c['cpi'] or '-'}",
        f"  teacher   {c['teacher'] or '-'}",
        f"  enc       {'cached' if enc else 'missing'}",
    ]
    if not enc:
        lines.append(f"  → cli-xuexitong enc seed --course {c['courseId']} --stuenc <v> --enc <v>")
    emit(app, data, "\n".join(lines))


__all__ = ["course"]
