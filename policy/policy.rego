# Thalam's action policy (SPEC-007-R4, R5; Kaval ADR-0017, adapted).
#
# One file, evaluated by `opa eval` through thalam_shared/policy.py, by the agent when it files a
# proposal and again by the executor before every step. There is no second copy to drift.
#
# input shape:
#   {
#     "step":    "jira.create_version" | "servicenow.create_change" | "servicenow.close_change",
#     "release": {"state": "<lifecycle state>", "in_freeze": true | false},
#     "outcome": "successful" | ...        (close_change only)
#     "post_release_check": true | false   (close_change only)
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

known_steps := {"jira.create_version", "servicenow.create_change", "servicenow.close_change"}

# The nine lifecycle states (thalam_shared/lifecycle.py): three are final, six are open.
final_states := {"released", "rolled_back", "cancelled"}

open_states := {"planned", "scoped", "ready", "change_approved", "deploying", "verifying"}

# What the policy can read. Each is defined only when its field is present and well formed, so
# `not readable_x` is true for a missing field too. (`not input.x in S` is NOT: with `x` missing
# OPA leaves the whole expression undefined and it does not hold, which would let `{}` through.)
step_known if input.step in known_steps

state_known if input.release.state in (final_states | open_states)

freeze_known if is_boolean(input.release.in_freeze)

readable if {
	step_known
	state_known
	freeze_known
}

# The first rule that holds names the reason, so a refusal always says one thing.
never_reason := "unknown" if {
	not readable
} else := "freeze" if {
	input.release.in_freeze == true
} else := "state_final" if {
	input.release.state in final_states
} else := "no_post_release_check" if {
	input.step == "servicenow.close_change"
	input.outcome == "successful"
	not input.post_release_check == true
}

default decision := {"class": "never", "reason": "unknown"}

decision := {"class": "never", "reason": never_reason}

# `ask` needs the positive facts as well as the absence of a reason: two independent conditions
# must agree before anything is allowed.
decision := {"class": "ask", "reason": ""} if {
	readable
	not never_reason
}
