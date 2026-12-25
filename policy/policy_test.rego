# Tests for policy.rego (SPEC-007-R4). Run by `opa test policy/ -v` (make policy-test, and CI).
# covers: SPEC-007-R4
package thalam.policy_test

import rego.v1

import data.thalam.policy

ready := {"state": "ready", "in_freeze": false}

create_inputs := [
	{"step": "jira.create_version", "release": ready},
	{"step": "servicenow.create_change", "release": ready},
]

test_every_create_step_is_ask_for_an_open_release_outside_a_window if {
	every i in create_inputs {
		policy.decision == {"class": "ask", "reason": ""} with input as i
	}
}

test_every_open_state_is_ask if {
	every state in policy.open_states {
		policy.decision.class == "ask" with input as {
			"step": "jira.create_version",
			"release": {"state": state, "in_freeze": false},
		}
	}
}

test_a_release_inside_a_freeze_or_blackout_is_never if {
	every step in {"jira.create_version", "servicenow.create_change"} {
		policy.decision == {"class": "never", "reason": "freeze"} with input as {
			"step": step,
			"release": {"state": "ready", "in_freeze": true},
		}
	}
}

test_a_final_release_is_never if {
	every state in {"released", "rolled_back", "cancelled"} {
		policy.decision == {"class": "never", "reason": "state_final"} with input as {
			"step": "servicenow.create_change",
			"release": {"state": state, "in_freeze": false},
		}
	}
}

test_a_freeze_is_named_before_a_final_state if {
	policy.decision.reason == "freeze" with input as {
		"step": "jira.create_version",
		"release": {"state": "released", "in_freeze": true},
	}
}

test_a_successful_close_without_a_post_release_check_is_never if {
	policy.decision == {"class": "never", "reason": "no_post_release_check"} with input as {
		"step": "servicenow.close_change",
		"release": {"state": "verifying", "in_freeze": false},
		"outcome": "successful",
		"post_release_check": false,
		"watch": {"verdict": "healthy", "fresh": true},
	}
}

test_a_close_with_the_check_done_is_ask if {
	policy.decision.class == "ask" with input as {
		"step": "servicenow.close_change",
		"release": {"state": "verifying", "in_freeze": false},
		"outcome": "successful",
		"post_release_check": true,
		"watch": {"verdict": "healthy", "fresh": true},
	}
}

test_a_missing_check_field_is_not_a_check if {
	policy.decision.reason == "no_post_release_check" with input as {
		"step": "servicenow.close_change",
		"release": {"state": "verifying", "in_freeze": false},
		"outcome": "successful",
		"watch": {"verdict": "healthy", "fresh": true},
	}
}

# Fail closed: an input the policy cannot read must never look allowed.
unreadable := [
	{},
	{"step": "jira.create_version"},
	{"release": ready},
	{"step": "jira.delete_version", "release": ready},
	{"step": "slack.post", "release": ready},
	{"step": "jira.create_version", "release": {"state": "ready"}},
	{"step": "jira.create_version", "release": {"in_freeze": false}},
	{"step": "jira.create_version", "release": {"state": "ready", "in_freeze": "no"}},
	{"step": "jira.create_version", "release": {"state": "teleported", "in_freeze": false}},
	{"step": 7, "release": ready},
]

test_an_unreadable_input_is_never_unknown if {
	every i in unreadable {
		policy.decision == {"class": "never", "reason": "unknown"} with input as i
	}
}

# No input produces `auto`, or anything that is not ask or never.
sweep := [
	{"step": step, "release": {"state": state, "in_freeze": freeze}, "outcome": outcome,
		"post_release_check": check}
	|
	some step in ["jira.create_version", "servicenow.create_change", "servicenow.close_change", "x"]
	some state in ["planned", "ready", "verifying", "released", "cancelled", "bogus"]
	some freeze in [true, false]
	some outcome in ["successful", "failed"]
	some check in [true, false]
]

test_no_input_ever_produces_auto if {
	count(sweep) == 4 * 6 * 2 * 2 * 2
	every i in sweep {
		d := policy.decision with input as i
		d.class in {"ask", "never"}
	}
}

# An `ask` carries no reason; a `never` always carries one word from this short vocabulary.
well_formed(d) if {
	d.class == "ask"
	d.reason == ""
}

well_formed(d) if {
	d.class == "never"
	d.reason in {
		"unknown", "freeze", "state_final", "no_post_release_check",
		"check_blocking", "check_stale",
		"not_verifying", "watch_not_healthy", "watch_not_degraded", "watch_stale",
	}
}

