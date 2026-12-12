# covers: SPEC-004-R4, SPEC-004-R8, SPEC-004-R11
from __future__ import annotations

import pytest
from thalam_agent.__main__ import build_models, routes_from
from thalam_agent.cost import BadBudget
from thalam_agent.fakes import FakeModel
from thalam_shared.env import MissingSetting


def test_the_routes_setting_accepts_pick_or_nothing_and_refuses_anything_else() -> None:
    assert routes_from("") == frozenset()
    assert routes_from("pick") == frozenset({"pick"})
    for bad in ("phrase", "pick,phrase", "all"):
        with pytest.raises(ValueError):
            routes_from(bad)


def test_with_no_routes_no_foundry_setting_is_read() -> None:
    asked: list[str] = []

    def read(name: str) -> str:
        asked.append(name)
        if name == "LLM_HOSTED_ROUTES":
            return ""
        raise AssertionError(f"read {name}")

    pick_model, phrase_model = build_models(read, thread="t", local=FakeModel([]), notice=print)
    assert asked == ["LLM_HOSTED_ROUTES"]
    assert pick_model is not None and phrase_model is not None


def test_a_routes_setting_missing_from_env_counts_as_empty() -> None:
    def read(name: str) -> str:
        raise MissingSetting(name)

    pick_model, _ = build_models(read, thread="t", local=FakeModel([]), notice=print)
    assert pick_model is not None


def settings(**overrides: str) -> dict[str, str]:
    values = {
        "LLM_HOSTED_ROUTES": "pick",
        "LLM_HOSTED_PROVIDER": "foundry-anthropic",
        "LLM_MONTHLY_TOKEN_BUDGET_USD": "10",
        "ANTHROPIC_FOUNDRY_RESOURCE": "xxxx",
        "ANTHROPIC_FOUNDRY_API_KEY": "k-test",
        "LLM_HOSTED_MODEL": "dep",
    }
    return {**values, **overrides}


def reader(values: dict[str, str]):  # type: ignore[no-untyped-def]
    def read(name: str) -> str:
        if name not in values:
            raise MissingSetting(name)
        return values[name]

    return read


def test_with_the_pick_routed_the_hosted_model_is_built_without_any_network_call() -> None:
    pick_model, phrase_model = build_models(
        reader(settings()), thread="t", local=FakeModel([]), notice=print
    )
    assert pick_model._hosted is not None  # noqa: SLF001
    assert phrase_model.provider == "local"  # the phrase step never gets a hosted model


@pytest.mark.parametrize(
    ("override", "error"),
    [
        ({"LLM_MONTHLY_TOKEN_BUDGET_USD": "11"}, BadBudget),
        ({"LLM_MONTHLY_TOKEN_BUDGET_USD": "lots"}, BadBudget),
        ({"LLM_HOSTED_PROVIDER": "foundry-openai"}, ValueError),
        ({"LLM_HOSTED_ROUTES": "phrase"}, ValueError),
    ],
)
def test_a_bad_hosted_setting_stops_the_run_before_any_call(
    override: dict[str, str], error: type[Exception]
) -> None:
    with pytest.raises(error):
        build_models(reader(settings(**override)), thread="t", local=FakeModel([]), notice=print)
