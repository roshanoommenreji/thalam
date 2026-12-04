# Lab 01 — The release graph, local (SPEC-002)

Proves SPEC-002's live requirements R1, R3 and R15
([spec](../specs/SPEC-002-phase-1-release-graph.md)). You run Thalam's Phase 1 on your own
machine. Postgres runs in Docker. A fixture company, a made-up company of 8 services kept as test
data in `evals/company/`, is loaded into it. Then you ask what must ship before `cart-api 2.3`. No
model is called, nothing goes to Azure, and it costs ₹0.

Never paste a password, a token or an address into chat or into this file (CLAUDE.md rule 6). The
evidence below records only commands, outputs that hold none of those, and the date.

The expected outputs come from real runs, with two exceptions named at the end of this lab
("About the expected outputs").

**You need:**
- Docker Desktop, running;
- `uv`;
- GNU Make. On Windows, install it with `scoop install make`;
- a clone of the repository at `main`.

Run every command from the repository root. On Windows use Git Bash; PowerShell cannot run §4's
snippet or §8's commands.

**Cost:** ₹0. Postgres uses about 200 MB of RAM.

## 1. Settings in `.env`

Copy `.env.example` to `.env` if you have no `.env` yet. Set these, choosing your own passwords:

```
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_DB=thalam
POSTGRES_USER=thalam
POSTGRES_PASSWORD=<your own>
THALAM_LOADER_PASSWORD=<your own>
THALAM_READER_PASSWORD=<your own>
```

- **Set all three passwords before the first `make db-up`.** Use letters and digits only. Compose
  expands a `$` in `.env`, and Thalam's settings reader does not, so the two would read different
  passwords.
- **Three logins, three passwords.** `POSTGRES_USER` owns the database and runs the migrations.
  `thalam_loader` writes the fixture company into it. `thalam_reader` answers questions and can
  only read.
- **Why `127.0.0.1` and not `localhost`:** on Windows, `localhost` tries `::1` first. Postgres
  listens on `127.0.0.1` only, so each connection waits out the 5-second timeout before it tries
  the next address (measured on 2026-11-27: 5.08 s against 0.06 s).
- **How Thalam reads them:** a setting in the environment wins over `.env`, and each program asks
  only for the names it needs (`thalam_shared.env`). Nothing exports the whole file.

## 2. Postgres — SPEC-002-R1

```bash
make sync
make db-up
```

- `make sync` runs `uv sync --locked --all-extras`. It installs exactly the versions in `uv.lock`
  into `.venv`, as CI does. The first run takes about a minute.
- `make db-up` runs `docker compose up -d --wait postgres`. The first time, it downloads the
  Postgres image. Then it waits for the health check, which tries every 5 seconds, 12 times, so up
  to a minute.

Expected: the last line is `Container thalam-postgres-1  Healthy`. Compose builds that name from
the project `thalam` and the service `postgres` in `compose.yaml`.

Check that it listens on your machine only:

```bash
docker compose ps --format "{{.Ports}}"
```

Expected: `127.0.0.1:5432->5432/tcp`. No other machine on your network can reach it.

**Evidence (SPEC-002-R1):** _not run yet_

## 3. The schema and the two roles — SPEC-002-R3

```bash
make migrate
make db-roles
```

Expected, on an empty database:

```
uv run alembic upgrade head
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, The release graph: seven tables (SPEC-002-R2).
uv run python scripts/ops/db_roles.py
roles ready: thalam_loader, thalam_reader
```

On a database already at the head, the `Running upgrade` line is missing. That is fine.

- `make migrate` creates the seven tables as the owner.
- `make db-roles` creates `thalam_loader` and `thalam_reader`, sets their passwords, and grants
  each exactly what it may do. A grant is a permission Postgres gives a role, such as SELECT on a
  table. Run `make db-roles` again after every `make migrate`: a grant on all tables reaches only
  the tables that exist when it runs.
- No password reaches Postgres. `db_roles.py` computes each role's SCRAM-SHA-256 verifier on your
  machine and sends only the verifier: a salted hash that Postgres can check a login against, but
  that does not give the password back.

## 4. The reader cannot write — SPEC-002-R3

`thalam_reader` is held by two locks. It logs in read-only, and its grants allow SELECT only. This
snippet tries one INSERT against each lock, and prints the SQLSTATE of each error. A SQLSTATE is
the five-character code Postgres gives every error, so a script can tell one error from another.

