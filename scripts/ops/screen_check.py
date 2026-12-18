"""Load the input screen as the gateway does and fail if it would refuse everything (SPEC-012-R2).

CI runs this inside the image before pushing it: a model that did not make it in shows here, not at
the first question on the VM.
"""

from __future__ import annotations

import sys

from thalam_agent.screen import ClosedScreen
from thalam_agent.screen.load import load_screen
from thalam_shared.env import setting


def main() -> int:
    screen = load_screen(setting, lambda: [])
    if isinstance(screen, ClosedScreen):
        print("FAIL the input screen did not load")
        return 1
    print("OK the input screen loads")
    return 0


if __name__ == "__main__":
    sys.exit(main())
