"""The access review and the code cannot disagree (SPEC-020-R1 to R4, R6).

Reads files only: db-roles.sql, the Terraform, the secret lists and docs/security/access-review.md.
"""
# covers: SPEC-020-R1, SPEC-020-R2, SPEC-020-R3, SPEC-020-R4, SPEC-020-R6

from __future__ import annotations

import re

import access_review as ar
import pytest

TEXT = ar.REVIEW.read_text(encoding="utf-8")
TABLES = ar.sections(TEXT)
ROLES = TABLES["Database roles"]
SECRETS = TABLES["Secrets and tokens"]
AZURE = TABLES["Azure role assignments"]
# What the agent may write, besides its own conversation state in the `agent` schema (CLAUDE.md 3):
# a proposal, the audit trail and the model-call log. Nothing else.
AGENT_MAY_WRITE = {"proposal", "audit_event", "model_call"}


def test_every_database_role_is_in_the_review() -> None:
    """R1: the roles, and what each may write, match db-roles.sql exactly."""
    assert ar.ids(ROLES) == ar.roles_in_sql()
    derived = ar.writes_by_role()
    for row in ROLES:
        role, written = row[0].strip("`"), row[2]
        listed = set() if written == "none" else {w.strip() for w in written.split(",")}
        assert listed == derived.get(role, set()), f"{role}: the review and the grants differ"


def test_every_secret_is_in_the_review() -> None:
    """R2: every secret name has a row, and its last cell is a date, unknown or a reason."""
    assert ar.secret_names() <= ar.ids(SECRETS)
    for row in SECRETS:
        assert ar.END.match(row[-1]), f"{row[0]}: the last cell is {row[-1]!r}"
        assert row[1] in {"password", "token", "key", "secret", "setting"}, row[0]


def test_every_azure_role_is_in_the_review_and_none_is_broad() -> None:
    """R3: the assignments match infra/, and none is Owner, Contributor or a wildcard."""
    found = ar.azure_assignments()
    assert ar.ids(AZURE) == set(found)
    assert not [n for n, role in found.items() if role in ar.BROAD_ROLES]
    for path in (ar.ROOT / "infra").rglob("*.tf"):
        for block in re.findall(r'resource "azurerm_role_definition".*?\n\}',
                                path.read_text(encoding="utf-8"), re.S):
            assert not re.search(r'"\*"', block), f"{path.name}: a role that grants every action"


def test_no_row_without_a_source() -> None:
    """R4: a removed role, secret or assignment cannot stay alive in the review."""
    assert ar.ids(ROLES) <= ar.roles_in_sql()
    assert ar.ids(SECRETS) <= ar.secret_names()
    assert ar.ids(AZURE) <= set(ar.azure_assignments())


def test_the_agent_role_writes_only_where_the_rules_say() -> None:
    """R6: the agent files a proposal, appends audit and model calls, keeps its chat state."""
    for entry in ar.writes_by_role()["thalam_agent"]:
        table = entry.split(":")[0]
        assert table in AGENT_MAY_WRITE or table.startswith("agent."), entry
        if table in AGENT_MAY_WRITE:
            assert entry.endswith(":I"), f"{entry}: the agent only appends here"


def test_the_review_holds_names_and_no_values() -> None:
    """CLAUDE.md 6: no key, UUID, address or long random string in the file."""
    assert ar.refuses_a_value(TEXT) == []


@pytest.mark.parametrize("value", [
    "token xoxb-1234-abcdefgh", "id 3f2b8c1e-9a4d-4e7b-8c21-0a1b2c3d4e5f",
    "host 192.0.2.7", "key QWxhZGRpbjpvcGVuIHNlc2FtZSBhbmQgbW9yZSB0ZXh0IGhlcmU=",
])
def test_the_value_guard_catches_a_value(value: str) -> None:
    assert ar.refuses_a_value(value)


def test_the_parser_counts_a_column_update_and_a_revoke_clears() -> None:
    sql = ("GRANT SELECT (a), UPDATE (b), DELETE ON t TO r1, r2;"
           " GRANT INSERT ON s.x TO r1; REVOKE ALL ON ALL TABLES IN SCHEMA s FROM r1;")
    assert ar.writes_by_role(sql) == {"r1": {"t:UD"}, "r2": {"t:UD"}}
