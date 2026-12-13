"""PII and secrets, redacted before anything else reads the question (SPEC-005-R6).

Presidio finds email addresses, phone numbers and person names (spaCy `en_core_web_md`); our own
patterns find secrets. Only these four kinds are asked for: asking for locations or dates would
redact "Thursday" and "2026-12-17". The release graph's component names are passed as an allow
list, so "Ledger-svc" is not taken for a person."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection

LABELS = {"EMAIL_ADDRESS": "email", "PHONE_NUMBER": "phone", "PERSON": "person",
          "SECRET": "secret"}

SECRET_PATTERNS = [
    ("aws key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("provider key", r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}"),
    ("github token", r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    ("slack token", r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    ("jwt", r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    ("assignment", r"(?i)\b(?:password|passwd|pwd|secret|token|api[_-]?key|client[_-]?secret)"
                   r"\b\s*[:=]\s*\S+"),
    ("long blob", r"\b[A-Za-z0-9+/_-]{40,}={0,2}"),
]


class PresidioRedactor:
    def __init__(self, keep: Callable[[], Collection[str]] = lambda: ()) -> None:
        # Imported here: spaCy and Presidio are slow to import, and tests that use a fake
        # redactor must not pay for them.
        from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
        from presidio_analyzer.nlp_engine import NlpEngineProvider
        from presidio_anonymizer import AnonymizerEngine
        from presidio_anonymizer.entities import OperatorConfig

        nlp = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_md"}],
        }).create_engine()
        self._analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
        self._analyzer.registry.add_recognizer(PatternRecognizer(
            supported_entity="SECRET",
            patterns=[Pattern(name, regex, 0.95) for name, regex in SECRET_PATTERNS]))
        # Presidio's own email check validates the top-level domain, so a made-up or internal one
        # (".corp", ".example") slips through. Redacting too much is the safe way to be wrong.
        self._analyzer.registry.add_recognizer(PatternRecognizer(
            supported_entity="EMAIL_ADDRESS",
            patterns=[Pattern("any email", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+",
                              0.9)]))
        self._anonymizer = AnonymizerEngine()  # type: ignore[no-untyped-call]
        self._operators = {
            entity: OperatorConfig("replace", {"new_value": f"<{label.upper()}>"})
            for entity, label in LABELS.items()}
        self._keep = keep

    def redact(self, text: str) -> tuple[str, dict[str, int]]:
        found = self._analyzer.analyze(text=text, language="en", entities=list(LABELS),
                                       allow_list=list(self._keep()))
        # Presidio's two packages each define a RecognizerResult; they are the same at runtime.
        done = self._anonymizer.anonymize(text=text, analyzer_results=found,  # type: ignore[arg-type]
                                          operators=self._operators)
        return done.text, dict(Counter(LABELS[item.entity_type] for item in done.items))
