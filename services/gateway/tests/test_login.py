# covers: SPEC-005-R1
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from gateway_world import ME, MY_OID, ORIGIN, World
from thalam_gateway.fakes import CLIENT, ISSUER


def test_login_redirects_to_the_issuer_with_pkce_state_and_nonce(world: World) -> None:
    reply = world.client.get("/login")
    assert reply.status_code == 302
    url = urlparse(reply.headers["location"])
    assert url.netloc == "login.example.test" and url.path.endswith("/authorize")
    query = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert query["response_type"] == "code" and query["code_challenge_method"] == "S256"
    assert query["client_id"] == CLIENT and query["redirect_uri"] == f"{ORIGIN}/auth/callback"
    assert query["code_challenge"] and query["state"] and query["nonce"]


def test_a_good_callback_sets_one_http_only_cookie_and_me_answers(world: World) -> None:
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    reply = world.callback(client)
    assert reply.status_code == 302 and reply.headers["location"] == "/"
    cookies = reply.headers.get_list("set-cookie")
    assert len(cookies) == 1 and cookies[0].startswith("sid=")
    assert "httponly" in cookies[0].lower() and "samesite=lax" in cookies[0].lower()
    me = client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["user"] == ME and me.json()["csrf"]
    assert me.headers["cache-control"] == "no-store"


def _refused(world: World, **token: object) -> None:
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    reply = world.callback(client, **token)  # type: ignore[arg-type]
    assert reply.status_code in (400, 401)
    assert "set-cookie" not in reply.headers
    assert len(world.sessions) == 0


def test_a_token_for_another_audience_is_refused(world: World) -> None:
    _refused(world, aud="cccccccc-cccc-cccc-cccc-cccccccccccc")


def test_a_token_from_another_issuer_is_refused(world: World) -> None:
    _refused(world, iss=ISSUER + "x")


def test_an_expired_token_is_refused(world: World) -> None:
    _refused(world, exp_in=-10)


def test_a_wrong_nonce_is_refused(world: World) -> None:
    _refused(world, nonce="not-the-one-we-sent")


def test_a_token_signed_by_another_key_is_refused(world: World) -> None:
    from cryptography.hazmat.primitives.asymmetric import rsa
    _refused(world, key=rsa.generate_private_key(public_exponent=65537, key_size=2048))


def test_an_unknown_state_and_a_reused_state_are_refused(world: World) -> None:
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    assert client.get("/auth/callback", params={"code": "x", "state": "nope"}).status_code == 400
    first = client.get("/login")
    state = parse_qs(urlparse(first.headers["location"]).query)["state"][0]
    nonce = parse_qs(urlparse(first.headers["location"]).query)["nonce"][0]
    world.issuer.codes["c1"] = {"id_token": world.issuer.mint(oid=MY_OID, email=ME, nonce=nonce)}
    assert client.get("/auth/callback", params={"code": "c1", "state": state}).status_code == 302
    world.issuer.codes["c2"] = {"id_token": world.issuer.mint(oid=MY_OID, email=ME, nonce=nonce)}
    assert client.get("/auth/callback", params={"code": "c2", "state": state}).status_code == 400


def test_logout_drops_the_session_and_an_unknown_cookie_is_401(world: World) -> None:
    client, csrf = world.sign_in()
    out = client.post("/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
    assert out.status_code == 204
    assert client.get("/api/me").status_code == 401
    stranger = TestClient(world.client.app, base_url=ORIGIN, cookies={"sid": "made-up"})
    assert stranger.get("/api/me").status_code == 401


def test_the_token_endpoint_got_the_verifier_and_no_response_holds_the_id_token(
        world: World) -> None:
    client = TestClient(world.client.app, follow_redirects=False, base_url=ORIGIN)
    seen: list[object] = []
    first = client.get("/login")
    query = parse_qs(urlparse(first.headers["location"]).query)
    token = world.issuer.mint(oid=MY_OID, email=ME, nonce=query["nonce"][0])
    world.issuer.codes["c"] = {"id_token": token}
    seen.append(client.get("/auth/callback", params={"code": "c", "state": query["state"][0]}))
    seen.append(client.get("/api/me"))
    seen.append(client.get("/"))
    assert world.issuer.posted and world.issuer.posted[0]["code_verifier"]
    for reply in seen:
        assert token not in reply.text  # type: ignore[attr-defined]
        assert token not in str(dict(reply.headers))  # type: ignore[attr-defined]
