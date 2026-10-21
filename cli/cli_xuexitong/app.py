"""Application context shared by every command.

Commands never build a session themselves — they ask :class:`App`, which owns the
profile directory, the renderer and the lazily-created HTTP session.  That keeps
``--json``, ``--profile`` and ``--project`` behaviour identical across the tree.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .core import courses as courses_mod
from .core import enc as enc_mod
from .core.session import ChaoxingSession
from .output import Renderer
from .paths import profile_dir


@dataclass
class App:
    root: Path
    profile: str = "default"
    json_mode: bool = False
    verbose: bool = False
    timeout: float = 30.0
    retries: int = 4
    renderer: Renderer = field(init=False)
    _session: ChaoxingSession | None = field(default=None, init=False)
    _courses: list[dict] | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.renderer = Renderer(self.json_mode)
        # materialise the profile directory so `session list` shows the active one
        profile_dir(self.root, self.profile)

    # -- session ---------------------------------------------------------
    def session(self, *, auto_login: bool = True) -> ChaoxingSession:
        if self._session is None:
            self._session = ChaoxingSession(
                self.root,
                self.profile,
                timeout=self.timeout,
                retries=self.retries,
                verbose=self.verbose,
            )
        if auto_login:
            self._session.ensure()
        return self._session

    def peek_session(self) -> ChaoxingSession:
        """Session without triggering a login — used by ``auth status``."""
        return self.session(auto_login=False)

    # -- cached lookups --------------------------------------------------
    def courses(self, *, refresh: bool = False, auto_login: bool = True) -> list[dict]:
        if self._courses is None or refresh:
            self._courses = courses_mod.fetch_courses(self.session(auto_login=auto_login))
        return self._courses

    def resolve_course(self, query: str) -> dict:
        from .core.works import require_course

        return require_course(self.courses(), query)

    def enc_map(self) -> dict:
        return enc_mod.load(self.root, self.profile)
