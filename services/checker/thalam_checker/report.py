"""The readiness report, in fixed words (SPEC-009-R8, R10).

One line per check: its answer, severity, name, a fixed sentence for the reason and the evidence
pointer. Nothing a person wrote reaches it, and the last line says where the evidence came from, so
a green fixture is never mistaken for a green pipeline.
"""

from __future__ import annotations

from collections.abc import Iterable

from thalam_shared.readiness_words import SENTENCE, WORD

from thalam_checker.model import Result


def render(label: str, verdict: str, results: Iterable[Result], source: str,
           run_id: int) -> list[str]:
    lines = [f"readiness of {label}: {verdict} (run {run_id})"]
    for r in results:
        pointer = f" [{r.evidence}]" if r.evidence else ""
        lines.append(f"{WORD[r.result]:<8}{r.severity:<9}{r.name:<18}{SENTENCE[r.reason]}{pointer}")
    note = "seeded, not from a real pipeline" if source == "seeded" else source
    lines.append(f"evidence: {note}")
    return lines
