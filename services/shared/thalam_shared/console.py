"""Terminal output for Thalam's commands."""

from __future__ import annotations

import io
import sys


def utf8_output() -> None:
    """Write UTF-8 whatever the terminal. Git Bash's terminal is not a Windows console, so Python
    would write cp1252 and every · would print as a replacement character (found by the plan's
    dry run; scripts/dev/spec_coverage.py does the same)."""
    # stderr keeps what it cannot encode as a visible escape: a bare "?" would hide the problem.
    for stream, errors in ((sys.stdout, "replace"), (sys.stderr, "backslashreplace")):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors=errors)
