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
	}
}

test_a_close_with_the_check_done_is_ask if {
	policy.decision.class == "ask" with input as {
		"step": "servicenow.close_change",
		"release": {"state": "verifying", "in_freeze": false},
		"outcome": "successful",
		"post_release_check": true,
	}
}

test_a_missing_check_field_is_not_a_check if {
	policy.decision.reason == "no_post_release_check" with input as {
		"step": "servicenow.close_change",
		"release": {"state": "verifying", "in_freeze": false},
		"outcome": "successful",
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
	d.reason in {"unknown", "freeze", "state_final", "no_post_release_check"}
}

test_every_answer_is_well_formed if {
	every i in sweep {
		d := policy.decision with input as i
		well_formed(d)
	}
}
