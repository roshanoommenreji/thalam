# covers: SPEC-005-R2
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from gateway_world import ME, MY_OID, ORIGIN, OTHER, World, make_world


def test_an_allowed_account_signs_in(world: World) -> None:
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    assert world.callback(client).status_code == 302
    assert len(world.sessions) == 1


def test_an_account_not_on_the_list_gets_403_no_cookie_and_no_session(world: World) -> None:
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    reply = world.callback(client, oid="22222222-aaaa-bbbb-cccc-ddddeeeeffff", email=OTHER)
    assert reply.status_code == 403
    assert "set-cookie" not in reply.headers
    assert len(world.sessions) == 0


def test_an_object_id_on_the_list_also_works(tmp_path: Path) -> None:
    world = make_world(tmp_path, allowed=frozenset({MY_OID}))
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    assert world.callback(client, email=OTHER).status_code == 302


def test_an_empty_list_admits_nobody(tmp_path: Path) -> None:
    world = make_world(tmp_path, allowed=frozenset())
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    assert world.callback(client, email=ME).status_code == 403
    assert len(world.sessions) == 0
