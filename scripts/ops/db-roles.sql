-- Thalam's application roles (SPEC-002-R3, SPEC-003-R10, SPEC-007-R2): Kaval's split, one layer down
-- (CLAUDE.md rule 3).
-- covers: SPEC-002-R3, SPEC-003-R10, SPEC-007-R2
--
-- thalam_reader  SELECT only, and read-only at login. `make ask` uses it, so it gets no side
--                doors: no temp tables, no writes of any kind.
-- thalam_loader  writes the mirror tables, and may only INSERT into the written-once ones, so the
--                code that loads history cannot change it (thalam_shared/models.py: two kinds).
-- thalam_agent   the chat agent (`make chat`): reads the graph, keeps its own conversation
--                checkpoints, and may only append to the audit trail. It never writes the graph.
--                It may also file a proposal (INSERT) and read proposals back: that is the whole
--                of what it can ask for, and it can neither decide nor act (CLAUDE.md rule 3).
-- thalam_approver  `make proposals` / `make decide`: reads proposals and what happened to them,
--                and appends one decision. A person's terminal, never the agent's process.
-- thalam_executor  `make executor`: the only role whose process holds write tokens to Jira and
--                ServiceNow. Reads the chain, appends what it did (execution) and the result
--                (outcome), and reads the graph to ask the policy again. It cannot file a
--                proposal or decide one.
--
-- Plain SQL, run as the owner by scripts/ops/db_roles.py after every `make migrate` (a GRANT on
-- ALL TABLES reaches only the tables that exist). Safe to repeat: passwords and grants are set
-- again, and an advisory lock queues two concurrent runs instead of letting them collide.
--
-- No password reaches the server or its log. The runner computes each role's SCRAM-SHA-256
-- verifier on the client and hands it over as a transaction setting (a bound parameter); only the
-- verifier is ever in a statement. A failing EXECUTE would put its statement text in the error
-- CONTEXT, so each one is wrapped and re-raised with the statement text left out. Kaval learned
-- the other halves: psql's :'var' does not reach inside DO $$ (KAV-56), and a bare SELECT of a
-- password prints it (KAV-125).

SELECT pg_advisory_xact_lock(hashtext('thalam.db_roles'));

DO $$
DECLARE
  who text;
BEGIN
  FOREACH who IN ARRAY ARRAY['loader', 'reader', 'agent', 'approver', 'executor', 'checker',
                            'noter', 'watcher', 'purger'] LOOP
    BEGIN
      IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'thalam_' || who) THEN
        EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', 'thalam_' || who,
                       current_setting('thalam.' || who || '_verifier'));
      ELSE
        EXECUTE format('ALTER ROLE %I LOGIN PASSWORD %L', 'thalam_' || who,
                       current_setting('thalam.' || who || '_verifier'));
      END IF;
    EXCEPTION WHEN query_canceled OR OTHERS THEN
      RAISE EXCEPTION USING ERRCODE = SQLSTATE, MESSAGE = 'thalam_' || who || ': ' || SQLERRM;
    END;
  END LOOP;

  -- The ALTER branch never resets these, and on a managed server it could not: refuse instead.
  IF EXISTS (SELECT FROM pg_roles
             WHERE rolname IN ('thalam_loader', 'thalam_reader', 'thalam_agent', 'thalam_approver',
                                 'thalam_executor', 'thalam_checker', 'thalam_noter',
                                 'thalam_watcher', 'thalam_purger')
               AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls OR rolreplication))
     OR EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
                WHERE r.rolname IN ('thalam_loader', 'thalam_reader', 'thalam_agent',
                                    'thalam_approver', 'thalam_executor',
                                    'thalam_checker', 'thalam_noter',
                                 'thalam_watcher', 'thalam_purger')) THEN
    RAISE EXCEPTION 'an application role holds a privilege or membership it must not';
  END IF;
END $$;

ALTER ROLE thalam_reader SET default_transaction_read_only = on;

-- PUBLIC may connect and make temp tables by default; keep both to the application roles (and the
-- owner).
DO $$
BEGIN
  EXECUTE format('REVOKE CONNECT, TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO thalam_loader, thalam_reader, thalam_agent,
                 thalam_approver, thalam_executor, thalam_checker, thalam_noter,
  thalam_watcher, thalam_purger',
                 current_database());
END $$;

