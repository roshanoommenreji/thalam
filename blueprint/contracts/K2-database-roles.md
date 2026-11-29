# K2: database roles and grants

> **Live: frozen from day one.** Approved at G-truth (PR #26). Provider: C02 `release-store`. Source:
> `scripts/ops/db-roles.sql` run as the owner by `scripts/ops/db_roles.py` (`make db-roles`, and
> CI's "database roles" step) after every `make migrate`. Confidence: high (read from the script
> and `test_db_roles.py`; not run here). This is the pilot's rule 3 ("the agent never gets write
> access") pushed down into Postgres, so it is security-relevant: any change is high risk.

| Role | Login | Grants |
|---|---|---|
| owner (`POSTGRES_USER`) | yes | everything; used only by Alembic and `db_roles.py` |
| `thalam_reader` | yes, `default_transaction_read_only = on` | `SELECT` on every table in `public`; nothing else; no temp tables |
| `thalam_loader` | yes | see below |

`thalam_loader`, exactly:
- `component`: `SELECT`, `INSERT`, and `UPDATE (owner, type, lifecycle, description, retired_at)`. No
  `DELETE`, and no `UPDATE` of `name`.
- `dependency`: `SELECT`, `INSERT`, `DELETE`.
- `release_item`, `calendar_window`: `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
- `release`, `release_need`, `release_event`: `SELECT`, `INSERT` only.
- `USAGE` on all sequences in `public`.

## Rules that hold

1. Neither role is superuser or holds `CREATEROLE`, `CREATEDB`, `BYPASSRLS`, `REPLICATION`, and
   neither is a member of any role; the script raises if that is ever so.
2. `PUBLIC` loses `CONNECT` and `TEMPORARY` on the database; only the two roles (and the owner) get `CONNECT`.
3. Passwords come from `THALAM_LOADER_PASSWORD` and `THALAM_READER_PASSWORD` (K3). The plaintext never
   leaves `db_roles.py`: a SCRAM-SHA-256 verifier is computed client-side and passed as a
   transaction-local setting. No statement text or password reaches an error or the server log.
4. The script is safe to repeat and takes an advisory lock (`hashtext('thalam.db_roles')`).
5. Exit codes of `db_roles.py`: 0 ready; 1 Postgres unreachable or a database error (one plain line,
   class and SQLSTATE, no traceback); 2 a password setting is missing.
6. A new table needs an explicit grant decision: `test_every_table_gets_a_grant_decision` fails otherwise.

## Change rule

Widening any grant, adding a role, or changing the verifier handling needs an ACR and Roshan's
review: it is the only thing that stops a bug in the loader from rewriting release history.
