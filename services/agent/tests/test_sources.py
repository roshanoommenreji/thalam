# covers: SPEC-006-R2, SPEC-006-R12
from __future__ import annotations

import pytest
from thalam_agent.servicenow import LiveServiceNow
from thalam_agent.sources import servicenow_from
from thalam_shared.env import MissingSetting

HOST = "https://dev00000." + "service" + "-now.com"


def settings(values: dict[str, str]):  # type: ignore[no-untyped-def]
    def read(name: str) -> str:
        if name not in values:
            raise MissingSetting(name)
        return values[name]

    return read


def test_complete_settings_give_a_live_source() -> None:
    got = servicenow_from(settings({"SERVICENOW_BASE_URL": HOST, "SERVICENOW_READ_USER": "u",
                                    "SERVICENOW_READ_PASSWORD": "p"}))
    assert isinstance(got, LiveServiceNow)


@pytest.mark.parametrize("values", [
    {},
    {"SERVICENOW_BASE_URL": HOST, "SERVICENOW_READ_USER": "u"},
    {"SERVICENOW_BASE_URL": "https://<your-pdi>.x", "SERVICENOW_READ_USER": "u",
     "SERVICENOW_READ_PASSWORD": "p"},
    {"SERVICENOW_BASE_URL": HOST, "SERVICENOW_READ_USER": "placeholder",
     "SERVICENOW_READ_PASSWORD": "placeholder"},
], ids=["nothing", "no password", "angle-bracket url", "placeholders"])
def test_missing_or_placeholder_settings_mean_not_configured(values: dict[str, str]) -> None:
    assert servicenow_from(settings(values)) is None
