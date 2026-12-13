# Freeze and blackout policy

A freeze window stops every production change except an approved hotfix. A blackout window stops
changes to one named system only, for example during that system's month-end close.

The year-end freeze runs from 19 December 2026 to 4 January 2027. The ledger month-end close is a
blackout on the ledger service from 28 November to 30 November 2026. The calendar holds every window;
this policy says what a window means.

During a freeze, a change that is not a hotfix is not scheduled, even if it was approved earlier. The
approval is kept and the change is re-planned for the first working day after the window ends. The
release manager may grant an exception only for a hotfix, and only with a written reason that the
change advisory board (CAB) records.

A release whose window falls inside a freeze must be re-planned before it can become ready.