# The same sweep for `go.record`: every call, verdict and freshness, readable or not.
go_sweep := [
	{"step": "go.record", "release": {"state": state, "in_freeze": freeze},
		"check": {"call": call, "verdict": verdict, "fresh": fresh}}
	|
	some state in ["ready", "released", "bogus"]
	some freeze in [true, false]
	some call in ["go", "no-go", "maybe"]
	some verdict in ["go", "no-go"]
	some fresh in [true, false]
]

test_a_go_is_never_ask_on_a_failing_or_stale_run_for_every_input if {
	count(go_sweep) == 3 * 2 * 3 * 2 * 2
	every i in go_sweep {
		d := policy.decision with input as i
		not bad_go_allowed(d, i)
	}
}

# What must never be allowed: a go on a run that said no-go, or on a stale one.
bad_go_allowed(d, i) if {
	d.class == "ask"
	i.check.call == "go"
	i.check.verdict != "go"
}

bad_go_allowed(d, i) if {
	d.class == "ask"
	i.check.call == "go"
	i.check.fresh == false
}

test_every_go_answer_is_well_formed if {
	every i in go_sweep {
		d := policy.decision with input as i
		d.class in {"ask", "never"}
		well_formed(d)
	}
}

test_every_answer_is_well_formed if {
	every i in sweep {
		d := policy.decision with input as i
		well_formed(d)
	}
}

# SPEC-009-R9: the step `go.record` and the readiness run it cites.
# covers: SPEC-009-R9

clean_go := {"call": "go", "verdict": "go", "fresh": true}

go_input(check) := {"step": "go.record", "release": ready, "check": check}

test_a_go_on_a_clean_fresh_run_is_ask if {
	policy.decision == {"class": "ask", "reason": ""} with input as go_input(clean_go)
}

test_a_go_on_a_run_with_a_blocking_failure_is_never if {
	policy.decision == {"class": "never", "reason": "check_blocking"} with input as go_input({
		"call": "go",
		"verdict": "no-go",
		"fresh": true,
	})
}

test_a_go_on_a_stale_run_is_never if {
	policy.decision == {"class": "never", "reason": "check_stale"} with input as go_input({
		"call": "go",
		"verdict": "go",
		"fresh": false,
	})
}

test_a_blocking_failure_is_named_before_staleness if {
	policy.decision.reason == "check_blocking" with input as go_input({
		"call": "go",
		"verdict": "no-go",
		"fresh": false,
	})
}

test_a_no_go_is_ask_even_on_a_stale_or_failing_run if {
	every check in [
		{"call": "no-go", "verdict": "no-go", "fresh": true},
		{"call": "no-go", "verdict": "go", "fresh": true},
		{"call": "no-go", "verdict": "no-go", "fresh": false},
	] {
		policy.decision == {"class": "ask", "reason": ""} with input as go_input(check)
	}
}

test_a_no_go_is_ask_inside_a_freeze_or_for_a_final_release if {
	policy.decision == {"class": "ask", "reason": ""} with input as {
		"step": "go.record",
		"release": {"state": "ready", "in_freeze": true},
		"check": {"call": "no-go", "verdict": "no-go", "fresh": true},
	}
	policy.decision == {"class": "ask", "reason": ""} with input as {
		"step": "go.record",
		"release": {"state": "released", "in_freeze": false},
		"check": {"call": "no-go", "verdict": "no-go", "fresh": true},
	}
}

test_a_go_inside_a_freeze_or_for_a_final_release_is_still_never if {
	policy.decision == {"class": "never", "reason": "freeze"} with input as {
		"step": "go.record",
		"release": {"state": "ready", "in_freeze": true},
		"check": clean_go,
	}
	policy.decision == {"class": "never", "reason": "state_final"} with input as {
		"step": "go.record",
		"release": {"state": "released", "in_freeze": false},
		"check": clean_go,
	}
}

test_a_go_step_without_a_readable_check_is_never_unknown if {
	every bad in [
		{},
		{"call": "go"},
		{"call": "maybe", "verdict": "go", "fresh": true},
		{"call": "go", "verdict": "perhaps", "fresh": true},
		{"call": "go", "verdict": "go", "fresh": "yes"},
		{"call": "go", "verdict": "go"},
	] {
		policy.decision == {"class": "never", "reason": "unknown"} with input as go_input(bad)
	}
	policy.decision == {"class": "never", "reason": "unknown"} with input as {
		"step": "go.record",
		"release": ready,
	}
}

