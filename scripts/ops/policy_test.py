#!/usr/bin/env python3
"""`make policy-test`: run policy/policy_test.rego with the pinned opa (SPEC-007-R4)."""

from __future__ import annotations

import subprocess
import sys

from thalam_shared.policy import ROOT, opa_binary


def main() -> int:
    binary = opa_binary()
    if binary is None:
        print("no opa binary: run `make opa-install`", file=sys.stderr)
        return 2
    return subprocess.call([binary, "test", str(ROOT / "policy"), "-v"])  # noqa: S603


if __name__ == "__main__":
    sys.exit(main())
