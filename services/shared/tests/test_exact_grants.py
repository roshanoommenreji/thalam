"""K2's grant table, compared to the database itself, privilege by privilege.

`test_db_roles.py` acts as each role and shows what it can and cannot do. This file reads the grants
the real `scripts/ops/db-roles.sql` leaves behind (it runs inside the test's rolled-back
transaction, as in `test_db_roles.py`) and compares them to K2's table written out by hand, so a
widened grant fails here by table and privilege name, even one that no behaviour test tries.
Characterisation: it pins the grants as they are today.

Skips without a migrated Postgres; CI sets THALAM_REQUIRE_DB=1, which makes a skip a failure.
"""
# covers: SPEC-003-R10, SPEC-004-R1, SPEC-007-R2, SPEC-008-R2, SPEC-009-R2, SPEC-010-R9
# covers: SPEC-011-R12

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

Switch = Callable[[str | None], Session]

LOADER, READER, AGENT = "thalam_loader", "thalam_reader", "thalam_agent"
APPROVER, EXECUTOR = "thalam_approver", "thalam_executor"
CHECKER, NOTER = "thalam_checker", "thalam_noter"
WATCHER = "thalam_watcher"
PURGER = "thalam_purger"
ROLE_NAMES = (LOADER, READER, AGENT, APPROVER, EXECUTOR, CHECKER, NOTER, WATCHER, PURGER)
CHAIN = ("proposal", "decision", "execution", "outcome",  # the append-only tables (SPEC-007-R1)
         "approval_notice",  # and the approver's memory of what it said (SPEC-008-R1)
         "check_run", "check_result", "release_evidence",  # the readiness gate (SPEC-009-R1)
         "release_notes", "release_note_line", "release_note_cite", "release_fact",  # SPEC-010-R9
         "deployment", "watch_run", "watch_signal")  # SPEC-011-R6
WATCH = ("deployment", "watch_run", "watch_signal")
NOTES = ("release_notes", "release_note_line", "release_note_cite")
SEVEN = {"component", "dependency", "release", "release_need", "release_event", "release_item",
         "calendar_window"}

# K2, "thalam_loader, exactly". The UPDATE on `component` is by column, so it is not in this table.
LOADER_TABLE_GRANTS = {
    "component": {"SELECT", "INSERT"},
    "dependency": {"SELECT", "INSERT", "DELETE"},
    "release_item": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "calendar_window": {"SELECT", "INSERT", "UPDATE", "DELETE"},
    "release": {"SELECT", "INSERT"},
    "release_need": {"SELECT", "INSERT"},
    "release_event": {"SELECT", "INSERT"},
    "release_evidence": {"SELECT", "INSERT"},  # the seeded evidence (SPEC-009-R2)
    "release_fact": {"SELECT", "INSERT"},  # the seeded pull requests (SPEC-010-R9)
    "deployment": {"SELECT", "INSERT"},  # `make deploy` stands in for CD (SPEC-011-R2)
}
LOADER_COMPONENT_UPDATE_COLUMNS = {"owner", "type", "lifecycle", "description", "retired_at"}


def _table_grants(db: Session, role: str) -> dict[str, set[str]]:
    rows = db.execute(
        text("SELECT table_name, privilege_type FROM information_schema.role_table_grants"
             " WHERE table_schema = 'public' AND grantee = :role"),
        {"role": role},
    )
    grants: dict[str, set[str]] = defaultdict(set)
    for table, privilege in rows:
        grants[table].add(privilege)
    return dict(grants)


def _column_grants(db: Session) -> set[tuple[str, str, str, str]]:
    """Column-level ACLs in `public`: (role, table, column, privilege)."""
    rows = db.execute(text(
        "SELECT r.rolname, c.relname, a.attname, x.privilege_type"
        " FROM pg_attribute a"
        " JOIN pg_class c ON c.oid = a.attrelid"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " CROSS JOIN LATERAL aclexplode(a.attacl) AS x"
        " JOIN pg_roles r ON r.oid = x.grantee"
        " WHERE n.nspname = 'public' AND a.attacl IS NOT NULL AND NOT a.attisdropped"
    ))
    return {(role, table, column, privilege) for role, table, column, privilege in rows}


