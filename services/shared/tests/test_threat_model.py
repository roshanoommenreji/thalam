# covers: SPEC-021-R1, SPEC-021-R2
"""The threat model cannot say "covered" without something behind it (SPEC-021-R1, R2)."""

from __future__ import annotations

import json
import re

import access_review as ar

ROOT = ar.REVIEW.parents[2]
SECURITY = ROOT / "docs" / "security"
MODEL = (SECURITY / "threat-model.md").read_text("utf-8")
LISTS = json.loads((SECURITY / "owasp-lists.json").read_text("utf-8"))["lists"]
FINDINGS = (SECURITY / "findings.md").read_text("utf-8")
ITEMS = {item["id"] for lst in LISTS.values() for item in lst["items"]}


def table(heading_cell: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in MODEL.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells and cells[0] == heading_cell:
            rows = []  # a header row starts a new table
        elif line.startswith("|") and not set(line) <= set("|- ") and rows is not None:
            rows.append(cells)
    return rows


def threats() -> list[list[str]]:
    return [r for r in table("ID") if re.fullmatch(r"T\d+", r[0])]


def test_every_threat_names_a_control_and_a_proof_that_exists() -> None:
    rows = threats()
    assert len(rows) >= 10
    for threat, _entry, _what, owasp, control, proof in (r[:6] for r in rows):
        assert control, threat
        assert {x.strip() for x in owasp.split(",")} <= ITEMS, f"{threat}: unknown OWASP item"
        for one in re.findall(r"`([^`]+)`|(gap F-\d+)", proof):
            ref = one[0] or one[1]
            if ref.startswith("gap "):
                assert re.search(rf"\|\s*{ref[4:]}\s*\|", FINDINGS), f"{threat}: {ref} not listed"
                continue
            path, _, name = ref.partition("::")
            file = ROOT / path
            assert file.is_file(), f"{threat}: {path} does not exist"
            assert not name or name in file.read_text("utf-8"), f"{threat}: {name} not in {path}"
        assert re.search(r"`[^`]+`|gap F-\d+", proof), f"{threat} names no proof"


def test_every_owasp_item_is_covered() -> None:
    for name, lst in LISTS.items():
        assert lst["edition"] and lst["source"].startswith("https://genai.owasp.org/"), name
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", lst["read"]), name
        assert len(lst["items"]) == 10, name
    cited: dict[str, set[str]] = {}
    for r in threats():
        for item in (x.strip() for x in r[3].split(",")):
            cited.setdefault(item, set()).add(r[0])
    rows = {r[0]: r for r in table("Item")}
    assert set(rows) == ITEMS, "the coverage table and the lists differ"
    for item, (_i, _title, by, why) in ((k, v[:4]) for k, v in rows.items()):
        listed = {x.strip() for x in by.split(",") if x.strip()}
        if listed:
            assert listed == cited.get(item, set()), f"{item}: threat rows disagree"
        else:
            assert why.startswith("not applicable, because ") and len(why) > 30, item
