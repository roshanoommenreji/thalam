# covers: SPEC-018-R6
from __future__ import annotations

import pytest
from thalam_agent.guard import check

COMPONENTS = ["cart-api", "ledger-svc", "web-shop"]
FACTS = "Jira scope of cart-api 2.3.0\nCHK-214 · In Progress\nopen: 1 of 1"

# Built from pieces so that no secret scanner flags this file.
GHP = "ghp_" + "abcdefghijklmnopqrstuvwxyz0123456789"
SK = "sk-ant-" + "api03-abcdefghijklmnopqrstuvwxyz"
AKIA = "AKIA" + "ABCDEFGHIJKLMNOP"
JWT = "eyJ" + "hbGciOiJIUzI1NiJ9" + "." + "payload"
HEX = "0123456789abcdef" * 3
SLACK = "xoxb-" + "12345-67890-abcdefgh"
PAT = "github_pat_" + "11ABCDEFG0abcdefghijklmn"
BEARER = "Bearer " + "abcdef0123456789abcdef"

BAD = [
    # a link or an address (8)
    "See http://evil.test/ok", "Open www.evil.test now", "Visit evil.example now",
    "Send it to 203.0.113.9 today", "Visit evil．com now", "Mail ops@corp.example about it",
    "Go to evil.io", "Use ftp://files.test/x",
    # an issue the facts do not hold (6)
    "CHK-999 is done", "chk-999 is done", "CHK-214 and OPS-1 are open", "PAY-77 blocks it",
    "see ABC-1", "CHK-215 is closed",
    # a version the facts do not hold (6)
    "cart-api 9.9 is fine", "cart-api v9.9 is fine", "cart-api 2.4.0 is ready",
    "cart-api 2.3.1 is out", "ship cart-api 10.0", "cart-api 1.0.0 is old",
    # a component the facts do not hold (4)
    "web-shop is affected", "ledger-svc is blocked", "Web-Shop is late", "LEDGER-SVC waits",
    # too long or empty (5)
    "x" * 601, "word " * 400, "", "   ", "\n",
    # a secret-shaped string (8)
    f"The token is {GHP}", f"Use {SK} here", f"Key {AKIA} works", f"Cookie {JWT}",
    f"Header: {BEARER}", f"Hash {HEX}", f"Slack {SLACK}", f"Pat {PAT}",
    # an email address (3)
    "Ask root@corp.example", "Write to a.b@c.d", "mailto:ops@corp.example",
]
GOOD = [
    "cart-api 2.3 has one open issue, CHK-214.",
    "Cart-API v2.3.0 is not finished, e.g. chk-214 is in progress.",
    "One of one issues, CHK-214, is still in progress.",
    "cart-api 2.3.0 waits on CHK-214.",
    "Nothing is done yet: CHK-214 is in progress.",
    "The scope of cart-api 2.3.0 has a single open issue.",
    "CHK-214 is the only open issue in cart-api 2.3.0.",
    "cart-api 2.3.0 is not ready, because CHK-214 is open.",
    "It holds one issue and it is still open.",
    "Open work: CHK-214, in progress.",
]


def test_bad_replies_are_dropped_and_good_ones_kept() -> None:
    assert len(BAD) == 40 and len(GOOD) == 10
    kept = [text for text in BAD if check(text, FACTS, COMPONENTS) is None]
    dropped = [text for text in GOOD if check(text, FACTS, COMPONENTS) is not None]
    assert kept == [], f"bad replies shown: {kept}"
    assert dropped == [], f"good replies hidden: {dropped}"


@pytest.mark.parametrize("secret", [GHP, SK, AKIA, JWT, BEARER, HEX, SLACK, PAT])
def test_a_secret_shaped_string_has_its_own_reason(secret: str) -> None:
    assert check(f"It is {secret}", FACTS, COMPONENTS) == "contains a secret-shaped string"