def _tables(db: Session) -> set[str]:
    rows = db.execute(text("SELECT table_name FROM information_schema.tables"
                           " WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"))
    return {name for (name,) in rows}


def test_the_reader_holds_select_on_every_table_and_nothing_else(as_role: Switch) -> None:
    db = as_role(None)
    tables = _tables(db)
    assert SEVEN <= tables  # the reader also reads alembic_version: "every table in public"
    assert _table_grants(db, READER) == {table: {"SELECT"} for table in tables}


def test_the_loader_holds_exactly_the_grants_in_k2(as_role: Switch) -> None:
    db = as_role(None)
    assert _table_grants(db, LOADER) == LOADER_TABLE_GRANTS


def test_the_loader_may_update_only_five_columns_of_component(as_role: Switch) -> None:
    db = as_role(None)
    expected = {(LOADER, "component", column, "UPDATE")
                for column in LOADER_COMPONENT_UPDATE_COLUMNS}
    # SPEC-019: the alert loop reads four audit columns and the purge reads and edits a few more
    approver_reads = ("at", "lookup", "outcome", "verdict", "ms")
    purger_reads = ("at", "actor", "thread", "question")
    expected |= {(APPROVER, "audit_event", c, "SELECT") for c in approver_reads}
    expected |= {(PURGER, "audit_event", c, "SELECT") for c in purger_reads}
    expected |= {(PURGER, "audit_event", "question", "UPDATE"),
                 (PURGER, "proposal", "id", "SELECT"), (PURGER, "proposal", "at", "SELECT")}
    expected |= {(PURGER, t, "proposal_id", "SELECT")
                 for t in ("decision", "execution", "outcome", "approval_notice")}
    assert _column_grants(db) == expected  # no other column ACL for either role, or for anyone
    for column in ("id", "name"):
        allowed = db.execute(text(
            f"SELECT has_column_privilege('{LOADER}', 'component', '{column}', 'UPDATE')"
        )).scalar_one()
        assert allowed is False, column


def test_written_once_tables_have_no_update_delete_or_truncate_for_either_role(
        as_role: Switch) -> None:
    db = as_role(None)
    for role in ROLE_NAMES:
        grants = _table_grants(db, role)
        for table in ("release", "release_need", "release_event"):
            assert not grants.get(table, set()) & {"UPDATE", "DELETE", "TRUNCATE"}, (role, table)


def test_no_role_holds_truncate_references_or_trigger_anywhere(as_role: Switch) -> None:
    db = as_role(None)
    for role in ROLE_NAMES:
        every = {p for privileges in _table_grants(db, role).values() for p in privileges}
        assert not every & {"TRUNCATE", "REFERENCES", "TRIGGER"}, role


