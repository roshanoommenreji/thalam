"""Split the evals across parallel CI runners (ADR-0032).

`EVAL_SHARD` (1-based) and `EVAL_SHARDS` pick every Nth collected case, by position. Unset, or one
shard, runs everything, which is what a person on a laptop wants. Every case lands in exactly one
shard.
"""

from __future__ import annotations

import os
from typing import Any


def pick(items: list[Any], shard: int, shards: int) -> tuple[list[Any], list[Any]]:
    """(kept, left to other shards)."""
    if shards <= 1:
        return list(items), []
    kept = [item for index, item in enumerate(items) if index % shards == shard - 1]
    return kept, [item for item in items if item not in kept]


def pytest_collection_modifyitems(config: Any, items: list[Any]) -> None:
    shards = int(os.environ.get("EVAL_SHARDS", "1"))
    shard = int(os.environ.get("EVAL_SHARD", "1"))
    kept, dropped = pick(items, shard, shards)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = kept
