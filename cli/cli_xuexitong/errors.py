"""Typed errors with actionable hints.

Every failure carries a stable ``code`` (for agents parsing ``--json``) and a
``hint`` that tells the caller exactly which command to run next.
"""

from __future__ import annotations


class XtError(Exception):
    """Base error. ``code`` is stable API, ``hint`` is the fix."""

    code = "xt_error"
    exit_code = 1

    def __init__(self, message: str, hint: str = "", **ctx):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.context = ctx

    def to_dict(self) -> dict:
        d = {"code": self.code, "message": self.message}
        if self.hint:
            d["hint"] = self.hint
        if self.context:
            d["context"] = self.context
        return d

    def __str__(self) -> str:
        return self.message + (f"\n  → {self.hint}" if self.hint else "")


class AuthError(XtError):
    code = "auth_failed"


class NotLoggedIn(AuthError):
    code = "not_logged_in"


class NetworkError(XtError):
    code = "network_error"


class NotFound(XtError):
    code = "not_found"


class ConfigError(XtError):
    code = "config_error"


class ParseError(XtError):
    code = "parse_error"
    exit_code = 3


class UsageError(XtError):
    code = "usage_error"
    exit_code = 2