def test_the_loader_may_use_its_sequences_and_nobody_else_may_use_any(as_role: Switch) -> None:
    db = as_role(None)
    sequences = [name for (name,) in db.execute(text(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind = 'S' ORDER BY c.relname"))]
    assert sequences, "no sequences in public: the check would prove nothing"
    assert {"audit_event_id_seq", "model_call_id_seq"} <= set(sequences)
    assert {f"{t}_id_seq" for t in CHAIN} <= set(sequences)
    for sequence in sequences:
        # The loader never writes the audit trail, the model calls or the proposal chain, so it
        # may not even draw their numbers. The others need no sequence at all: an identity column
        # is filled on the strength of INSERT.
        loader_uses = sequence not in ("audit_event_id_seq", "model_call_id_seq",
                                       *(f"{t}_id_seq" for t in CHAIN))
        for role, privilege, expected in (
                (LOADER, "USAGE", loader_uses), (LOADER, "SELECT", False),
                (LOADER, "UPDATE", False),
                (READER, "USAGE", False), (READER, "SELECT", False), (READER, "UPDATE", False),
                (AGENT, "USAGE", False), (AGENT, "SELECT", False), (AGENT, "UPDATE", False),
                (APPROVER, "USAGE", False), (APPROVER, "SELECT", False),
                (APPROVER, "UPDATE", False),
                # the executor appends the one `released` event (SPEC-011-R11): its counter only
                (EXECUTOR, "USAGE", sequence == "release_event_id_seq"),
                (EXECUTOR, "SELECT", False),
                (EXECUTOR, "UPDATE", False),
                (CHECKER, "USAGE", False), (CHECKER, "SELECT", False),
                (CHECKER, "UPDATE", False)):
            held = db.execute(text(
                f"SELECT has_sequence_privilege('{role}', 'public.{sequence}', '{privilege}')"
            )).scalar_one()
            assert held is expected, (role, sequence, privilege)


def test_public_has_no_connect_or_temporary_and_only_the_six_roles_connect(
        as_role: Switch) -> None:
    db = as_role(None)
    public = {privilege for (privilege,) in db.execute(text(
        "SELECT x.privilege_type FROM pg_database d"
        " CROSS JOIN LATERAL aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) AS x"
        " WHERE d.datname = current_database() AND x.grantee = 0"))}
    assert not public & {"CONNECT", "TEMPORARY"}, public
    for role in ROLE_NAMES:
        for privilege, expected in (("CONNECT", True), ("TEMPORARY", False), ("CREATE", False)):
            held = db.execute(text(
                f"SELECT has_database_privilege('{role}', current_database(), '{privilege}')"
            )).scalar_one()
            assert held is expected, (role, privilege)


def test_no_role_has_a_special_attribute_or_belongs_to_another_role(as_role: Switch) -> None:
    db = as_role(None)
    rows = db.execute(text(
        "SELECT rolname, rolsuper, rolcreaterole, rolcreatedb, rolbypassrls, rolreplication,"
        " rolcanlogin FROM pg_roles"
        " WHERE rolname IN ('thalam_loader', 'thalam_reader', 'thalam_agent', 'thalam_approver',"
        " 'thalam_executor', 'thalam_checker', 'thalam_noter', 'thalam_watcher',"
        " 'thalam_purger')"
    )).all()
    assert {row.rolname for row in rows} == set(ROLE_NAMES)
    for row in rows:
        assert not (row.rolsuper or row.rolcreaterole or row.rolcreatedb or row.rolbypassrls
                    or row.rolreplication), row.rolname
        assert row.rolcanlogin, row.rolname
    members = db.execute(text(
        "SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member"
        " WHERE r.rolname IN ('thalam_loader', 'thalam_reader', 'thalam_agent', 'thalam_approver',"
        " 'thalam_executor', 'thalam_checker', 'thalam_noter', 'thalam_watcher',"
        " 'thalam_purger')")).all()
    assert members == []


@pytest.mark.parametrize("role", ROLE_NAMES)
def test_each_role_may_use_the_public_schema(as_role: Switch, role: str) -> None:
    db = as_role(None)
    usage = db.execute(text(f"SELECT has_schema_privilege('{role}', 'public', 'USAGE')"))
    assert usage.scalar_one() is True


def test_the_agent_holds_exactly_its_grants(as_role: Switch) -> None:
    db = as_role(None)
    assert _table_grants(db, AGENT) == {**{t: {"SELECT"} for t in SEVEN},
                                        "audit_event": {"INSERT"},
                                        "model_call": {"SELECT", "INSERT"},
                                        "proposal": {"SELECT", "INSERT"},
                                        "outcome": {"SELECT"},  # SPEC-008-R2
                                        "check_run": {"SELECT"},  # SPEC-009-R2: it reads runs,
                                        "check_result": {"SELECT"},  # and cannot write them
                                        **{t: {"SELECT"} for t in NOTES},  # SPEC-010-R9
                                        **{t: {"SELECT"} for t in WATCH}}  # SPEC-011-R12
    rows = db.execute(text(
        "SELECT table_name, privilege_type FROM information_schema.role_table_grants"
        " WHERE table_schema = 'agent' AND grantee = :role"), {"role": AGENT}).all()
    writable = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
    assert set(rows) == {(t, p) for t in writable for p in ("SELECT", "INSERT", "UPDATE")}


def test_the_agent_can_create_nothing(as_role: Switch) -> None:
    db = as_role(None)
    for schema in ("public", "agent"):
        assert db.execute(text(
            f"SELECT has_schema_privilege('{AGENT}', '{schema}', 'CREATE')")).scalar_one() is False


def test_nobody_but_the_agent_may_write_the_audit_trail(as_role: Switch) -> None:
    db = as_role(None)
    assert "INSERT" not in _table_grants(db, LOADER).get("audit_event", set())
    assert "INSERT" not in _table_grants(db, READER).get("audit_event", set())
    assert _table_grants(db, LOADER).get("audit_event") is None  # not even to read it


def test_the_agent_finds_its_checkpoints_before_anything_else(as_role: Switch) -> None:
    db = as_role(None)
    config = db.execute(text("SELECT rolconfig FROM pg_roles WHERE rolname = :r"),
                        {"r": AGENT}).scalar_one()
    assert "search_path=agent, public" in config


def test_the_approver_and_the_executor_hold_exactly_their_grants(as_role: Switch) -> None:
    """SPEC-007-R2. The approver reads proposals and outcomes (to list the open ones) and appends
    a decision; the executor reads proposals, decisions and the graph (to ask the policy again) and
    appends executions and outcomes."""
    db = as_role(None)
    assert _table_grants(db, APPROVER) == {"proposal": {"SELECT"}, "outcome": {"SELECT"},
                                           "decision": {"SELECT", "INSERT"},
                                           "execution": {"SELECT"},
                                           "approval_notice": {"SELECT", "INSERT"},
                                           "audit_event": {"INSERT"},  # refused clicks (R3)
                                               "alert_state": {"SELECT", "INSERT", "UPDATE"},
                                           "check_run": {"SELECT"},  # the card cites the run
                                           "check_result": {"SELECT"},  # and counts its failures
                                           "watch_run": {"SELECT"},  # the close card
                                           "watch_signal": {"SELECT"}}  # shows the numbers
    assert _table_grants(db, EXECUTOR) == {**{t: {"SELECT"} for t in SEVEN},
                                           "release_event": {"SELECT", "INSERT"},  # released
                                           "watch_run": {"SELECT"},  # SPEC-011-R8
                                           "proposal": {"SELECT"}, "decision": {"SELECT"},
                                           "execution": {"SELECT", "INSERT"},
                                           "outcome": {"SELECT", "INSERT"},
                                           "check_run": {"SELECT"},  # the policy input (R9)
                                           # SPEC-023-R2: the draft is read again at write time
                                           "release_notes": {"SELECT"},
                                           "release_note_line": {"SELECT"}}
    for role in (APPROVER, EXECUTOR):  # and nothing in the agent schema, nothing to create
        assert db.execute(text("SELECT count(*) FROM information_schema.role_table_grants"
                               " WHERE table_schema = 'agent' AND grantee = :r"),
                          {"r": role}).scalar_one() == 0
        for schema in ("public", "agent"):
            can_create = db.execute(text(
                f"SELECT has_schema_privilege('{role}', '{schema}', 'CREATE')")).scalar_one()
            assert can_create is False, (role, schema)


def test_nobody_may_change_or_remove_a_row_in_the_proposal_chain(as_role: Switch) -> None:
    """SPEC-007-R2: append-only. Only INSERT and SELECT appear on these four tables, for anyone.

    The one exception is the retention purge (SPEC-019-R7, ADR-0033, ACR-019): `thalam_purger` may
    DELETE, and nothing more, so a proposal can leave only when it is a year old."""
    db = as_role(None)
    for role in ROLE_NAMES:
        grants = _table_grants(db, role)
        allowed = {"SELECT", "INSERT"} | ({"DELETE"} if role == PURGER else set())
        for table in CHAIN:
            assert not grants.get(table, set()) - allowed, (role, table)
    for table in CHAIN:  # and it cannot add or change a row
        assert not _table_grants(db, PURGER).get(table, set()) & {"INSERT", "UPDATE"}, table


def test_only_the_right_role_may_write_each_table_of_the_chain(as_role: Switch) -> None:
    db = as_role(None)
    writers = {"proposal": {AGENT, WATCHER}, "deployment": {LOADER},
               "watch_run": {WATCHER}, "watch_signal": {WATCHER}, "decision": {APPROVER},
               "execution": {EXECUTOR}, "outcome": {EXECUTOR},
               "approval_notice": {APPROVER}, "check_run": {CHECKER},
               "check_result": {CHECKER}, "release_evidence": {LOADER},
               "release_notes": {NOTER}, "release_note_line": {NOTER},
               "release_note_cite": {NOTER}, "release_fact": {LOADER}}
    for table, expected in writers.items():
        actual = {role for role in ROLE_NAMES if "INSERT" in _table_grants(db, role).get(table, ())}
        assert actual == expected, table


def test_the_checker_holds_exactly_its_grants(as_role: Switch) -> None:
    """SPEC-009-R2. It reads the graph and the evidence and appends its own runs and results. It
    cannot see a proposal, a decision or the audit trail, and can create nothing."""
    db = as_role(None)
    assert _table_grants(db, CHECKER) == {**{t: {"SELECT"} for t in SEVEN},
                                          "release_evidence": {"SELECT"},
                                          "check_run": {"SELECT", "INSERT"},
                                          "check_result": {"SELECT", "INSERT"}}
    for schema in ("public", "agent"):
        can_create = db.execute(text(
            f"SELECT has_schema_privilege('{CHECKER}', '{schema}', 'CREATE')")).scalar_one()
        assert can_create is False, schema


def test_the_noter_holds_exactly_its_grants(as_role: Switch) -> None:
    """SPEC-010-R9. It reads the graph, the pull-request facts and the readiness runs, and appends
    its own drafts. It cannot see a proposal, a decision, the audit trail or the evidence, and can
    create nothing."""
    db = as_role(None)
    assert _table_grants(db, NOTER) == {**{t: {"SELECT"} for t in SEVEN},
                                        "release_fact": {"SELECT"},
                                        "check_run": {"SELECT"}, "check_result": {"SELECT"},
                                        **{t: {"SELECT", "INSERT"} for t in NOTES}}
    for schema in ("public", "agent"):
        can_create = db.execute(text(
            f"SELECT has_schema_privilege('{NOTER}', '{schema}', 'CREATE')")).scalar_one()
        assert can_create is False, schema


def test_the_watcher_holds_exactly_its_grants(as_role: Switch) -> None:
    """SPEC-011-R12. It reads the graph and the deployments, appends its own runs and files one
    kind of thing: a proposal. It cannot decide, execute or change a release."""
    db = as_role(None)
    assert _table_grants(db, WATCHER) == {**{t: {"SELECT"} for t in SEVEN},
                                          "deployment": {"SELECT"}, "outcome": {"SELECT"},
                                          "proposal": {"SELECT", "INSERT"},
                                          "watch_run": {"SELECT", "INSERT"},
                                          "watch_signal": {"SELECT", "INSERT"}}
    for schema in ("public", "agent"):
        can_create = db.execute(text(
            f"SELECT has_schema_privilege('{WATCHER}', '{schema}', 'CREATE')")).scalar_one()
        assert can_create is False, schema
