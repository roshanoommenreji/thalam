"""Build the real screen once, at start (SPEC-005-R9, R14). If anything fails, return a screen
that refuses every question and says which kind of error, rather than an unscreened chat."""

from __future__ import annotations

from collections.abc import Callable, Collection
from pathlib import Path

from thalam_shared.env import MissingSetting

from thalam_agent.screen import Checker, ClosedScreen, Scorer, Screen

INJECTION_AT = 0.5  # the classifier's own decision boundary; Task 7 measures it
TOPIC_AT = 0.35  # cosine similarity to the nearest example; Task 7 measures it


def _shield(read: Callable[[str], str]) -> Scorer | None:
    """The cloud second opinion (SPEC-024). Off, with no error, when either setting is empty, so one
    setting turns it off. Anything wrong with it never closes the screen: DeBERTa still runs."""
    try:
        endpoint, key = read("SHIELD_ENDPOINT").strip(), read("SHIELD_KEY").strip()
        if not endpoint or not key or key.startswith("<"):
            return None
        from thalam_agent.screen.shield import ShieldScorer, urllib_post

        return ShieldScorer(endpoint, key, urllib_post)
    except Exception:  # a missing name or a bad endpoint: no shield, the local check carries on
        return None


def load_screen(read: Callable[[str], str], components: Callable[[], Collection[str]]) -> Checker:
    try:
        from thalam_agent.screen.injection import DebertaScorer
        from thalam_agent.screen.pii import PresidioRedactor
        from thalam_agent.screen.topic import MiniLM, Topic, load_examples

        try:
            base = Path(read("SCREEN_MODEL_DIR"))
        except MissingSetting:
            base = Path(".models/screen")
        return Screen(PresidioRedactor(components),
                      DebertaScorer.from_dir(base / "injection"),
                      Topic(MiniLM(base / "embedding"), load_examples()),
                      injection_threshold=INJECTION_AT, topic_threshold=TOPIC_AT,
                      shield=_shield(read))
    except Exception as exc:  # a missing extra, a missing model, a corrupt file: all close it
        return ClosedScreen(type(exc).__name__)


_ONCE: Checker | None = None


def load_screen_once(read: Callable[[str], str], components: Callable[[], Collection[str]]
                     ) -> Checker:
    """For tests that share one process: the first call loads, later calls reuse it. The models
    are about 1.5 GB resident, so two eval modules must not each hold a copy. A screen that
    failed to load is not kept, so a later call can try again."""
    global _ONCE
    if _ONCE is None or isinstance(_ONCE, ClosedScreen):
        _ONCE = load_screen(read, components)
    return _ONCE
