"""Errors shared by modules that must not import each other."""

from __future__ import annotations


class AuditFailed(Exception):
    """A step could not be recorded, so it is not shown."""