```bash
uv run python - <<'EOF'
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from thalam_shared.db import engine

INSERT = text("INSERT INTO calendar_window (name, kind, starts, ends) "
              "VALUES ('x', 'freeze', '2027-01-01', '2027-01-02')")
for label, first in (("as it logs in", None),
                     ("after SET TRANSACTION READ WRITE", "SET TRANSACTION READ WRITE")):
    try:
        with engine("reader").begin() as c:
            if first:
                c.execute(text(first))
            c.execute(INSERT)
        print(label, "-> WRITE ALLOWED: stop and report this")
    except DBAPIError as exc:
        print(label, "-> error:", getattr(exc.orig, "sqlstate", None))
EOF
```

Expected, and the only pass:

```
as it logs in -> error: 25006
after SET TRANSACTION READ WRITE -> error: 42501
```

- **25006** (`read_only_sql_transaction`): `db-roles.sql` sets `default_transaction_read_only` for
  `thalam_reader`, so every transaction it opens starts read-only. That is only a default. The
  role may switch it off for its own transaction, and the second attempt does. It still matters:
  code must ask for a write on purpose, so even a grant added by mistake does not let an ordinary
  query write.
- **42501** (`insufficient_privilege`): the grant then refuses the INSERT. The grant is the real
  wall, and it is what Phase 2's agent inherits (CLAUDE.md rule 3).
- **Anything else is not a pass:**
  - `error: None` means the login failed, because Postgres is down or the reader's password is
    wrong. psycopg gives no SQLSTATE when it cannot log in. See §8, "Postgres is not reachable".
  - `error: 42P01` means the table is missing. Run §3.
  - `WRITE ALLOWED` means the reader wrote. Stop and find out why before going on.

**Evidence (SPEC-002-R3):** _not run yet_

## 5. Load the fixture company

```bash
make load
make load
```

It runs twice on purpose: the second run proves that loading the same files again writes nothing.

Expected, the first time:

```
uv run python -m thalam_collector load evals/company
loaded: 8 component, 11 dependency, 17 release, 9 release_need, 81 release_event, 14 release_item, 2 calendar_window
```

The second time:

```
uv run python -m thalam_collector load evals/company
loaded: nothing new
```

What the load reads: the catalog (`evals/company/catalog/*.yaml`), one release file per component
(`evals/company/releases/<component>.yaml`, which the code calls a manifest), the Jira-shaped
files and the calendar.

What the load does:
- **It checks every file first.** One problem anywhere, and nothing is written (§8 shows one).
- **The mirror tables follow the files.** A mirror table holds what the files say now:
  `component`, `dependency`, `release_item` and `calendar_window`. A component that leaves the
  catalog is retired, never deleted, and keeps its releases, their needs and their events.
- **History is written once.** `release`, `release_need` and `release_event` only gain rows. The
  loader's role can INSERT into them but never UPDATE or DELETE. A load that would rewrite history
  stops before its first write, and so does one that adds an event dated at or before a release's
  latest stored event.
- **Two loads at once queue.** Each load first takes a Postgres advisory lock, a named lock that
  only Thalam's own code checks, so a second load waits for the first. Event times compare in UTC.

## 6. The question — SPEC-002-R15

```bash
make ask Q="before cart-api 2.3"
```

Expected:

```
cart-api 2.3.0 · planned · window 2026-12-08
Ship first, in order:
  1. pricing-svc 1.8.0 · scoped · 2026-12-03 · cart-api 2.3.0 needs >=1.8.0, prod runs 1.7.0
Already satisfied:
  - catalog-svc >=2.5.0 (for cart-api 2.3.0) · prod runs 2.5.0
  - ledger-svc >=4.1.0 (for pricing-svc 1.8.0) · prod runs 4.2.0
  - promo-svc >=1.2.0 (for pricing-svc 1.8.0) · prod runs 1.2.0
Blockers: none
```

How to read it:
- **Prod** is the highest released version of a component. **In flight** means a release that is
  not yet released, rolled back or cancelled.
- `pricing-svc 1.8.0` ships first. Prod runs 1.7.0, and `cart-api 2.3.0` needs 1.8.0 or later.
  Its window says 2026-12-03 because a re-plan event, which moves a release's window, moved it
  from 2026-12-01.
