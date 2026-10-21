"""Shared plumbing for command modules."""

from __future__ import annotations

import functools
import sys

import click

from ..app import App
from ..errors import XtError


def app_of(ctx: click.Context) -> App:
    return ctx.obj["app"]


def handle_errors(fn):
    """Turn every XtError into the documented JSON/text failure + exit code."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except XtError as err:
            app = None
            try:
                ctx = click.get_current_context(silent=True)
                if ctx is not None and isinstance(ctx.obj, dict):
                    app = ctx.obj.get("app")
            except Exception:
                app = None
            if app is not None:
                code = app.renderer.fail(err)
            else:
                click.echo(f"error: {err}", err=True)
                code = err.exit_code
            sys.exit(code)
        except KeyboardInterrupt:
            sys.exit(130)

    return wrapper


def emit(app: App, data, human: str | None = None) -> None:
    app.renderer.ok(data, human)
