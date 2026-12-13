# covers: SPEC-006-R6
"""The knowledge module makes one free search service and nothing else; policy and sweep agree."""
from __future__ import annotations

import json
import re
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1]
GUARDRAILS = MODULE.parent / "azure-guardrails" / "guardrails.json"
ENV_MAIN = MODULE.parents[1] / "envs" / "azure" / "main.tf"


def _text() -> str:
    return "".join(path.read_text(encoding="utf-8") for path in sorted(MODULE.glob("*.tf")))


def test_exactly_one_resource_and_it_is_a_search_service() -> None:
    resources = re.findall(r'^resource "([a-z_]+)"', _text(), flags=re.MULTILINE)
    assert resources == ["azurerm_search_service"]


def test_the_sku_is_free_and_nothing_scales_it() -> None:
    text = _text()
    assert re.search(r'^\s*sku\s*=\s*"free"\s*$', text, flags=re.MULTILINE)
    for word in ("replica_count", "partition_count", "semantic_search_sku", "hosting_mode"):
        assert word not in text


def test_the_name_is_a_variable_never_a_literal() -> None:
    text = _text()
    assert "name                = var.search_name" in text
    assert re.search(r'variable "search_name"[^}]*sensitive\s*=\s*true', text, flags=re.DOTALL)


def test_policy_allows_only_free_and_the_sweep_allows_the_type() -> None:
    numbers = json.loads(GUARDRAILS.read_text(encoding="utf-8"))
    assert numbers["policy"]["allowed_search_skus"] == ["free"]
    assert "Microsoft.Search/searchServices" in numbers["sweep"]["allowed_types"]


def test_the_environment_wires_the_module_into_the_guardrails_group() -> None:
    text = ENV_MAIN.read_text(encoding="utf-8")
    assert 'source              = "../../modules/knowledge"' in text
    assert "resource_group_name = module.guardrails.resource_group" in text
