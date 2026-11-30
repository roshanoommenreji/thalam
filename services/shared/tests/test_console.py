"""utf8_output: UTF-8 on both streams, and an error stream that never loses what it was told."""
# covers: SPEC-002-R6

from __future__ import annotations

import io
import sys

import pytest
from thalam_shared.console import utf8_output


def _stream() -> tuple[io.BytesIO, io.TextIOWrapper]:
    raw = io.BytesIO()
    return raw, io.TextIOWrapper(raw, encoding="ascii", newline="\n")


def test_both_streams_write_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    out_raw, out = _stream()
    err_raw, err = _stream()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    utf8_output()
    print("· ന", file=sys.stdout, flush=True)
    print("· ന", file=sys.stderr, flush=True)
    assert out_raw.getvalue() == "· ന\n".encode()
    assert err_raw.getvalue() == "· ന\n".encode()


def test_stderr_shows_what_it_cannot_encode_as_an_escape(monkeypatch: pytest.MonkeyPatch) -> None:
    """A lone surrogate cannot be UTF-8. 'replace' would print a bare question mark."""
    _, out = _stream()
    err_raw, err = _stream()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    utf8_output()
    print("bad \ud800 text", file=sys.stderr, flush=True)
    assert err_raw.getvalue() == b"bad \\ud800 text\n"
