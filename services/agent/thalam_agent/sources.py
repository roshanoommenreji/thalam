"""The optional read sources, built from settings (SPEC-006). A source that is not set up is None,
and its lookup says it is not configured: blanking the settings is the off switch."""

from __future__ import annotations

from collections.abc import Callable

from thalam_shared.env import MissingSetting

from thalam_agent.knowledge import KnowledgeSource, LiveKnowledge
from thalam_agent.servicenow import ChangeSource, LiveServiceNow

Setting = Callable[[str], str]
PLACEHOLDERS = frozenset({"", "placeholder"})


def _read(setting: Setting, *names: str) -> list[str] | None:
    """The values of all names, or None if any is missing or still a placeholder."""
    values: list[str] = []
    for name in names:
        try:
            value = setting(name)
        except MissingSetting:
            return None
        if value in PLACEHOLDERS or "<" in value:
            return None
        values.append(value)
    return values


def servicenow_from(setting: Setting) -> ChangeSource | None:
    values = _read(setting, "SERVICENOW_BASE_URL", "SERVICENOW_READ_USER",
                   "SERVICENOW_READ_PASSWORD")
    if values is None:
        return None
    url, user, password = values
    return LiveServiceNow(url, user, password)


def knowledge_from(setting: Setting) -> KnowledgeSource | None:
    values = _read(setting, "SEARCH_ENDPOINT", "SEARCH_QUERY_KEY")
    if values is None:
        return None
    endpoint, key = values
    return LiveKnowledge(endpoint, key)
