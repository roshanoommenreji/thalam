# Dependency ordering

A release that needs a newer version of another component must not deploy before that component's
release has been verified. The needs are recorded on the release, for example payments needs ledger
at version 4.2.0 or above.

When two releases are in flight for the same component, the lower version ships first.

If the order cannot be satisfied inside one window, the dependent release moves. The release manager
may ask the upstream owner to move earlier only if the upstream release is already ready.

A release that would form a loop of needs is not accepted. The owners agree on a split release
first.
