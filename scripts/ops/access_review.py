"""The final access review, kept honest by the code (SPEC-020).

`docs/security/access-review.md` lists every database role, secret and Azure role assignment, with
what it can do, who holds it and when it ends. This module reads the three places the truth lives
(`scripts/ops/db-roles.sql`, `infra/**/*.tf`, `infra/modules/staging-vm/secrets.json` plus
`.env.example`) and the review's tables, so a test can fail the day they disagree (R1 to R4, R6).

`make access-review` prints what ends soon and what has no end date (R5). It reads files only, never
changes access, and always exits 0: a token near its end is reported, not a reason to stop a build
(SPEC-020 question 3).

The review holds names, never values: `refuses_a_value` is the test's guard for that (CLAUDE.md 6).
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / "docs" / "security" / "access-review.md"
SQL = ROOT / "scripts" / "ops" / "db-roles.sql"
SECRETS = ROOT / "infra" / "modules" / "staging-vm" / "secrets.json"
ENV_EXAMPLE = ROOT / ".env.example"
WINDOW_DAYS = 14  # SPEC-020 question 2
SECRET_NAME = re.compile(r"PASSWORD|TOKEN|SECRET|_KEY")
BROAD_ROLES = {"Owner", "Contributor", "User Access Administrator"}
WRITE = {"INSERT": "I", "UPDATE": "U", "DELETE": "D"}
END = re.compile(r"^(\d{4}-\d{2}-\d{2}|unknown|none, because .+)$")


def sections(text: str) -> dict[str, list[list[str]]]:
    """Each `## heading` of the review, with the rows of its table as lists of cells."""
    found: dict[str, list[list[str]]] = {}
    heading = ""
    for line in text.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            found[heading] = []
        elif heading and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not set("".join(cells)) <= set("-: "):  # skip the |---|---| rule
                found[heading].append(cells)
    return {h: rows[1:] for h, rows in found.items() if rows}  # drop each header row


def ids(rows: Iterable[list[str]]) -> set[str]:
    """The first cell of every row, without its backticks."""
    return {r[0].strip("`") for r in rows}


def _split(text: str) -> list[str]:
    """Split on commas that are not inside parentheses: `SELECT (id, at), DELETE`."""
    parts, depth, current = [], 0, ""
    for char in text:
        depth += char == "("
        depth -= char == ")"
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    return [p for p in [*parts, current.strip()] if p]


def _statements(sql: str) -> list[str]:
    bare = re.sub(r"--[^\n]*", "", sql)
    return [" ".join(s.split()) for s in bare.split(";") if s.strip()]


def writes_by_role(sql: str | None = None) -> dict[str, set[str]]:
    """What each role may INSERT, UPDATE or DELETE, in order, as `table:IUD` (a column-level UPDATE
    counts). A REVOKE ALL on a schema's tables clears what was granted before it."""
    state: dict[str, dict[str, set[str]]] = {}
    grant = re.compile(r"^GRANT (.+?) ON (?!ALL |SCHEMA |SEQUENCE |DATABASE )(.+?) TO (.+)$", re.I)
    revoke = re.compile(r"^REVOKE ALL ON ALL TABLES IN SCHEMA (\w+) FROM (.+)$", re.I)
    for statement in _statements(SQL.read_text(encoding="utf-8") if sql is None else sql):
        if m := revoke.match(statement):
            for role in _split(m.group(2)):
                prefix = "" if m.group(1) == "public" else m.group(1) + "."
                held = state.get(role, {})
                for table in list(held):
                    if table.startswith(prefix) if prefix else "." not in table:
                        del held[table]
        elif m := grant.match(statement):
            letters = {WRITE[p.split()[0].upper()] for p in _split(m.group(1))
                       if p.split()[0].upper() in WRITE}
            if not letters:
                continue
            for role in _split(m.group(3)):
                for table in _split(m.group(2)):
                    state.setdefault(role, {}).setdefault(table, set()).update(letters)
    return {role: {f"{t}:{''.join(sorted(v, key='IUD'.index))}" for t, v in tables.items()}
            for role, tables in state.items() if tables}


def roles_in_sql(sql: str | None = None) -> set[str]:
    text = SQL.read_text(encoding="utf-8") if sql is None else sql
    block = re.search(r"ARRAY\[(.*?)\]", text, re.S)
    assert block, "the role list is gone from db-roles.sql"
    return {"thalam_" + n for n in re.findall(r"'(\w+)'", block.group(1))}


def secret_names() -> set[str]:
    held = {n for names in json.loads(SECRETS.read_text(encoding="utf-8")).values() for n in names}
    declared = {m.group(1) for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
                if (m := re.match(r"^([A-Z][A-Z0-9_]*)=", line))}
    return held | {n for n in declared if SECRET_NAME.search(n)}


def azure_assignments() -> dict[str, str]:
    """Every azurerm_role_assignment in infra/: its name, and the built-in role it names ('' for a
    custom role defined here)."""
    found: dict[str, str] = {}
    for path in (ROOT / "infra").rglob("*.tf"):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r'resource "azurerm_role_assignment" "(\w+)" \{(.*?)\n\}', text, re.S):
            role = re.search(r'role_definition_name\s*=\s*"([^"]+)"', m.group(2))
            found[m.group(1)] = role.group(1) if role else ""
    return found


def refuses_a_value(text: str) -> list[str]:
    """Lines that look like a value, not a name: a key, an identifier or an address."""
    patterns = {
        "a token prefix": r"\b(xox[abp]-|xapp-|sk-[A-Za-z0-9]{8}|ghp_|AKIA)",
        "a UUID": r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        "an IPv4 address": r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
        "a long random string": r"\b[A-Za-z0-9+/]{32,}={0,2}",
    }
    return [f"{why}: {line.strip()[:60]}" for line in text.splitlines()
            for why, rx in patterns.items() if re.search(rx, line)]


@dataclass(frozen=True)
class Report:
    soon: list[tuple[str, str]]
    unknown: list[str]
    bad: list[str]


def report(text: str, today: date, window: int = WINDOW_DAYS) -> Report:
    """From the secrets table: what ends within `window` days (or has ended), what has no end date,
    and rows whose last cell is not a date, `unknown` or `none, because ...`."""
    rows = sections(text).get("Secrets and tokens", [])
    soon: list[tuple[str, str]] = []
    unknown: list[str] = []
    bad: list[str] = []
    for row in rows:
        name, end = row[0].strip("`"), row[-1]
        if not END.match(end):
            bad.append(name)
        elif end == "unknown":
            unknown.append(name)
        elif end[0].isdigit() and date.fromisoformat(end) <= today + timedelta(days=window):
            soon.append((name, end))
    return Report(soon, unknown, bad)


def main(today: date | None = None, out: TextIO | None = None) -> int:
    write = (out or sys.stdout).write
    r = report(REVIEW.read_text(encoding="utf-8"), today or date.today())
    write(f"access review: ends within {WINDOW_DAYS} days: "
          f"{', '.join(f'{n} ({d})' for n, d in r.soon) or 'nothing'}\n")
    write(f"access review: no end date known: {', '.join(r.unknown) or 'nothing'}\n")
    if r.bad:
        write(f"access review: last cell is not a date, unknown or none: {', '.join(r.bad)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
