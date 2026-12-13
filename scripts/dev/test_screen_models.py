# covers: SPEC-005-R9
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PINS = json.loads((ROOT / "services/agent/thalam_agent/screen/models.json").read_text("utf-8"))


def test_every_model_is_pinned_to_a_full_commit_and_an_open_licence() -> None:
    assert set(PINS) == {"injection", "embedding"}
    for name, pin in PINS.items():
        assert re.fullmatch(r"[0-9a-f]{40}", pin["revision"]), name
        assert pin["licence"] == "Apache-2.0", name  # ungated: CI needs no token


def test_make_has_a_target_that_fetches_them() -> None:
    assert "screen-models:" in (ROOT / "Makefile").read_text("utf-8")
