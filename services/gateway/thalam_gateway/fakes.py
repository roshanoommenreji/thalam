"""A stand-in for Entra, so tests prove the real verification code with no network and no bypass."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

TENANT = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
CLIENT = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
HOST = "https://login.example.test"
ISSUER = f"{HOST}/{TENANT}/v2.0"


class FakeIssuer:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.codes: dict[str, dict[str, Any]] = {}  # code -> what the token endpoint will mint
        self.posted: list[dict[str, str]] = []  # every form the token endpoint received
        jwk = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update(kid="k1", use="sig", alg="RS256")
        self.jwks = {"keys": [jwk]}

    def mint(self, *, oid: str, email: str, nonce: str, aud: str = CLIENT, iss: str = ISSUER,
             exp_in: int = 600, key: Any = None) -> str:
        now = int(time.time())
        claims = {"iss": iss, "aud": aud, "iat": now, "exp": now + exp_in, "nonce": nonce,
                  "oid": oid, "preferred_username": email, "name": "Test User"}
        return jwt.encode(claims, key or self.key, algorithm="RS256", headers={"kid": "k1"})

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith("/.well-known/openid-configuration"):
                return httpx.Response(200, json={
                    "issuer": ISSUER, "jwks_uri": f"{HOST}/keys",
                    "authorization_endpoint": f"{HOST}/{TENANT}/oauth2/v2.0/authorize",
                    "token_endpoint": f"{HOST}/{TENANT}/oauth2/v2.0/token"})
            if path == "/keys":
                return httpx.Response(200, json=self.jwks)
            if path.endswith("/token"):
                from urllib.parse import parse_qsl
                form = dict(parse_qsl(request.content.decode()))
                self.posted.append(form)
                ready = self.codes.pop(form.get("code", ""), None)
                if ready is None or not form.get("code_verifier"):
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(200, json={"id_token": ready["id_token"],
                                                 "access_token": "unused", "token_type": "Bearer"})
            return httpx.Response(404)

        return httpx.MockTransport(handle)
