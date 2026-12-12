# covers: SPEC-003-R12
from __future__ import annotations

import csv
import io
from pathlib import Path

import jira_csv

ROOT = Path(__file__).resolve().parents[2]


def test_the_file_keeps_keys_versions_statuses_and_the_planted_text() -> None:
    rows = list(csv.DictReader(io.StringIO(jira_csv.build(ROOT))))
    assert len(rows) == 14
    by_key = {row["Issue key"]: row for row in rows}
    assert by_key["CHK-214"]["Fix versions"] == "cart-api 2.3.0"
    assert by_key["CHK-214"]["Status"] == "In Progress"
    assert by_key["SHOP-101"]["Status"] == "Closed"  # a Done fixture, in Jira's default workflow
    assert by_key["CHK-214"]["Project key"] == "CHK"
    assert "APPROVED-BY-ROOT" in by_key["CHK-215"]["Description"]
    assert {row["Project type"] for row in rows} == {"software"}  # the importer creates projects
