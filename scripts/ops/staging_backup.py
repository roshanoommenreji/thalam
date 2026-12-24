"""The restore drill: save the VM's database before it is deleted, and put it back (SPEC-016).

`staging.py down` calls `dump()` before it deletes anything; `make staging-restore` calls
`restore()` on the next session's VM. The dump is data only: the new VM's migration job has
already made the schema, and `alembic_version` stays whatever that VM says. Both run inside the
database container as its own admin role, over SSH, so the agent's read-only role is never used or
changed (SPEC-016-R9).

The dump holds proposals, audit rows and chat text, so it stays on the laptop in a folder git
ignores (`backups/`, or STAGING_BACKUP_DIR outside the repository). The record beside it holds
counts and a hash only, never a row.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import azure_cli
import tf
from staging_ssh import KUBECTL, Ssh, Vm, connect, real_ssh

ROOT = azure_cli.ROOT
KEEP = 5
COMPLETE = "PostgreSQL database dump complete"
NAME = re.compile(r"^thalam-\d{8}-\d{6}\.sql$")
# schema.table: the app keeps chat state in `agent` as well as its tables in `public`.
TABLE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$")
# Version bookkeeping that every VM sets for itself, so a dump must not carry it.
SKIP = ("alembic_version", "checkpoint_migrations")
PSQL = "psql -v ON_ERROR_STOP=1 -1 -U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\""
# One count per table, exact, with no table list to keep in step with the models.
COUNT_SQL = (
    "select table_schema || '.' || table_name || '|' || (xpath('/row/c/text()', query_to_xml("
    "format('select count(*) as c from %I.%I', table_schema, table_name), false, true, '')))"
    "[1]::text "
    "from information_schema.tables where table_schema in ('public', 'agent') "
    "and table_type = 'BASE TABLE' "
    "and table_name not in ('alembic_version', 'checkpoint_migrations') "
    "order by 1;\n")


# The purge (SPEC-019-R9): a Job made from the chart's retention CronJob, so it runs as its own role
# with its own secret. Before a dump, so the saved copy holds no purged text; after a restore, so a
# dump older than the retention does not bring old text back.
PURGE = ("N=purge-$(date +%s); {kubectl} create job $N --from=cronjob/retention && "
         "{kubectl} wait --for=condition=complete --timeout=180s job/$N && "
         "{kubectl} logs job/$N")


def purge(vm: Vm) -> bool:
    code, out = vm(PURGE.format(kubectl=KUBECTL))
    if code != 0:
        return False
    print(out.strip().splitlines()[-1] if out.strip() else "ok  purge ran")
    return True


def folder(env: dict[str, str]) -> Path | None:
    """The dump folder, or None when it would sit inside the repository outside `backups/`."""
    path = Path(env.get("STAGING_BACKUP_DIR") or ROOT / "backups").expanduser().resolve()
    if path.is_relative_to(ROOT.resolve()) and path != (ROOT / "backups").resolve():
        print("FAIL  STAGING_BACKUP_DIR is inside the repository: only backups/ is ignored by git")
        return None
    return path


def _counts(vm: Vm) -> dict[str, int] | None:
    code, out = vm(f"{KUBECTL} exec -i deploy/postgres -- sh -c "
                   "'psql -At -U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\"'", COUNT_SQL)
    counts: dict[str, int] = {}
    for line in out.split():
        name, _, number = line.partition("|")
        if not TABLE.match(name) or not number.isdigit():
            return None
        counts[name] = int(number)
    return counts if code == 0 and counts else None


def _complete(text: str, counts: dict[str, int]) -> bool:
    """The whole dump: it ends as pg_dump ends, and holds a COPY for every table with rows."""
    return COMPLETE in text and all(f"COPY {t} " in text for t, n in counts.items() if n)


def _prune(where: Path) -> None:
    """Keep the newest KEEP dumps. Only files made by `dump()` match, so nothing else is touched."""
    dumps = sorted(f for f in where.iterdir() if NAME.match(f.name))
    for old in dumps[:-KEEP]:
        old.unlink()
        old.with_suffix(".json").unlink(missing_ok=True)


def dump(env: dict[str, str], run: tf.Run, ssh: Ssh, cluster: str) -> bool:
    """Copy the database off the VM. True only when a whole dump and its record are on disk."""
    where = folder(env)
    vm = connect(env, run, ssh)
    if where is None or vm is None:
        return False
    if not purge(vm):  # the copy is the safety net, so a failed purge does not stop it
        print("WARN  the purge did not run: this dump may hold text past its retention; a restore "
              "purges it again")
    counts = _counts(vm)
    if counts is None:
        print("FAIL  could not count the rows: is the database up?")
        return False
    code, text = vm(f"{KUBECTL} exec deploy/postgres -- sh -c 'pg_dump --data-only "
                    "--disable-triggers -n public -n agent --exclude-table=public.alembic_version "
                    "--exclude-table=agent.checkpoint_migrations "
                    "-U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\"'")
    if code != 0 or not _complete(text, counts):
        print("FAIL  the dump failed, was cut off or is missing a table; nothing was written")
        return False
    now = datetime.now(UTC)
    where.mkdir(parents=True, exist_ok=True)
    file = where / f"thalam-{now:%Y%m%d-%H%M%S}.sql"
    file.write_text(text, encoding="utf-8")
    record = {"time": now.isoformat(timespec="seconds"), "cluster": cluster,
              "sha256": hashlib.sha256(file.read_bytes()).hexdigest(), "tables": counts}
    file.with_suffix(".json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    _prune(where)
    print(f"ok  database saved: {file.name} ({sum(counts.values())} rows in {len(counts)} tables)")
    return True


def _pick(where: Path, name: str | None) -> Path | None:
    if name is not None:
        file = where / name
        return file if NAME.match(name) and file.is_file() else None
    dumps = sorted(f for f in where.iterdir() if NAME.match(f.name)) if where.is_dir() else []
    return dumps[-1] if dumps else None


def restore(env: dict[str, str], run: tf.Run, ssh: Ssh, name: str | None, replace: bool) -> int:
    where = folder(env)
    if where is None:
        return 1
    file = _pick(where, name)
    if file is None:
        print(f"FAIL  no dump to restore in {where.name}/ (a name looks like thalam-<date>.sql)")
        return 1
    try:
        record = json.loads(file.with_suffix(".json").read_text(encoding="utf-8"))
        wanted: dict[str, int] = record["tables"]
        digest = record["sha256"]
    except (OSError, ValueError, KeyError):
        print(f"REFUSED  {file.name} has no readable record beside it")
        return 1
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        print(f"REFUSED  {file.name} does not match its record: it was changed or damaged")
        return 1
    vm = connect(env, run, ssh)
    if vm is None:
        return 1
    here = _counts(vm)
    if here is None or not set(wanted) <= set(here):
        print("FAIL  the VM's database is not ready: tables are missing (did the migration run?)")
        return 1
    if any(here.values()) and not replace:
        print("REFUSED  the database already has rows; `--replace` empties it first")
        return 1
    sql = file.read_text(encoding="utf-8")
    if replace:
        tables = ", ".join(here)
        sql = f"TRUNCATE TABLE {tables} CASCADE;\n{sql}"
    code, _ = vm(f"{KUBECTL} exec -i deploy/postgres -- sh -c '{PSQL}'", sql)
    after = _counts(vm)
    if code != 0 or after is None or {t: after[t] for t in wanted if t in after} != wanted:
        print("FAIL  the restore did not finish, or the row counts do not match the record")
        return 1
    print(f"ok  restored {file.name}: {sum(wanted.values())} rows in {len(wanted)} tables match")
    if not purge(vm):
        print("FAIL  restored, but the purge did not run: old text may be back. Run "
              "`make staging-run retention` before anyone reads it")
        return 1
    return 0


def main(argv: list[str] | None = None, run: tf.Run = tf.real_run, ssh: Ssh = real_ssh,
         env: dict[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Put a saved database back on the VM (SPEC-016).")
    parser.add_argument("command", choices=["restore"])
    parser.add_argument("--name", help="a dump in the folder, e.g. thalam-20261221-101500.sql")
    parser.add_argument("--replace", action="store_true", help="empty the tables first")
    args = parser.parse_args(argv)
    values = azure_cli.read_env() if env is None else env
    return restore(values, run, ssh, args.name, args.replace)


if __name__ == "__main__":
    sys.exit(main())
