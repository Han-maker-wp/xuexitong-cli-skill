"""``auth`` — login, status, logout."""

from __future__ import annotations

import click

from ..core.session import mask_phone, resolve_credentials
from ..paths import meta_path
from ._common import app_of, emit, handle_errors


@click.group()
def auth():
    """Authenticate against passport2.chaoxing.com (AES login, cookie persisted)."""


@auth.command("login")
@click.option("-u", "--user", "phone", help="Phone number. Falls back to XT_PHONE.")
@click.option("-p", "--password", help="Password. Falls back to XT_PASSWORD.")
@click.option("--account-file", type=click.Path(dir_okay=False), help="Markdown file holding phone/password rows.")
@click.option("--force", is_flag=True, help="Log in again even if the saved cookie still works.")
@click.pass_context
@handle_errors
def login(ctx, phone, password, account_file, force):
    """Log in and persist cookies for this profile.

    \b
    Examples:
      cli-xuexitong auth login -u 13800000000 -p secret
      XT_PHONE=138... XT_PASSWORD=... cli-xuexitong auth login
      cli-xuexitong auth login --account-file ./账号信息.md
    """
    app = app_of(ctx)
    session = app.peek_session()

    if not force and session.is_logged_in():
        data = {"logged_in": True, "reused": True, "profile": app.profile}
        emit(app, data, f"already logged in (profile: {app.profile}) — use --force to re-authenticate")
        return

    p, w = resolve_credentials(phone, password, account_file)
    result = session.login(p, w, force=True)
    data = {"logged_in": True, "profile": app.profile, **result}
    emit(
        app,
        data,
        f"login ok — {result['phone']}, {result['cookies']} cookies saved (profile: {app.profile})",
    )


@auth.command("status")
@click.pass_context
@handle_errors
def status(ctx):
    """Check whether the saved cookie is still valid."""
    app = app_of(ctx)
    session = app.peek_session()
    logged_in = session.is_logged_in()
    meta = {}
    try:
        import json

        mp = meta_path(app.root, app.profile)
        if mp.is_file():
            meta = json.loads(mp.read_text(encoding="utf-8"))
    except Exception:
        meta = {}

    data = {
        "logged_in": logged_in,
        "profile": app.profile,
        "phone": meta.get("phone", ""),
        "last_login": meta.get("last_login", ""),
        "store": str(app.root),
    }
    if logged_in:
        who = f" ({meta['phone']})" if meta.get("phone") else ""
        emit(app, data, f"logged in{who} — profile: {app.profile}")
    else:
        emit(app, data, f"not logged in — profile: {app.profile}\n  → run: cli-xuexitong auth login")


@auth.command("logout")
@click.pass_context
@handle_errors
def logout(ctx):
    """Delete the stored cookies for this profile."""
    app = app_of(ctx)
    session = app.peek_session()
    session.clear_cookies()
    emit(app, {"logged_in": False, "profile": app.profile}, f"cookies cleared (profile: {app.profile})")


__all__ = ["auth"]
