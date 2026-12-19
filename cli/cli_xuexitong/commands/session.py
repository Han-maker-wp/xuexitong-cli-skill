"""``session`` — inspect and manage stored profiles."""

from __future__ import annotations

import json
import shutil

import click

from ..core import enc as enc_mod
from ..errors import NotFound, UsageError
from ..paths import list_profiles, meta_path, profile_dir, sanitize_profile
from ._common import app_of, emit, handle_errors


@click.group()
def session():
    """Stored profiles: cookies, enc cache, exports."""


@session.command("list")
@click.pass_context
@handle_errors
def list_cmd(ctx):
    """List profiles under this store."""
    app = app_of(ctx)
    names = list_profiles(app.root)
    rows = []
    for name in names:
        meta = {}
        try:
            mp = meta_path(app.root, name)
            if mp.is_file():
                meta = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            pass
        rows.append(
            {
                "profile": name,
                "active": name == app.profile,
                "phone": meta.get("phone", ""),
                "last_login": meta.get("last_login", ""),
                "enc_entries": len(enc_mod.load(app.root, name)),
            }
        )
    from ..output import table

    human = table(
        ["profile", "active", "phone", "last login", "enc"],
        [
            [r["profile"], "*" if r["active"] else "", r["phone"], r["last_login"], str(r["enc_entries"])]
            for r in rows
        ],
    )
    emit(app, {"store": str(app.root), "profiles": rows}, human)


@session.command("show")
@click.pass_context
@handle_errors
def show_cmd(ctx):
    """Show the active profile and where its data lives."""
    app = app_of(ctx)
    s = app.peek_session()
    data = {
        "profile": app.profile,
        "store": str(app.root),
        "dir": str(profile_dir(app.root, app.profile)),
        "cookies_file": str(s.cookies_file),
        "cookies_present": s.cookies_file.is_file(),
        "logged_in": s.is_logged_in(),
        "enc_entries": len(app.enc_map()),
    }
    human = "\n".join(f"  {k:16}{v}" for k, v in data.items())
    emit(app, data, human)


@session.command("rm")
@click.argument("name")
@click.option("--yes", is_flag=True, help="Skip the confirmation prompt.")
@click.pass_context
@handle_errors
def rm_cmd(ctx, name, yes):
    """Delete a profile directory (cookies + enc + exports)."""
    app = app_of(ctx)
    safe = sanitize_profile(name)
    if not safe or safe != name:
        raise UsageError(
            f"invalid profile name: {name!r}",
            hint="profile names may only contain letters, digits, '-' and '_'",
        )
    target = profile_dir(app.root, safe, create=False)
    if not target.is_dir():
        raise NotFound(f"profile '{name}' does not exist", hint="run `session list`")
    if not yes:
        click.confirm(f"delete profile '{name}' at {target}?", abort=True)
    shutil.rmtree(target)
    emit(app, {"removed": safe, "path": str(target)}, f"removed profile {safe}")


__all__ = ["session"]
