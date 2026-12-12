# Lab 01 — The release graph, local: Postgres, a fixture company and one question

Proves SPEC-002's live requirements, R1, R3 and R15 ([spec](../specs/SPEC-002-phase-1-release-graph.md);
its shape is [ADR-0015](../adr/0015-phase-1-shape.md)). Written so a stranger can repeat it from
zero. You will start Postgres in Docker, load a fixture company of 8 services into it, and ask what
must ship before `cart-api 2.3`. No model is called, nothing goes to Azure, and it costs ₹0.

**Never write any of these here** (CLAUDE.md rule 6): a password, a token, a database address other
than the placeholder `127.0.0.1`, or any real site, tenant or account name. Evidence below records
only commands, outputs that hold none of those, and the date. Where this lab shows output, yours
should match it line for line.

**You need:**
- Docker (Docker Desktop on Windows or macOS), running, with Compose.
- Git, `uv` and GNU Make. On Windows use Git Bash (the Makefile runs in bash) and
  `scoop install make`.
- A clone of the repository at `main`, with its folder as the working directory:
  `git clone https://github.com/<owner>/thalam.git && cd thalam`.
- Port 5432 free on your machine.

**Cost:** ₹0. Postgres uses about 200 MB of RAM, and the image is pulled once.

> **Since Phase 2 (2026-12-12):** the repository has a fourth setting and a second migration, so
> what you see differs from the blocks below in three small ways. `.env` also needs
> `THALAM_AGENT_PASSWORD` (the agent's password; [Lab 02](02-chat-answers.md) section 1), because
> `make db-roles` creates the agent's role too and stops without it. `make migrate` also prints
> `Running upgrade 0001 -> 0002`. And `make db-roles` ends `roles ready: thalam_loader,
> thalam_reader, thalam_agent`. Nothing else here changes: the agent is Lab 02's.

## 1. Settings in `.env`

```bash
cp .env.example .env
```

Open `.env` and set the three passwords, each to a value of your own and each different. Use
letters and digits only: Compose expands `$` in `.env`, and `#` starts a comment. Leave the rest of
the first block as it is:

```
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_DB=thalam
POSTGRES_USER=thalam
POSTGRES_PASSWORD=<your own>
THALAM_LOADER_PASSWORD=<your own>
THALAM_READER_PASSWORD=<your own>
```

- **The three roles:** `POSTGRES_USER` is the owner, who runs the migrations. `thalam_loader`
  loads the files and `thalam_reader` answers questions. Section 3 creates the last two, with the
  passwords you set here.
- **The other lines** in `.env.example` (Jira, ServiceNow, Slack, Foundry) belong to Phase 0 and
  later. Phase 1 never reads them, so leave the placeholders.
- **`127.0.0.1`, not `localhost`:** on Windows `localhost` tries `::1` first and every connection
  waits 5 seconds before falling back.
- **`.env` is git-ignored.** Never paste it, or a value from it, into chat or into this file.

## 2. Postgres — SPEC-002-R1

```bash
make sync
make db-up
```

`make sync` installs exactly what `uv.lock` says and prints no error. `make db-up` pulls the
pgvector image (pinned by digest, the same one CI uses) the first time, starts it, and waits until
Compose reports the `postgres` container `Healthy`.

Check that it listens on your machine only:

```bash
docker ps --filter name=thalam-postgres --format "{{.Names}}  {{.Ports}}"
```

Expected: one line, the name `thalam-postgres-1` and a port mapping that starts with
`127.0.0.1:5432->5432`. If it starts with `0.0.0.0`, stop: R1 has failed and the database is
reachable from your network.

**Evidence (SPEC-002-R1):** run by Claude with Roshan's authorization, 2026-12-04, at `7581954` on Docker Desktop 28.0.4 (Windows 11, Git Bash). `Container thalam-postgres-1  Healthy`; ports `127.0.0.1:5432->5432/tcp`. As expected.

## 3. The schema and the two roles — SPEC-002-R3

```bash
make migrate
make db-roles
```

Expected from `make migrate` (`make` prints each command before it runs it):

```
uv run alembic upgrade head
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, The release graph: seven tables (SPEC-002-R2).
```

Expected from `make db-roles`:

```
uv run python scripts/ops/db_roles.py
roles ready: thalam_loader, thalam_reader
```

Run `make db-roles` after every `make migrate` (a grant only reaches tables that already exist),
and again whenever you change a password in `.env`. It is safe to repeat.

The migration made seven tables, of two kinds. The roles hold each kind to its rule with grants, so
the rule does not depend on anyone's care:

| Kind | Tables | What `thalam_loader` may do | What `thalam_reader` may do |
|---|---|---|---|
| Mirror of a file | `component`, `dependency`, `release_item`, `calendar_window` | make them match the files (a component is retired, never deleted or renamed) | read |
| Written once | `release`, `release_need`, `release_event` | `INSERT` only; never `UPDATE` or `DELETE` | read |

## 4. The reader cannot write — SPEC-002-R3

This logs in as each role for real and tries four writes. Nothing is written, because every one is
refused:

```bash
uv run python - <<'EOF'
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from thalam_shared.db import engine

INSERT = ("INSERT INTO calendar_window (name, kind, starts, ends) "
          "VALUES ('x', 'freeze', '2027-01-01', '2027-01-02')")


def attempt(role, sql, *, read_write=False):
    try:
        with engine(role).begin() as connection:
            if read_write:
                connection.execute(text("SET TRANSACTION READ WRITE"))
            connection.execute(text(sql))
        return "WRITE ALLOWED: stop and report this"
    except DBAPIError as exc:
        return f"refused: {getattr(exc.orig, 'sqlstate', '?')} {type(exc.orig).__name__}"


print("reader INSERT:", attempt("reader", INSERT))
print("reader INSERT after SET TRANSACTION READ WRITE:", attempt("reader", INSERT, read_write=True))
print("loader UPDATE release_event:", attempt("loader", "UPDATE release_event SET kind = kind"))
print("loader DELETE release:", attempt("loader", "DELETE FROM release"))
EOF
```

Expected:

```
reader INSERT: refused: 25006 ReadOnlySqlTransaction
reader INSERT after SET TRANSACTION READ WRITE: refused: 42501 InsufficientPrivilege
loader UPDATE release_event: refused: 42501 InsufficientPrivilege
loader DELETE release: refused: 42501 InsufficientPrivilege
```

What each line says:
- **`25006`:** the reader logs in with `default_transaction_read_only = on`, so Postgres refuses
  its first write before it looks at grants. This is the first layer, and it is only a default.
- **`42501`, insufficient privilege, after the reader asks for a read-write transaction:** a role
  may switch its own default off, so the setting is not the wall. The grant is: the reader holds
  `SELECT` and nothing else. Phase 2's agent inherits this role.
- **The loader's two lines:** the role that writes the files into Postgres still cannot change
  history. A bug in the loader cannot rewrite a release.

If any line says `WRITE ALLOWED`, stop and report it: a grant is wrong.

**Evidence (SPEC-002-R3, SPEC-002-R15):** run by Claude with Roshan's authorization, 2026-12-04, at `7581954` on Docker Desktop 28.0.4 (Windows 11, Git Bash). `roles ready: thalam_loader, thalam_reader`; the reader's INSERT refused with 25006, then 42501 after `SET TRANSACTION READ WRITE`; the loader's UPDATE and DELETE refused with 42501. As expected.

## 5. Load the fixture company — SPEC-002-R4, SPEC-002-R6, SPEC-002-R7

```bash
make load
make load
```

Expected, the first time:

```
uv run python -m thalam_collector load evals/company
loaded: 8 component, 11 dependency, 17 release, 9 release_need, 81 release_event, 14 release_item, 2 calendar_window
```

And the second time, which adds nothing:

```
uv run python -m thalam_collector load evals/company
loaded: nothing new
```

What happened: the loader read the four kinds of file in `evals/company/`: the Backstage catalog
(`catalog/*.yaml`), one release manifest per component (`releases/*.yaml`), two Jira-shaped JSON
files (`jira/`) and `calendar.yaml`. It checked all of them before writing anything, then wrote as
`thalam_loader` in one transaction. The company is 8 services owned by 4 teams, with 17 releases:
9 released, 6 in flight, 1 cancelled and 1 rolled back. The second run adds nothing
because the mirrors already match the files, and release history only gains rows.

### See a refusal: a bad file writes nothing

Make a copy of the company with one broken line: a release that needs a component nobody
catalogued.

```bash
rm -rf /tmp/company-bad && cp -r evals/company /tmp/company-bad
sed 's/catalog-svc: ">=2.5.0"/nope-svc: ">=2.5.0"/' evals/company/releases/cart-api.yaml \
  > /tmp/company-bad/releases/cart-api.yaml
uv run python -m thalam_collector load /tmp/company-bad; echo "exit $?"
```

Expected: the problem names the file and the field, nothing was written, and the exit code is 1:

```
problem: releases/cart-api.yaml: releases[1].needs.nope-svc: no component named 'nope-svc' in the catalog
nothing was written
exit 1
```

History is written once, and the loader checks that too. Delete one event the database already
holds, `cart-api 2.2.0`'s `released` event:

```bash
rm -rf /tmp/company-bad && cp -r evals/company /tmp/company-bad
sed '/released 2026-11-02T11:00:00+05:30/d' evals/company/releases/cart-api.yaml \
  > /tmp/company-bad/releases/cart-api.yaml
uv run python -m thalam_collector load /tmp/company-bad; echo "exit $?"
```

Expected:

```
problem: releases/cart-api.yaml: cart-api 2.2.0: 1 event(s) in the database are missing from the files ('released at 2026-11-02T05:30:00+00:00'); history is written once
nothing was written
exit 1
```

Clean up, and see that the database never changed:

```bash
rm -rf /tmp/company-bad
make load
```

Expected: `loaded: nothing new`.

**Evidence (SPEC-002-R15):** run by Claude with Roshan's authorization, 2026-12-04, at `7581954` on Docker Desktop 28.0.4 (Windows 11, Git Bash). First load (an earlier run that day at `d135eda`, on an empty database): `loaded: 8 component, 11 dependency, 17 release, 9 release_need, 81 release_event, 14 release_item, 2 calendar_window`; second, and again at `7581954`: `loaded: nothing new`. As expected.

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
- **First line:** the release you asked about (`2.3` is read as `2.3.0`), its state and its window.
- **Ship first, in order:** the releases that must be in prod before it, upstream first. Here one:
  `pricing-svc 1.8.0`, still `scoped`, planned for 2026-12-03. `cart-api 2.3.0` needs
  `pricing-svc >=1.8.0` and prod runs `1.7.0`.
- **Already satisfied:** needs that prod meets today, so nothing has to ship for them. Note
  `ledger-svc`: `pricing-svc 1.8.0` needs `>=4.1.0`, and prod already runs `4.2.0`, although a
  newer `ledger-svc` is in flight.
- **Blockers:** needs that nothing can satisfy. None here.
- No model was called. The answer was computed from the rows by plain functions, and it prints
  only names, versions, ranges, states and dates, never a description or a Jira summary.

Now a question with a blocker. Read it from the direct command, because `make` turns any failure
into its own exit 2 and hides the script's exit code:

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

The steps go upstream first, and the blocker line says what is wrong: nobody has a release of
`catalog-svc` that meets `>=3.0.0`. Exit 3 means "answered, with blockers".

The other three questions, each reading the same snapshot:

```bash
make ask Q="upstream cart-api"
make ask Q="downstream ledger-svc"
make ask Q="order"
```

Expected:

```
upstream of cart-api:
  - catalog-svc
  - ledger-svc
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

- **`upstream` and `downstream`** follow `dependsOn` all the way. `downstream` is a component's
  blast radius: what could break if it does.
- **`order`** lists every release still in flight so that each comes after every release it needs,
  and a lower version of a component comes before a higher one.

Two ways to be refused. Both print one plain line and no traceback:

```bash
uv run python -m thalam_shared.ask upstream nope; echo "exit $?"
make ask
```

Expected:

```
no component named 'nope'
exit 2
usage: make ask Q="before cart-api 2.3"
make: *** [Makefile:61: ask] Error 2
```

Exit codes of `ask`: 0 answered; 3 answered with blockers (or the needs form a loop); 2 an unknown
name, bad input or a missing setting; 1 Postgres is not reachable.

**Evidence (SPEC-002-R15):** run by Claude with Roshan's authorization, 2026-12-04, at `7581954` on Docker Desktop 28.0.4 (Windows 11, Git Bash). `before cart-api 2.3`, `before web-shop 5.1` (exit 3), `upstream checkout-svc`, `downstream ledger-svc` and `order` each printed the expected block above, line for line, at `d135eda`; at `7581954` the `before` blocker, exit 3 and `order` were spot-checked and unchanged.

## 7. Stop it

```bash
make db-down
```

The data volume stays, so `make db-up` brings the graph back, with its roles. `make db-down` also
reads `.env` (Compose checks every variable on every command), so keep the file until you are done.
Until you run `make db-down`, Docker starts Postgres again each time it starts. To drop the data as
well, run `docker compose down -v`; then a new start needs sections 3 and 5 again.

## 8. If something fails

- **`set <NAME> in .env (see .env.example)`:** a value from section 1 is missing or empty. Compose
  says `set POSTGRES_PASSWORD in .env` in the same way.
- **`Postgres is not reachable as thalam_reader: run make db-up, make migrate, make db-roles and
  make load`** (from `ask`, exit 1), or the same for `thalam_loader` (from `load`, exit 3): Docker
  is not running, section 2 was skipped, or a password in `.env` changed after section 3. Run
  `make db-roles` again so the roles take the new passwords.
- **`load failed: InsufficientPrivilege, SQLSTATE 42501: run make db-roles`:** `make migrate` ran
  after the roles were made. Run `make db-roles`.
- **`load failed: UndefinedTable, SQLSTATE 42P01: run make migrate first`:** the tables do not
  exist yet.
- **`problem: <file>: <field>: ...` then `nothing was written`:** a company file was edited. Fix
  the file and field named. No more than 50 problems are printed, then `and N more`.
- **`no component named '...'` or `no release ... 9.9.0`:** the name or version you asked about is
  not in the graph (exit 2).
- **Port 5432 already in use:** another Postgres is running. Stop it. Compose publishes the port
  from `compose.yaml`, so changing it means editing both that file and `POSTGRES_PORT`.
- **A warning about an unset variable from Compose:** a `$` in a password. Use letters and digits.