- The answer follows `pricing-svc 1.8.0`'s own needs too. Prod already satisfies both, so nothing
  more is added.
- `ledger-svc 4.3.0` is in flight, but it is not a step. Prod's 4.2.0 already meets the need.

Then a blocker: a need that no released or in-flight version satisfies. Run the command directly,
so you see its own exit code:

```bash
uv run python -m thalam_shared.ask before web-shop 5.1; echo "exit $?"
```

Expected:

```
web-shop 5.1.0 · planned · window 2026-12-11
Ship first, in order:
  1. pricing-svc 1.8.0 · scoped · 2026-12-03 · cart-api 2.3.0 needs >=1.8.0, prod runs 1.7.0
  2. cart-api 2.3.0 · planned · 2026-12-08 · web-shop 5.1.0 needs >=2.3.0, prod runs 2.2.0
Already satisfied:
  - catalog-svc >=2.5.0 (for cart-api 2.3.0) · prod runs 2.5.0
  - ledger-svc >=4.1.0 (for pricing-svc 1.8.0) · prod runs 4.2.0
  - promo-svc >=1.2.0 (for pricing-svc 1.8.0) · prod runs 1.2.0
Blockers:
  - web-shop 5.1.0 needs catalog-svc >=3.0.0: no release satisfies >=3.0.0 (prod runs 2.5.0)
exit 3
```

No release of `catalog-svc` 3.x is planned. The answer still lists the steps it found, then the
blocker, and exits 3. Through `make ask`, the same answer ends with
`make: *** [Makefile:<line>: ask] Error 3`, and `make` itself exits 2. So read exit codes from the
direct command (§8).

The other three questions:

```bash
make ask Q="upstream checkout-svc"
make ask Q="downstream ledger-svc"
make ask Q="order"
```

Expected:

```
upstream of checkout-svc:
  - cart-api
  - catalog-svc
  - ledger-svc
  - payments-gw
  - pricing-svc
  - promo-svc
```

```
downstream of ledger-svc:
  - cart-api
  - checkout-svc
  - payments-gw
  - pricing-svc
  - web-shop
```

```
In flight, in a safe order:
  1. ledger-svc 4.3.0 · planned · 2026-12-15
  2. payments-gw 3.2.1 · ready · 2026-12-02
  3. pricing-svc 1.8.0 · scoped · 2026-12-03
  4. cart-api 2.3.0 · planned · 2026-12-08
  5. checkout-svc 3.0.0 · planned · 2026-12-10
  6. web-shop 5.1.0 · planned · 2026-12-11
```

- `upstream` and `downstream` follow the catalog's `dependsOn`, transitively. `downstream` is a
  component's blast radius.
- `order` lists each in-flight release after the in-flight releases it needs. A need that prod
  already meets adds no constraint. A lower in-flight version of a component comes before a higher
  one. Ties go by name, then lowest version. Windows play no part.
- `ledger-svc 4.3.0` needs nothing in flight, so it could ship at any point. It is first only
  because ties go by name.
- `before` lists only what the target's needs require, so `order` can name a release that
  `before` leaves out. That is by design (R10).

**Evidence (SPEC-002-R15):** _not run yet_

## 7. Stop it

```bash
make db-down
```

The data volume stays, so `make db-up` brings the graph back. To drop it, run
`docker compose down -v`.

## 8. If something fails

The two commands keep the exit codes their own contracts record: K7 and K8 in
`blueprint/contracts/`, the frozen descriptions of what each part of Thalam promises. Aligning
them was declined on 2026-12-03
([ACR-003](../../blueprint/changes/ACR-003-loader-contract-text.md)). An ACR is the change
request that a frozen contract needs. `make` turns any failure into its own
exit 2, so a script reads the codes from the `uv run python -m ...` commands.

| Exit | `python -m thalam_collector load` (`make load`) | `python -m thalam_shared.ask` (`make ask`) |
|---|---|---|
| 0 | loaded, or nothing was new | answered |
| 1 | the files have problems; nothing was written | Postgres unreachable, or the graph it holds cannot be read |
| 2 | a usage error, a missing folder or a missing setting | an unknown name, bad input or a missing setting |
| 3 | Postgres unreachable or refused, or any other database error | answered with blockers, or the needs form a loop |

**A setting is missing.** The message names it, for example:

```
set POSTGRES_PASSWORD in .env (see .env.example)
```

It is in neither the environment nor `.env`. Add it from §1. `load` and `ask` exit 2.

**Postgres is not reachable.** Each command says so in its own words:

```
Postgres is not reachable as thalam_loader: run `make db-up`, `make migrate` and `make db-roles`
Postgres is not reachable as thalam_reader: run `make db-up`, `make migrate`, `make db-roles` and `make load`
Postgres is not reachable: run `make db-up`, then `make migrate`
```

The first is `load` (exit 3), the second `ask` (exit 1), and the third `db_roles.py`, which
`make db-roles` runs (exit 1). A failed login gives the same messages as a stopped Postgres. The
usual causes:
- Docker Desktop is not running, or §2 was skipped;
- `POSTGRES_PORT` is wrong;
- a role's password in `.env` changed after the last `make db-roles`. Run `make db-roles` again;
- `POSTGRES_PASSWORD` changed after the first `make db-up`. The image used it only when it created
  the volume, so `make db-roles` prints the third line. Put the old one back, or run
  `docker compose down -v` (this drops the data) and start again from §2.

To see it on purpose without stopping Postgres, point both commands at a closed port. The
environment wins over `.env`:

```bash
POSTGRES_PORT=1 uv run python -m thalam_collector load evals/company; echo "exit $?"
POSTGRES_PORT=1 uv run python -m thalam_shared.ask before cart-api 2.3; echo "exit $?"
```

Expected:

```
Postgres is not reachable as thalam_loader: run `make db-up`, `make migrate` and `make db-roles`
exit 3
Postgres is not reachable as thalam_reader: run `make db-up`, `make migrate`, `make db-roles` and `make load`
exit 1
```

**A company file is wrong.** `load` prints each problem as `problem: <file>: <field>: <message>`,
then `nothing was written`, and exits 1. The file is named from `evals/company/`. At most 50
problems print, then `and N more`. For example, a need written `=>1.8.0` in
`evals/company/releases/cart-api.yaml` gives:

```
problem: releases/cart-api.yaml: releases[1].needs.pricing-svc: not a version range: '=>1.8.0' (use >=, >, <=, <, == or !=)
nothing was written
```

Fix the field it names and load again.

**A release file rewrote history.** A problem that says `written once`,
`history is only appended` or `can only move with a replan event` means a release file changed
something already loaded. A release, its needs, its Jira version and its events are written once.
Add a new event instead of editing an old one: `replan` moves a window, and `cancelled` drops a
release.

**The database refused the load.** `load` prints the driver's error class and the SQLSTATE, with
a hint for the two common ones, and exits 3:

```
load failed: <error class>, SQLSTATE 42501: run `make db-roles`
load failed: <error class>, SQLSTATE 42P01: run `make migrate` first
```

- **42501:** the loader lacks a grant, usually because `make migrate` ran without `make db-roles`
  after it.
- **42P01:** a table is missing. `make db-roles` gives the same hint for it, in a line that starts
  `db-roles failed:`. Its script, `db_roles.py`, exits 1.

**`ask` cannot use what it read.** It prints this and exits 1:

```
the graph in Postgres cannot be read (a release has no events, or a need is not a version range): was it written by `make load`?
```

Something other than `make load` wrote the tables. Start again from an empty database: run
`docker compose down -v`, then §2 to §5.

**`ask` does not know the name.** Exit 2, with one of:

```
no component named 'nosuch'
no release cart-api 9.9.0
usage: make ask Q="before <component> <version>", "upstream <component>", "downstream <component>" or "order"
```

A version may be written `2.3` or `2.3.0`.

**`no such folder: ...`:** the folder given to `load` does not exist. Exit 2.

**Port 5432 is already in use:** another Postgres runs on your machine. Stop it, or change both
`POSTGRES_PORT` in `.env` and the first port of `127.0.0.1:5432:5432` in `compose.yaml`.

## About the expected outputs

Every "Expected" block from §3 on was copied from a real run on 2026-12-03, against a throwaway
Postgres from the same image `compose.yaml` pins. §4's block was run again on 2026-12-04, after
its snippet changed. Two are not from that run:
- §2 is read from `compose.yaml` and the `Makefile`;
- the first `make migrate` in §3 is the line Alembic prints for
  `migrations/versions/0001_release_graph.py`, because that database was already at the head.
