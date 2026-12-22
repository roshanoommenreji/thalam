"""The restore drill: dump before delete, then put it back, with no VM (SPEC-016)."""
# covers: SPEC-016-R1, SPEC-016-R2, SPEC-016-R3, SPEC-016-R4, SPEC-016-R5, SPEC-016-R6
# covers: SPEC-016-R7, SPEC-016-R8, SPEC-016-R9

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import staging
import staging_backup

COUNTS = "public.proposal|2\npublic.decision|1\npublic.audit_event|0\n"
DUMP = ("-- PostgreSQL database dump\nCOPY public.proposal (id, title) FROM stdin;\n"
        "1\tpayments-gw 3.3.0 secret-row-text\n2\tledger-svc 1.0.0\n\\.\n"
        "COPY public.decision (id) FROM stdin;\n1\n\\.\n"
        "COPY public.audit_event (id) FROM stdin;\n\\.\n"
        "-- PostgreSQL database dump complete\n")
EMPTY = "public.proposal|0\npublic.decision|0\npublic.audit_event|0\n"


class World:
    """One shared timeline: every laptop-side command and every remote one, in order."""

    def __init__(self, vm: str = "staging", azure_ok: bool = True) -> None:
        self.order: list[str] = []
        self.remote: list[tuple[str, str]] = []
        self.vm, self.azure_ok = vm, azure_ok
        self.fail = ""            # remote commands containing this text exit 1
        self.dump = DUMP
        self.before = COUNTS      # what the VM's tables hold when asked
        self.after = COUNTS       # what they hold once a load has run
        self.loaded = False

    def run(self, args: list[str], env: dict[str, str], capture: bool) -> tuple[int, str]:
        if args[:3] == ["az", "account", "show"]:
            return 0, "00000000-0000-0000-0000-000000000000\n"
        if args[:3] == ["az", "vm", "list"]:
            return (0, self.vm) if self.azure_ok else (1, "")
        if args[2:3] == ["output"]:
            return 0, "192.0.2.10"
        if args[:1] == ["terraform"]:
            self.order.append("terraform " + args[2])
        return 0, ""

    def ssh(self, args: list[str], stdin: str | None, capture: bool) -> tuple[int, str]:
        command = args[-1]
        self.remote.append((command, stdin or ""))
        self.order.append("remote")
        if self.fail and self.fail in command:
            return 1, ""
        if "query_to_xml" in (stdin or ""):
            return 0, self.after if self.loaded else self.before
        if "pg_dump" in command:
            return 0, self.dump
        if "ON_ERROR_STOP" in command:
            self.loaded = True
        return 0, ""

    def commands(self) -> list[str]:
        return [c for c, _ in self.remote]


def env(tmp_path: Path, **change: str) -> dict[str, str]:
    key = tmp_path / "key"
    Path(f"{key}.pub").write_text("ssh-ed25519 xxxx\n", encoding="utf-8")
    return {"KEY_VAULT_NAME": "xxxx-vault", "STAGING_SSH_KEY": str(key),
            "STAGING_BACKUP_DIR": str(tmp_path / "backups"), **change}


def down(world: World, tmp_path: Path, *flags: str) -> int:
    code: int = staging.main(["down", *flags], run=world.run, env=env(tmp_path), base_env={},
                             ssh=world.ssh)
    return code


def restore(world: World, tmp_path: Path, *flags: str) -> int:
    code: int = staging_backup.main(["restore", *flags], run=world.run, ssh=world.ssh,
                                    env=env(tmp_path))
    return code


def saved(tmp_path: Path) -> list[Path]:
    folder = tmp_path / "backups"
    return sorted(folder.glob("thalam-*.sql")) if folder.exists() else []


def make_dump(tmp_path: Path, name: str, text: str = DUMP) -> Path:
    folder = tmp_path / "backups"
    folder.mkdir(exist_ok=True)
    file = folder / f"thalam-{name}.sql"
    file.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(file.read_bytes()).hexdigest()
    record = {"time": name, "cluster": "staging", "sha256": digest,
              "tables": {"public.proposal": 2, "public.decision": 1, "public.audit_event": 0}}
    file.with_suffix(".json").write_text(json.dumps(record), encoding="utf-8")
    return file


def test_the_dump_is_taken_and_saved_before_anything_is_deleted(tmp_path: Path) -> None:
    world = World()
    assert down(world, tmp_path) == 0
    (file,) = saved(tmp_path)
    assert file.read_text(encoding="utf-8") == DUMP
    assert "terraform destroy" in world.order
    assert "remote" in world.order[: world.order.index("terraform destroy")]
    assert world.order.index("terraform destroy") == len(world.order) - 1


@pytest.mark.parametrize("breakage", ["fail", "empty", "cut", "missing"])
def test_a_bad_dump_is_a_refusal_and_nothing_is_deleted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], breakage: str
) -> None:
    world = World()
    if breakage == "fail":
        world.fail = "pg_dump"
    elif breakage == "empty":
        world.dump = ""
    elif breakage == "cut":
        world.dump = DUMP.replace("-- PostgreSQL database dump complete\n", "")
    else:  # proposal has two rows but the file holds no COPY for it
        world.dump = DUMP.replace("COPY public.proposal", "COPY public.other")
    assert down(world, tmp_path) == 1
    assert not any(step.startswith("terraform") for step in world.order)
    assert saved(tmp_path) == []
    assert "--no-dump" in capsys.readouterr().out


def test_azure_that_cannot_say_whether_a_vm_exists_is_a_refusal(tmp_path: Path) -> None:
    world = World(azure_ok=False)
    assert down(world, tmp_path) == 1
    assert "terraform destroy" not in world.order


