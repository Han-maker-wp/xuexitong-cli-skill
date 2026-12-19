"""REPL cosmetics: banner, prompt, completion, history.

Kept separate from ``cli.py`` so the interactive skin can be swapped without touching
command wiring (the same split CLI-Anything uses in ``repl_skin.py``).
"""

from __future__ import annotations

from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import FileHistory
from prompt_toolkit.styles import Style

COMMANDS = [
    "auth", "course", "work", "enc", "page", "session",
    "login", "status", "logout",
    "list", "find", "info", "show", "export", "due", "seed", "import", "rm",
    "help", "exit", "quit",
]

STYLE = Style.from_dict(
    {
        "prompt": "ansicyan bold",
        "state": "ansigreen",
        "state.off": "ansibrightblack",
    }
)


def banner(version: str, profile: str, store: str, logged_in: bool) -> str:
    state = "logged in" if logged_in else "not logged in"
    return (
        f"\n  cli-xuexitong {version} — agent-native CLI for 学习通\n"
        f"  profile {profile}   state {state}   store {store}\n"
        f"  type `help` for commands, `exit` to leave\n"
    )


def make_session(history_file: Path) -> PromptSession:
    history_file.parent.mkdir(parents=True, exist_ok=True)
    return PromptSession(
        history=FileHistory(str(history_file)),
        completer=WordCompleter(COMMANDS, ignore_case=True),
        style=STYLE,
        complete_while_typing=True,
    )


def prompt_text(profile: str, logged_in: bool) -> HTML:
    state = '<state>●</state>' if logged_in else '<state.off>○</state.off>'
    return HTML(f"{state} <prompt>xt[{profile}]</prompt> › ")
