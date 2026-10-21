"""Output contract.

Machine mode (``--json``) is the primary interface: every command emits exactly one
JSON object on stdout::

    {"ok": true,  "data": {...}}
    {"ok": false, "error": {"code": "...", "message": "...", "hint": "..."}}

Human mode is a thin rendering of the same data — never a different code path, so
an agent that parses JSON and a human reading the terminal always see the same facts.
"""

from __future__ import annotations

import json
import sys
import unicodedata

from .errors import XtError


def _char_width(ch: str) -> int:
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    return sum(_char_width(c) for c in text)


def pad(text: str, width: int) -> str:
    return text + " " * max(0, width - display_width(text))


def table(headers: list[str], rows: list[list[str]], indent: int = 2) -> str:
    """Plain-text table with CJK-aware alignment."""
    if not rows:
        return " " * indent + "(empty)"
    cols = len(headers)
    widths = [display_width(h) for h in headers]
    for row in rows:
        for i in range(cols):
            widths[i] = max(widths[i], display_width(str(row[i]) if i < len(row) else ""))
    pre = " " * indent
    lines = [pre + "  ".join(pad(h, widths[i]) for i, h in enumerate(headers)).rstrip()]
    lines.append(pre + "  ".join("-" * widths[i] for i in range(cols)))
    for row in rows:
        cells = [str(row[i]) if i < len(row) else "" for i in range(cols)]
        lines.append(pre + "  ".join(pad(c, widths[i]) for i, c in enumerate(cells)).rstrip())
    return "\n".join(lines)


def ensure_utf8_streams() -> None:
    """Windows consoles default to GBK and explode on 学习通 titles."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


class Renderer:
    def __init__(self, json_mode: bool = False):
        self.json_mode = json_mode

    # -- success ---------------------------------------------------------
    def ok(self, data, human: str | None = None) -> None:
        if self.json_mode:
            sys.stdout.write(json.dumps({"ok": True, "data": data}, ensure_ascii=False) + "\n")
        else:
            if human is not None:
                sys.stdout.write(human.rstrip() + "\n")
            else:
                sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        sys.stdout.flush()

    def note(self, text: str) -> None:
        """Progress chatter — stderr in JSON mode so stdout stays parseable."""
        stream = sys.stderr if self.json_mode else sys.stdout
        stream.write(text.rstrip() + "\n")
        stream.flush()

    # -- failure ---------------------------------------------------------
    def fail(self, err: XtError) -> int:
        if self.json_mode:
            payload = {"ok": False, "error": err.to_dict()}
            sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(f"error: {err.message}\n")
            if err.hint:
                sys.stderr.write(f"  → {err.hint}\n")
        sys.stdout.flush()
        sys.stderr.flush()
        return err.exit_code
