# Thalam's action policy (SPEC-007-R4, R5; Kaval ADR-0017, adapted).
#
# One file, evaluated by `opa eval` through thalam_shared/policy.py, by the agent when it files a
# proposal and again by the executor before every step. There is no second copy to drift.
#
# input shape:
#   {
#     "step":    "jira.create_version" | "servicenow.create_change" | "servicenow.close_change"
#                | "go.record" | "jira.release_version" | "rollback.recommend"
#                | "jira.publish_notes",
#     "release": {"state": "<lifecycle state>", "in_freeze": true | false},
#     "outcome": "successful" | "successful_issues"   (close_change only)
#     "post_release_check": true | false   (close_change only)
#     "check":   {"call": "go" | "no-go", "verdict": "go" | "no-go", "fresh": true | false}
#                                          (go.record only: what is being recorded, what the
#                                           readiness run said, and whether it was young enough
#                                           when the proposal was filed; SPEC-009)
#     "watch":   {"verdict": "healthy" | "degraded" | "unknown", "fresh": true | false}
#                                          (the three close steps only: the watch run the
#                                           proposal cites; SPEC-011)
#   }
# output: data.thalam.policy.decision, {"class": "ask" | "never", "reason": "<word>"}
#
# There is no `auto`. Everything starts `ask`: a person approves each proposal. A class of action
# earns `auto` only by a later ADR, after a track record (Kaval ADR-0017's "earned autonomy").
#
# The policy fails closed. A step it does not know, or an input it cannot read, is `never`: a
# missing field must never make an action look allowed.

package thalam.policy

import rego.v1

known_steps := {
	"jira.create_version", "servicenow.create_change", "servicenow.close_change",
	"go.record", "jira.release_version", "rollback.recommend", "jira.publish_notes",
}

# Publishing a stored draft's customer notes (SPEC-023). It writes words about a release and
# releases nothing, so a freeze or a final state does not stop it; the executor still re-checks the
# draft's hash and age at write time (R2). It is `ask` like every other step: a person approves it.
publish_steps := {"jira.publish_notes"}

# The steps that close the records of a release that is already out (SPEC-011). A freeze stops
# releasing; it does not stop writing down how a release went (SPEC-011-R9).
close_steps := {"jira.release_version", "servicenow.close_change", "rollback.recommend"}

# The nine lifecycle states (thalam_shared/lifecycle.py): three are final, six are open.
final_states := {"released", "rolled_back", "cancelled"}

open_states := {"planned", "scoped", "ready", "change_approved", "deploying", "verifying"}

# What the policy can read. Each is defined only when its field is present and well formed, so
# `not readable_x` is true for a missing field too. (`not input.x in S` is NOT: with `x` missing
# OPA leaves the whole expression undefined and it does not hold, which would let `{}` through.)
step_known if input.step in known_steps

state_known if input.release.state in (final_states | open_states)

freeze_known if is_boolean(input.release.in_freeze)

# `go.record` also needs a readable `check`; every other step ignores it. Defined only when the
# fields are present and well formed, like the others, so a missing one makes the input unreadable.
check_known if {
	input.check.call in {"go", "no-go"}
	input.check.verdict in {"go", "no-go"}
	is_boolean(input.check.fresh)
}

check_ok if input.step != "go.record"

check_ok if {
	input.step == "go.record"
	check_known
}

watch_known if {
	input.watch.verdict in {"healthy", "degraded", "unknown"}
	is_boolean(input.watch.fresh)
}

outcome_known if input.step != "servicenow.close_change"

outcome_known if input.outcome in {"successful", "successful_issues"}

watch_ok if not input.step in close_steps

watch_ok if {
	input.step in close_steps
	watch_known
	outcome_known
}

# What says a release went well: only these need a healthy and recent watch.
says_successful if input.step == "jira.release_version"

says_successful if {
	input.step == "servicenow.close_change"
	input.outcome == "successful"
}

says_issues if input.step == "rollback.recommend"

says_issues if {
	input.step == "servicenow.close_change"
	input.outcome == "successful_issues"
}

readable if {
	step_known
	watch_ok
	state_known
	freeze_known
	check_ok
}

# A "no-go" only records that a release is not ready, which harms nothing, so a freeze or a final
# state does not stop it. A "go" gets no such exemption.
no_go if {
	input.step == "go.record"
	input.check.call == "no-go"
}

# The first rule that holds names the reason, so a refusal always says one thing.
never_reason := "unknown" if {
	not readable
} else := "check_blocking" if {
	input.step == "go.record"
	input.check.call == "go"
	input.check.verdict != "go"
} else := "check_stale" if {
	input.step == "go.record"
	input.check.call == "go"
	input.check.fresh == false
} else := "freeze" if {
	not no_go
	not input.step in close_steps
	not input.step in publish_steps
	input.release.in_freeze == true
} else := "state_final" if {
	not no_go
	not input.step in publish_steps
	input.release.state in final_states
} else := "no_post_release_check" if {
	input.step == "servicenow.close_change"
	input.outcome == "successful"
	not input.post_release_check == true
} else := "not_verifying" if {
	input.step in close_steps
	input.release.state != "verifying"
} else := "watch_not_healthy" if {
	says_successful
	input.watch.verdict != "healthy"
} else := "watch_stale" if {
	says_successful
	input.watch.fresh == false
} else := "watch_not_degraded" if {
	says_issues
	input.watch.verdict != "degraded"
}

default decision := {"class": "never", "reason": "unknown"}

decision := {"class": "never", "reason": never_reason}

# `ask` needs the positive facts as well as the absence of a reason: two independent conditions
# must agree before anything is allowed.
decision := {"class": "ask", "reason": ""} if {
	readable
	not never_reason
}
