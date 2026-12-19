"""`make staging-records`: copy what was proposed, decided and done off the VM (SPEC-013-R10).

The VM's database is deleted with it. The dump holds Slack user IDs, so it goes outside the
repository: STAGING_RECORDS_DIR, or ~/thalam-records.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import azure_cli
import tf
from staging_ssh import KUBECTL, Ssh, connect, real_ssh

ROOT = azure_cli.ROOT
TABLES = ("proposal", "decision", "execution", "outcome", "audit_event")
COMPLETE = "PostgreSQL database dump complete"


def main(run: tf.Run = tf.real_run, ssh: Ssh = real_ssh,
         env: dict[str, str] | None = None) -> int:
    values = azure_cli.read_env() if env is None else env
    folder = Path(values.get("STAGING_RECORDS_DIR") or "~/thalam-records").expanduser().resolve()
    if folder.is_relative_to(ROOT.resolve()):
        print("FAIL  STAGING_RECORDS_DIR is inside the repository: the records never go in git")
        return 1
    vm = connect(values, run, ssh)
    if vm is None:
        return 1
    tables = " ".join(f"-t {t}" for t in TABLES)
    code, dump = vm(f"{KUBECTL} exec deploy/postgres -- sh -c "
                    f"'pg_dump --data-only -U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\" {tables}'")
    if code != 0 or COMPLETE not in dump:
        print("FAIL  the dump failed or was cut off; nothing was written")
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"records-{datetime.now():%Y%m%d-%H%M%S}.sql"
    file.write_text(dump, encoding="utf-8")
    print(f"ok  {file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
