"""Terminal output for Thalam's commands."""

from __future__ import annotations

import io
import sys


def utf8_output() -> None:
    """Write UTF-8 whatever the terminal. Git Bash's terminal is not a Windows console, so Python
    would write cp1252 and every · would print as a replacement character (found by the plan's
    dry run; scripts/dev/spec_coverage.py does the same)."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
