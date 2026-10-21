"""cli-xuexitong — an agent-native CLI for Chaoxing / Xuexitong (学习通).

Layering (deliberately mirrors the CLI-Anything harness layout):

  core/      pure protocol + parsing, no CLI concerns, fully unit-testable offline
  commands/  one Click group per domain (auth / course / work / enc / page / session)
  output.py  a single output contract: human text or ``{"ok": ...}`` JSON
  cli.py     root group, global options, REPL

The CLI never re-implements Chaoxing: every command drives the real HTTP endpoints
that the web app itself uses.
"""

__version__ = "1.0.0"
__all__ = ["__version__"]