GRANT USAGE ON SCHEMA public TO thalam_loader, thalam_reader, thalam_agent, thalam_approver,
  thalam_executor, thalam_checker, thalam_noter,
  thalam_watcher, thalam_purger;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM thalam_loader, thalam_reader, thalam_agent,
  thalam_approver, thalam_executor, thalam_checker, thalam_noter,
  thalam_watcher, thalam_purger;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM thalam_loader, thalam_reader, thalam_agent,
  thalam_approver, thalam_executor, thalam_checker, thalam_noter,
  thalam_watcher, thalam_purger;

GRANT SELECT ON ALL TABLES IN SCHEMA public TO thalam_reader;

-- Mirrors: made to match the files. A component is retired, never deleted, and never renamed (its
-- name is its identity: renaming two would move a release to another component), so no DELETE and
-- no UPDATE of name.
GRANT SELECT, INSERT ON component TO thalam_loader;
GRANT UPDATE (owner, type, lifecycle, description, retired_at) ON component TO thalam_loader;
GRANT SELECT, INSERT, DELETE ON dependency TO thalam_loader;
GRANT SELECT, INSERT, UPDATE, DELETE ON release_item, calendar_window TO thalam_loader;
-- Written once: INSERT, never UPDATE or DELETE.
GRANT SELECT, INSERT ON release, release_need, release_event TO thalam_loader;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO thalam_loader;
-- The loader never writes the audit trail or the model calls, so it may not draw their numbers either.
REVOKE ALL ON SEQUENCE audit_event_id_seq FROM thalam_loader;
REVOKE ALL ON SEQUENCE model_call_id_seq FROM thalam_loader;
REVOKE ALL ON SEQUENCE proposal_id_seq, decision_id_seq, execution_id_seq, outcome_id_seq,
  approval_notice_id_seq, check_run_id_seq, check_result_id_seq,
  release_evidence_id_seq, release_notes_id_seq, release_note_line_id_seq,
  release_note_cite_id_seq, release_fact_id_seq, deployment_id_seq, watch_run_id_seq,
  watch_signal_id_seq FROM thalam_loader;

-- The chat agent (SPEC-003-R10): reads the graph, keeps its own checkpoints, appends audit rows.
-- It may not read audit rows back, and may create nothing. Its INSERT needs no sequence grant: an
-- identity column is filled on the strength of INSERT alone.
GRANT SELECT ON component, dependency, release, release_need, release_event, release_item,
  calendar_window TO thalam_agent;
GRANT INSERT ON audit_event TO thalam_agent;
-- SPEC-004-R1: it appends model calls and reads them back, because the monthly cost cap is a sum
-- over them. The rows hold numbers and names only. Its INSERT needs no sequence grant either.
GRANT INSERT, SELECT ON model_call TO thalam_agent;
GRANT USAGE ON SCHEMA agent TO thalam_agent;
REVOKE ALL ON ALL TABLES IN SCHEMA agent FROM thalam_agent;
-- No DELETE: LangGraph's own delete_thread would need it, and this agent never calls it.
GRANT SELECT, INSERT, UPDATE ON agent.checkpoints, agent.checkpoint_blobs, agent.checkpoint_writes
  TO thalam_agent;
ALTER ROLE thalam_agent SET search_path = agent, public;

-- The proposal chain (SPEC-007-R2). Append-only: no role below holds UPDATE or DELETE on any of
-- the four, so a recorded decision or outcome cannot be changed afterwards. No sequence grants:
-- an identity column is filled on the strength of INSERT alone.
GRANT SELECT, INSERT ON proposal TO thalam_agent;
GRANT SELECT ON proposal, outcome TO thalam_approver;
GRANT SELECT, INSERT ON decision TO thalam_approver;
-- SPEC-008-R2: the approver remembers what it has said in Slack (append-only, one row per kind per
-- proposal) and reads executions. The agent reads outcomes, and nothing else new, so the chat that
-- asked can be told what happened; it still cannot see who decided or why.
GRANT SELECT, INSERT ON approval_notice TO thalam_approver;
GRANT SELECT ON execution TO thalam_approver;
-- A refused click (someone off the allow-list, or the filer under four-eyes) leaves a row here, as
-- the agent's chat turns do: INSERT only, so the approver cannot read the trail back (SPEC-008-R3).
GRANT INSERT ON audit_event TO thalam_approver;
GRANT SELECT ON outcome TO thalam_agent;
GRANT SELECT ON proposal, decision TO thalam_executor;
-- It re-asks the policy before every step, against the graph as it is then (SPEC-007-R5).
GRANT SELECT ON component, dependency, release, release_need, release_event, release_item,
  calendar_window TO thalam_executor;
