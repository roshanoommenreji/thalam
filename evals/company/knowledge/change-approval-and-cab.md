# Change approval and the CAB

Every production release needs an approved change in ServiceNow before it deploys. The change names
the release by component and version, the planned window, the risk and the rollback plan.

Standard changes, low risk and repeatable, are pre-approved by the release manager. Normal changes,
moderate risk, are approved at the weekly CAB meeting. High risk changes need the CAB and the service
owner. Emergency changes follow the hotfix policy.

The CAB meets every Tuesday and Thursday. A change must be submitted by noon the working day before
the meeting. The CAB approves, rejects or asks for more information. A change that was rejected is
re-submitted with the reason answered.

The change state in ServiceNow and the release state in the release graph must agree. If they do not,
the release manager resolves the difference before the release is marked ready.