def test_with_no_vm_there_is_nothing_to_dump_and_the_delete_still_runs(tmp_path: Path) -> None:
    world = World(vm="")
    assert down(world, tmp_path) == 0
    assert world.remote == [] and saved(tmp_path) == []
    assert "terraform destroy" in world.order


def test_no_dump_deletes_without_asking_the_vm_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = World()
    world.fail = "pg_dump"  # a dump would have failed
    assert down(world, tmp_path, "--no-dump") == 0
    assert world.remote == [] and saved(tmp_path) == []
    assert "terraform destroy" in world.order
    assert "no dump" in capsys.readouterr().out.lower()


def test_each_dump_has_a_record_of_counts_and_a_hash_and_no_rows(tmp_path: Path) -> None:
    assert down(World(), tmp_path) == 0
    (file,) = saved(tmp_path)
    text = file.with_suffix(".json").read_text(encoding="utf-8")
    record = json.loads(text)
    assert record["tables"] == {"public.proposal": 2, "public.decision": 1,
                                "public.audit_event": 0}
    assert record["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
    assert record["cluster"] == "staging" and record["time"]
    assert "secret-row-text" not in text and "payments-gw" not in text


def test_restore_loads_the_newest_dump_as_the_databases_own_admin(tmp_path: Path) -> None:
    make_dump(tmp_path, "20261220-100000", "-- old\n")
    newest = make_dump(tmp_path, "20261221-100000")
    world = World()
    world.before, world.after = EMPTY, COUNTS
    assert restore(world, tmp_path) == 0
    (load,) = [(c, s) for c, s in world.remote if "ON_ERROR_STOP" in c]
    assert load[1] == newest.read_text(encoding="utf-8")
    # R9: the container's own admin, never a Thalam role such as thalam_agent.
    assert "$POSTGRES_USER" in load[0] and "thalam_" not in " ".join(world.commands())


def test_restore_can_name_a_dump(tmp_path: Path) -> None:
    make_dump(tmp_path, "20261220-100000", DUMP.replace("1.0.0", "9.9.9"))
    make_dump(tmp_path, "20261221-100000")
    world = World()
    world.before, world.after = EMPTY, COUNTS
    assert restore(world, tmp_path, "--name", "thalam-20261220-100000.sql") == 0
    (load,) = [s for c, s in world.remote if "ON_ERROR_STOP" in c]
    assert "9.9.9" in load


def test_a_dump_that_does_not_match_its_record_is_refused_before_any_row_moves(
    tmp_path: Path,
) -> None:
    file = make_dump(tmp_path, "20261221-100000")
    file.write_text(DUMP + "-- edited\n", encoding="utf-8")
    world = World()
    world.before = EMPTY
    assert restore(world, tmp_path) == 1
    assert world.remote == []


def test_a_dump_with_no_record_is_refused(tmp_path: Path) -> None:
    make_dump(tmp_path, "20261221-100000").with_suffix(".json").unlink()
    world = World()
    assert restore(world, tmp_path) == 1
    assert world.remote == []


def test_restore_refuses_a_database_that_already_has_rows(tmp_path: Path) -> None:
    make_dump(tmp_path, "20261221-100000")
    world = World()  # before = COUNTS: rows exist
    assert restore(world, tmp_path) == 1
    assert not any("ON_ERROR_STOP" in c for c in world.commands())


def test_replace_empties_the_tables_in_the_same_transaction_then_loads(tmp_path: Path) -> None:
    make_dump(tmp_path, "20261221-100000")
    world = World()
    world.after = COUNTS
    assert restore(world, tmp_path, "--replace") == 0
    (load,) = [s for c, s in world.remote if "ON_ERROR_STOP" in c]
    assert load.index("TRUNCATE") < load.index("COPY public.proposal")
    assert "alembic_version" not in load.split("COPY")[0]  # the new VM's schema version stays


def test_restore_fails_when_the_counts_afterwards_do_not_match_the_record(tmp_path: Path) -> None:
    make_dump(tmp_path, "20261221-100000")
    world = World()
    world.before = EMPTY
    world.after = "public.proposal|1\npublic.decision|1\npublic.audit_event|0\n"
    assert restore(world, tmp_path) == 1


def test_the_dump_folder_is_ignored_by_git_and_the_repo_is_not_a_place_for_another() -> None:
    lines = (staging_backup.ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "/backups/" in lines
    inside = {"STAGING_BACKUP_DIR": str(staging_backup.ROOT / "records")}
    assert staging_backup.folder(inside) is None
    assert staging_backup.folder({"STAGING_BACKUP_DIR": str(staging_backup.ROOT / "backups")})


def test_only_the_newest_five_are_kept_and_nothing_else_is_touched(tmp_path: Path) -> None:
    for day in range(10, 17):
        make_dump(tmp_path, f"202612{day}-100000")
    other = tmp_path / "backups" / "notes.txt"
    other.write_text("mine", encoding="utf-8")
    assert down(World(), tmp_path) == 0
    kept = [f.name for f in saved(tmp_path)]
    assert len(kept) == 5 and kept == sorted(kept)
    assert "thalam-20261210-100000.sql" not in kept and "thalam-20261211-100000.sql" not in kept
    assert not (tmp_path / "backups" / "thalam-20261210-100000.json").exists()
    assert other.read_text(encoding="utf-8") == "mine"


def test_the_dump_covers_chat_state_and_leaves_out_each_vms_own_version_tables(
    tmp_path: Path,
) -> None:
    """Found live: a fresh VM already has a row in agent.checkpoint_migrations (SPEC-016-R5)."""
    world = World()
    assert down(world, tmp_path) == 0
    (command,) = [c for c in world.commands() if "pg_dump" in c]
    assert "-n public" in command and "-n agent" in command
    assert "--exclude-table=public.alembic_version" in command
    assert "--exclude-table=agent.checkpoint_migrations" in command