GRANT SELECT, INSERT ON execution, outcome TO thalam_executor;
-- It re-reads the notes draft a publish was approved for, at the moment of writing (SPEC-023-R2).
GRANT SELECT ON release_notes, release_note_line TO thalam_executor;

-- The readiness gate (SPEC-009-R2). Three more append-only tables, no UPDATE or DELETE for anyone.
-- The checker reads the graph and the evidence and appends its own runs and results, and nothing
-- else: it cannot read a proposal, a decision or the audit trail. The evidence is seeded by the
-- loader until a real adapter replaces it. The agent, approver and executor read the runs (the chat
-- answers from them, the card and the policy input cite them) and cannot write them.
GRANT SELECT, INSERT ON release_evidence TO thalam_loader;
GRANT SELECT ON component, dependency, release, release_need, release_event, release_item,
  calendar_window, release_evidence TO thalam_checker;
GRANT SELECT, INSERT ON check_run, check_result TO thalam_checker;
GRANT SELECT ON check_run, check_result TO thalam_agent;
GRANT SELECT ON check_run TO thalam_approver, thalam_executor;
GRANT SELECT ON check_result TO thalam_approver;  -- the go card counts blocking failures

-- Release notes and the calendar (SPEC-010-R9). Four more append-only tables, no UPDATE or DELETE.
-- The noter reads the graph, the PR facts and the readiness runs, and appends its own drafts and
-- nothing else. The loader seeds the PR facts until a real adapter replaces them. The agent reads
-- the drafts (the chat answers from them) and cannot write them.
GRANT SELECT, INSERT ON release_fact TO thalam_loader;
GRANT SELECT ON component, dependency, release, release_need, release_event, release_item,
  calendar_window, release_fact, check_run, check_result TO thalam_noter;
GRANT SELECT, INSERT ON release_notes, release_note_line, release_note_cite TO thalam_noter;
GRANT SELECT ON release_notes, release_note_line, release_note_cite TO thalam_agent;

-- The post-release watch (SPEC-011-R12). Three more append-only tables, no UPDATE or DELETE.
-- `make deploy` stands in for a pipeline and records the deployment as the loader, so the watcher
-- cannot change a release's state. The watcher reads the graph and the deployments, appends its
-- runs and files a proposal; it cannot decide or execute. The executor writes the one state event
-- that follows an approved healthy close.
GRANT SELECT, INSERT ON deployment TO thalam_loader;
GRANT SELECT ON component, dependency, release, release_need, release_event, release_item,
  calendar_window, deployment, outcome TO thalam_watcher;
GRANT SELECT, INSERT ON watch_run, watch_signal, proposal TO thalam_watcher;
GRANT SELECT ON deployment, watch_run, watch_signal TO thalam_agent;
GRANT SELECT ON watch_run, watch_signal TO thalam_approver;
GRANT SELECT ON watch_run TO thalam_executor;
GRANT INSERT ON release_event TO thalam_executor;
-- release_event's id is a serial, not an identity column, so this one INSERT needs its counter.
GRANT USAGE ON SEQUENCE release_event_id_seq TO thalam_executor;

-- Alerts on the app and data retention (SPEC-019). The approver's alert loop reads five columns of the
-- audit trail (when, kind, outcome, verdict, how long): never the question, the actor or the thread, so a
-- person's words cannot reach Slack from here. It keeps its own state in alert_state.
GRANT SELECT (at, lookup, outcome, verdict, ms) ON audit_event TO thalam_approver;
GRANT SELECT, INSERT, UPDATE ON alert_state TO thalam_approver;
-- The purge job (`make retention`) is the only role that may delete, and only from the named tables.
-- It may replace the question text and delete old rows; it may not read a proposal's reason or a
-- decision's words, and it cannot insert or update anything but the audit question (R7).
GRANT SELECT (at, actor, thread, question), UPDATE (question), DELETE ON audit_event
  TO thalam_purger;
GRANT INSERT ON audit_event TO thalam_purger;  -- the one row of counts a purge leaves
GRANT SELECT (id, at), DELETE ON proposal TO thalam_purger;
GRANT SELECT (proposal_id), DELETE ON decision, execution, outcome, approval_notice
  TO thalam_purger;
GRANT USAGE ON SCHEMA agent TO thalam_purger;
GRANT SELECT (thread_id), DELETE ON agent.checkpoints, agent.checkpoint_blobs,
  agent.checkpoint_writes TO thalam_purger;
