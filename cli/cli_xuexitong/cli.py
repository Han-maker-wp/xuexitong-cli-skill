"""Root command, global options, and the interactive REPL.

Design rules borrowed from CLI-Anything's HARNESS.md:

1. ``--help`` is the agent-facing documentation — every command carries examples.
2. ``--json`` is a first-class output mode, not an afterthought.
3. State lives on disk (profile dir), so one command per process still works.
4. A bare invocation drops into a REPL; the same command tree serves both modes.
"""

from __future__ import annotations

import math
import shlex
import sys

import click

from . import __version__
from .app import App
from .commands.auth import auth
from .commands.course import course
from .commands.enc import enc
from .commands.page import page_cmd
from .commands.session import session as session_group
from .commands.work import work
from .errors import UsageError
from .output import Renderer, ensure_utf8_streams
from .paths import resolve_root, sanitize_profile

CONTEXT_SETTINGS = dict(help_option_names=["-h", "--help"], max_content_width=100)


@click.group(invoke_without_command=True, context_settings=CONTEXT_SETTINGS)
@click.option("--json", "json_mode", is_flag=True, help="Emit a single JSON object: {ok, data} / {ok, error}.")
@click.option("-P", "--profile", default="default", show_default=True, help="Account profile name.")
@click.option(
    "--project",
    type=click.Path(file_okay=False),
    default=None,
    help="Use <path>/.xuexitong as the store instead of ~/.xuexitong-cli.",
)
@click.option("-v", "--verbose", is_flag=True, help="Log every HTTP request to stderr.")
@click.option("--timeout", default=30.0, show_default=True, help="Per-request timeout in seconds.")
@click.version_option(__version__, "-V", "--version", prog_name="cli-xuexitong")
@click.pass_context
def cli(ctx, json_mode, profile, project, verbose, timeout):
    """Agent-native CLI for Chaoxing / Xuexitong (学习通).

    \b
    Quick start:
      cli-xuexitong auth login                 # AES login, cookie saved to disk
      cli-xuexitong course list                # courseId / clazzId, enc state
      cli-xuexitong enc seed --course 数学 --stuenc X --enc Y
      cli-xuexitong work list --all --status 未交
      cli-xuexitong work export --all          # markdown todo report

    \b
    Machine mode (what agents should use):
      cli-xuexitong --json work list --all

    Run with no subcommand to enter the interactive REPL.
    """
    ensure_utf8_streams()
    safe_profile = sanitize_profile(profile)
    if not safe_profile or safe_profile != profile:
        err = UsageError(
            f"invalid profile name: {profile!r}",
            hint="profile names may only contain letters, digits, '-' and '_'",
        )
        ctx.exit(Renderer(json_mode).fail(err))
    if not math.isfinite(timeout) or timeout <= 0:
        err = UsageError(
            f"invalid --timeout: {timeout}",
            hint="pass a positive number of seconds (e.g. --timeout 30)",
        )
        ctx.exit(Renderer(json_mode).fail(err))
    root = resolve_root(project)
    ctx.obj = {
        "app": App(
            root=root,
            profile=safe_profile,
            json_mode=json_mode,
            verbose=verbose,
            timeout=timeout,
        )
    }
    if ctx.invoked_subcommand is None:
        ctx.exit(_repl(ctx.obj["app"]))


cli.add_command(auth)
cli.add_command(course)
cli.add_command(work)
cli.add_command(enc)
cli.add_command(page_cmd)
cli.add_command(session_group)


# --------------------------------------------------------------------------- REPL
def _repl(app: App) -> int:
    from .utils import repl_skin

    try:
        session = app.peek_session()
        logged_in = session.is_logged_in()
    except Exception:
        logged_in = False

    click.echo(
        repl_skin.banner(__version__, app.profile, str(app.root), logged_in),
        err=app.json_mode,
    )

    history = app.root / "repl_history"
    prompt_session = None
    # prompt_toolkit needs a real terminal; piped stdin (tests, agents) reads lines cleanly.
    if sys.stdin.isatty():
        try:
            prompt_session = repl_skin.make_session(history)
        except Exception:
            prompt_session = None

    while True:
        try:
            if prompt_session is not None:
                line = prompt_session.prompt(repl_skin.prompt_text(app.profile, logged_in))
            elif sys.stdin.isatty():
                line = input("xt> ")
            else:
                raw = sys.stdin.readline()
                if raw == "":
                    return 0
                line = raw
        except (EOFError, KeyboardInterrupt):
            click.echo("")
            return 0

        line = (line or "").strip()
        if not line:
            continue
        if line in ("exit", "quit", ":q"):
            return 0
        if line in ("help", "?", "h"):
            click.echo(cli.get_help(click.Context(cli)))
            continue

        try:
            argv = shlex.split(line)
        except ValueError as exc:
            click.echo(f"parse error: {exc}", err=True)
            continue

        # Global flags must precede the subcommand in Click; preserve session flags
        # and hoist --json / -v / --verbose if typed after the subcommand.
        global_flags = [
            "--profile",
            app.profile,
            "--project",
            str(app.root),
            "--timeout",
            str(app.timeout),
        ]
        if app.json_mode or "--json" in argv:
            argv = [a for a in argv if a != "--json"]
            global_flags.append("--json")
        if app.verbose or "-v" in argv or "--verbose" in argv:
            argv = [a for a in argv if a not in ("-v", "--verbose")]
            global_flags.append("--verbose")
        if not argv:
            click.echo("type a command (or `help` / `exit`)", err=True)
            continue

        try:
            cli.main(args=global_flags + argv, standalone_mode=False, prog_name="xt")
        except SystemExit:
            pass
        except Exception as exc:  # never let one bad command kill the REPL
            click.echo(f"error: {exc}", err=True)

        # Reload session state after auth/session mutations (avoids extra HTTP probes).
        if any(tok in ("auth", "session") for tok in argv):
            app._session = None
            try:
                logged_in = app.peek_session().is_logged_in()
            except Exception:
                logged_in = False


def main() -> None:
    try:
        cli.main(standalone_mode=True)
    except SystemExit:
        raise
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
