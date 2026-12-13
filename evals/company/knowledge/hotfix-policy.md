# Hotfix policy

A hotfix is a production change made to stop customer harm or a security exposure now. It is the only
kind of change allowed inside a freeze window.

A hotfix still needs a ServiceNow change. The change type is Emergency, and the emergency CAB, two
approvers from the release managers and the service owner, approves it by message or call. The
approval is recorded in the change within one working day.

A hotfix contains the smallest fix that works. It does not carry unrelated features. It must have a
rollback step that has been tried in staging, unless staging cannot reproduce the fault, and then the
change records why.

After a hotfix, the owner writes a short review within five working days: what broke, why the normal
path could not be used, and what would have made it unnecessary.
