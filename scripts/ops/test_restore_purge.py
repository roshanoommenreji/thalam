"""A restored dump is purged again; a dump taken after a purge has none (SPEC-019-R9)."""
# covers: SPEC-019-R9

from __future__ import annotations

from pathlib import Path

import staging_backup
from test_staging_backup import COUNTS, EMPTY, World, down, make_dump, restore, saved


def purges(world: World) -> list[int]:
    return [i for i, c in enumerate(world.commands()) if "cronjob/retention" in c]


def test_a_restore_is_purged_again(tmp_path: Path) -> None:
    make_dump(tmp_path, "20261221-100000")
    world = World()
    world.before, world.after = EMPTY, COUNTS
    assert restore(world, tmp_path) == 0
    load = next(i for i, c in enumerate(world.commands()) if "ON_ERROR_STOP" in c)
    (purge,) = purges(world)
    assert purge > load  # after the rows are back, not before


def test_a_restore_whose_purge_fails_says_so_and_fails(
        tmp_path: Path) -> None:
    make_dump(tmp_path, "20261221-100000")
    world = World()
    world.before, world.after = EMPTY, COUNTS
    world.fail = "cronjob/retention"
    assert restore(world, tmp_path) == 1


def test_a_dump_is_taken_after_a_purge(tmp_path: Path) -> None:
    world = World()
    assert down(world, tmp_path) == 0
    dump = next(i for i, c in enumerate(world.commands()) if "pg_dump" in c)
    (purge,) = purges(world)
    assert purge < dump
    assert len(saved(tmp_path)) == 1


def test_a_purge_that_cannot_run_does_not_stop_the_safety_copy(tmp_path: Path) -> None:
    world = World()
    world.fail = "cronjob/retention"
    assert down(world, tmp_path) == 0  # the dump was still taken, and the VM deleted
    assert len(saved(tmp_path)) == 1
    assert staging_backup.PURGE.count("cronjob/retention") == 1
