# Characterisation tests: what pins today's behaviour, per live contract

> Melam WP-20, step 6. "Exists" means a test in `origin/main` 2829a63 that I read; CI is green on
> that commit (`gh run list`: `ci` success), but I did **not** run pytest here (no `uv sync` in the
> worktree, to keep it read-only). "Add" means a new test that should be the first work package
> before anything touches that contract. Rule from the method: characterisation tests come before
> any change, so the adds below come first in the delta plan once G-truth passes.

| Contract | Test that pins it today | Exists? | Gap, and the test to add first |
|---|---|---|---|
| K1 release-graph schema | `services/shared/tests/test_migrations.py`: `test_the_eight_tables_and_nothing_else`, `test_the_models_and_the_migrations_agree`, `test_the_check_constraints_and_the_models_agree`, `test_every_migration_can_be_reversed`; CI's `alembic check` and downgrade/upgrade steps | yes (needs Postgres; fails in CI, skips locally) | The CHECKs are compared as text, never exercised. Add `test_release_event_shape_check_accepts_and_refuses_rows` (a planned event without a window, a replan with a state, a window that ends early) and `test_release_version_check_refuses_two_part_versions`. |
| K2 database roles | `services/shared/tests/test_db_roles.py`: reader reads and writes none; loader cannot change history; loader appends an event; loader keeps mirrors but never deletes a component; the script can run twice; every table gets a grant decision; no password in an error; each role can log in | yes (needs Postgres) | Add `test_public_has_no_connect_or_temp_and_roles_hold_no_membership` for the `REVOKE ... FROM PUBLIC` and membership guard; add an exact grant listing test (`information_schema.role_table_grants` compared to the K2 table) so a widened grant fails by name. |
| K3 settings by name | `services/shared/tests/test_env.py` (7 tests: environment wins, `.env` per name, quotes and comments, missing names itself, BOM, empty counts as missing) | yes | Add `test_every_setting_the_code_reads_is_in_env_example`: scan `setting("...")` and `env.get` calls and compare to `.env.example`. Today a new name can ship without a placeholder. |
| K4 life cycle | none directly. Reached through `test_releases.py` (event rules), `test_graph.py` (`NOT_IN_FLIGHT`), `test_migrations.py` (state list equals the CHECK) | **no** | Add `services/shared/tests/test_lifecycle.py::test_allowed_moves_for_every_pair_of_states` (all 9 by 9 plus `None`), `test_current_takes_the_latest_state_and_window_in_any_order`, `test_current_without_a_planned_event_raises`. Small and fast, and it pins the one table both the schema and the collector depend on. |
| K5 catalog files | `services/collector/tests/test_catalog.py` (26 tests), `test_files.py` (15), `test_text.py` (10) | yes | None blocking. Add one golden test over the real fixture catalog when `evals/company/` exists (WP-03 does it). |
| K6 company files | `services/collector/tests/test_releases.py` (47 tests: valid company, replan, strict fields, ranges, Jira joins, calendar, caps, hostile input, cause summaries) | yes | The fixture itself is absent, so no test runs the whole real company: `test_fixture_company.py` (WP-03, SPEC-002-R13). |
| K7 collector API | none for the public names. The tests import them, so a rename fails by accident | partial | Add `test_the_collector_public_names` asserting `read_company`, `read_catalog`, `to_graph`, `Problem`, `LoadError`, `flatten`, `shown` import and their signatures. Only if Roshan freezes K7. |
| K8 graph API | `services/shared/tests/test_graph.py` (30 tests: transitive queries, prod version, the gate, chains, blockers, retired components, loops, ordering, versions and ranges, `make_graph` refusals) | yes | PR 25 (merged during discovery) added the lower-version-first tests; re-read them against K8 rule 4. Add one gate test on the real fixture (WP-03). |
| K9 make targets | none. `test_compose.py` covers the compose file only | **no** | Add `scripts/dev/test_makefile_targets.py::test_phony_targets_match_the_documented_list` (parse `.PHONY` lines and `##` help text against K9's table) and `test_no_target_sources_dotenv`. |
| K10 repo gates | `scripts/dev/test_check_commits.py`, `test_spec_coverage.py` (641 lines), `scripts/dev/test_budget_wiring.py` | yes for the scripts | Add `test_required_checks_in_the_ruleset_are_jobs_in_the_workflows`: the five names in `.github/rulesets/main.json` must be job names in `ci.yml` and `codeql.yml`. Today a rename silently un-requires a check. |
| K11 Azure guardrails | `infra/modules/azure-guardrails/tests/test_azure_policy.py`, `test_brake_runbook.py`; `scripts/ops/test_foundry_park.py`, `test_azure_sweep.py`, `test_tf.py`; `scripts/dev/test_budget_wiring.py` | yes (offline; live proof is Lab 00) | Nothing validates the HCL. Add a CI step `terraform fmt -check` and `terraform validate` with no backend, or record in K11 that it stays manual. Add a `guardrails.json` shape test so a missing key fails before Terraform does. |

## Order of work

1. K4 life-cycle test (smallest, widest dependence).
2. K1 CHECK behaviour tests and K2 exact-grant test (both need Postgres, so they run in CI's `test` job).
3. K3, K9 and K10 name-list tests (stdlib, fast, catch the silent-rename class of bug).
4. K7 only if frozen. K8 and K6 are covered by the delta plan's own WPs.

These are new tests only: no source file changes, so they can be written in one WP before WP-02 and do not
conflict with it, except that they all live under `services/` and `scripts/dev/`, which no other delta WP owns.