test_the_other_steps_ignore_a_check_entirely if {
	policy.decision == {"class": "ask", "reason": ""} with input as {
		"step": "jira.create_version",
		"release": ready,
		"check": {"call": "go", "verdict": "no-go", "fresh": false},
	}
}

# SPEC-011-R8, R9: closing a release rests on a watch run, and a freeze does not stop it.
# covers: SPEC-011-R8
# covers: SPEC-011-R9

healthy := {"verdict": "healthy", "fresh": true}

degraded := {"verdict": "degraded", "fresh": true}

verifying := {"state": "verifying", "in_freeze": false}

close(step, outcome, watch, release) := {
	"step": step,
	"release": release,
	"outcome": outcome,
	"post_release_check": healthy_and_fresh(watch),
	"watch": watch,
}

healthy_and_fresh(watch) := true if {
	watch == healthy
} else := false

good_closes := [
	{"step": "jira.release_version", "outcome": "successful", "watch": healthy},
	{"step": "servicenow.close_change", "outcome": "successful", "watch": healthy},
	{"step": "servicenow.close_change", "outcome": "successful_issues", "watch": degraded},
	{"step": "rollback.recommend", "outcome": "successful_issues", "watch": degraded},
]

test_each_close_step_is_ask_on_the_watch_it_needs_even_in_a_freeze if {
	every c in good_closes {
		every freeze in [true, false] {
			release := {"state": "verifying", "in_freeze": freeze}
			policy.decision == {"class": "ask", "reason": ""} with input as close(c.step, c.outcome, c.watch, release)
		}
	}
}

test_a_successful_close_on_anything_but_a_healthy_watch_is_never if {
	every verdict in ["degraded", "unknown"] {
		policy.decision.reason == "watch_not_healthy" with input as {
			"step": "jira.release_version",
			"release": verifying,
			"watch": {"verdict": verdict, "fresh": true},
		}
		policy.decision.class == "never" with input as close(
			"servicenow.close_change", "successful",
			{"verdict": verdict, "fresh": true}, verifying,
		)
	}
}

test_a_successful_close_on_a_stale_watch_is_never if {
	stale := {"verdict": "healthy", "fresh": false}
	policy.decision == {"class": "never", "reason": "watch_stale"} with input as {
		"step": "jira.release_version",
		"release": verifying,
		"watch": stale,
	}
	policy.decision.class == "never" with input as close("servicenow.close_change", "successful", stale, verifying)
}

test_closing_with_issues_needs_a_degraded_watch if {
	every step in ["servicenow.close_change", "rollback.recommend"] {
		policy.decision == {"class": "never", "reason": "watch_not_degraded"} with input as close(step, "successful_issues", healthy, verifying)
	}
}

test_only_a_verifying_release_can_be_closed if {
	every state in policy.open_states - {"verifying"} {
		release := {"state": state, "in_freeze": false}
		every c in good_closes {
			policy.decision == {"class": "never", "reason": "not_verifying"} with input as close(c.step, c.outcome, c.watch, release)
		}
	}
}

test_a_close_step_without_a_readable_watch_or_outcome_is_never_unknown if {
	every bad in [
		{"step": "jira.release_version", "release": verifying},
		{"step": "rollback.recommend", "release": verifying, "watch": {"verdict": "degraded"}},
		{"step": "jira.release_version", "release": verifying, "watch": {"verdict": "ok", "fresh": true}},
		{"step": "servicenow.close_change", "release": verifying, "watch": healthy},
		{"step": "servicenow.close_change", "release": verifying, "watch": healthy, "outcome": "fine"},
	] {
		policy.decision == {"class": "never", "reason": "unknown"} with input as bad
	}
}

test_the_freeze_exemption_is_only_for_the_close_steps if {
	every step in ["jira.create_version", "servicenow.create_change"] {
		policy.decision.reason == "freeze" with input as {
			"step": step,
			"release": {"state": "verifying", "in_freeze": true},
			"watch": healthy,
		}
	}
}

test_publishing_notes_is_ask_even_in_a_freeze_or_for_a_released_release if {
	every state in ["planned", "verifying", "released"] {
		policy.decision == {"class": "ask", "reason": ""} with input as {
			"step": "jira.publish_notes",
			"release": {"state": state, "in_freeze": true},
		}
	}
}

test_publishing_notes_with_an_unreadable_release_is_never_unknown if {
	policy.decision == {"class": "never", "reason": "unknown"} with input as {"step": "jira.publish_notes"}
	policy.decision == {"class": "never", "reason": "unknown"} with input as {
		"step": "jira.publish_notes",
		"release": {"state": "nonsense", "in_freeze": false},
	}
}
