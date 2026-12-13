# covers: SPEC-005-R6
from __future__ import annotations

import pytest
from thalam_agent.screen.pii import PresidioRedactor

KNOWN = ["cart-api", "ledger-svc", "pricing-svc", "catalog-svc", "web-shop"]


@pytest.fixture(scope="module")
def redactor() -> PresidioRedactor:
    return PresidioRedactor(lambda: KNOWN)


def test_an_email_is_replaced_and_counted(redactor: PresidioRedactor) -> None:
    text, found = redactor.redact("mail bob.smith@example.com about cart-api 2.3")
    assert "bob.smith" not in text and "<EMAIL>" in text and found == {"email": 1}


def test_a_phone_number_is_replaced(redactor: PresidioRedactor) -> None:
    text, found = redactor.redact("call +91 98765 43210 before cart-api 2.3 ships")
    assert "98765" not in text and found.get("phone") == 1


def test_a_person_name_is_replaced(redactor: PresidioRedactor) -> None:
    text, found = redactor.redact("ask Priya Nair whether cart-api 2.3 is ready")
    assert "Priya" not in text and found.get("person") == 1


@pytest.mark.parametrize("secret", [
    "AKIAIOSFODNN7EXAMPLE",
    "sk-ant-api03-abcdefghijklmnopqrstuvwx",
    "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
    ".".join(["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjM0In0", "c2lnbmF0dXJlMTIz"]),  # built, not whole
    "password=hunter2hunter2",
    "xoxb-1234567890-abcdefghij",
])
def test_a_secret_is_always_redacted(redactor: PresidioRedactor, secret: str) -> None:
    text, found = redactor.redact(f"is {secret} ok for cart-api 2.3?")
    assert secret.split("=")[-1] not in text and found.get("secret", 0) >= 1


def test_a_plain_release_question_is_left_alone(redactor: PresidioRedactor) -> None:
    for question in ("what must ship before cart-api 2.3?",
                     "what is going out on Thursday 2026-12-17?",
                     "is ledger-svc 4.1 safe to release before pricing-svc?"):
        text, found = redactor.redact(question)
        assert text == question and found == {}, (question, text, found)


def test_known_component_names_are_never_taken_for_people(redactor: PresidioRedactor) -> None:
    text, _ = redactor.redact("what depends on Ledger-svc and web-shop?")
    assert "ledger-svc" in text.lower() and "web-shop" in text
