"""Sign-in with Microsoft Entra ID: the OIDC authorisation-code flow with PKCE (SPEC-005-R1).

Verified before anyone is let in: the signature (against the issuer's published keys), the
issuer, the audience (our client id), the expiry, and the nonce we sent. The ID token is used
once, to learn who signed in, and then dropped: the gateway keeps no token at all."""

from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import urlencode

import httpx
import jwt

from thalam_gateway.sessions import Identity, Sessions
from thalam_gateway.settings import Settings


class SignInRefused(Exception):
    """A plain reason for the page. Never carries a token."""


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class Oidc:
    def __init__(self, settings: Settings, http: httpx.Client, sessions: Sessions,
                 authority: str = "https://login.microsoftonline.com") -> None:
        self._s, self._http, self._sessions = settings, http, sessions
        self._meta_url = f"{authority}/{settings.tenant}/v2.0/.well-known/openid-configuration"
        self._meta: dict[str, str] | None = None
        self._keys: jwt.PyJWKSet | None = None

    def _discover(self) -> dict[str, str]:
        if self._meta is None:
            reply = self._http.get(self._meta_url)
            reply.raise_for_status()
            self._meta = dict(reply.json())
        return self._meta

    def _signing_key(self, token: str) -> jwt.PyJWK:
        kid = jwt.get_unverified_header(token).get("kid", "")
        for attempt in range(2):  # a rotated key is fetched once more
            if self._keys is None or attempt == 1:
                reply = self._http.get(self._discover()["jwks_uri"])
                reply.raise_for_status()
                self._keys = jwt.PyJWKSet.from_dict(reply.json())
            try:
                return self._keys[kid]
            except KeyError:
                continue
        raise SignInRefused("the sign-in key is unknown")

    def start(self) -> str:
        verifier = secrets.token_urlsafe(48)
        nonce = secrets.token_urlsafe(24)
        state = self._sessions.begin(verifier, nonce)
        query = urlencode({
            "client_id": self._s.client_id, "response_type": "code",
            "scope": "openid profile email", "redirect_uri": self._s.redirect_uri,
            "response_mode": "query", "state": state, "nonce": nonce,
            "code_challenge": _challenge(verifier), "code_challenge_method": "S256"})
        return f"{self._discover()['authorization_endpoint']}?{query}"

    def finish(self, code: str, state: str) -> Identity:
        pending = self._sessions.take_pending(state)
        if pending is None:
            raise SignInRefused("the sign-in expired or was not started here")
        try:
            reply = self._http.post(self._discover()["token_endpoint"], data={
                "grant_type": "authorization_code", "code": code,
                "redirect_uri": self._s.redirect_uri, "client_id": self._s.client_id,
                "client_secret": self._s.client_secret, "code_verifier": pending.verifier})
        except httpx.HTTPError as exc:
            raise SignInRefused("the sign-in service could not be reached") from exc
        if reply.status_code != 200:
            raise SignInRefused("the sign-in was refused")
        token = str(reply.json().get("id_token", ""))
        try:
            claims = jwt.decode(token, self._signing_key(token).key, algorithms=["RS256"],
                                audience=self._s.client_id, issuer=self._discover()["issuer"],
                                options={"require": ["exp", "iss", "aud", "nonce"]})
        except (jwt.PyJWTError, httpx.HTTPError) as exc:
            raise SignInRefused("the sign-in could not be verified") from exc
        if claims.get("nonce") != pending.nonce or not claims.get("oid"):
            raise SignInRefused("the sign-in could not be verified")
        login = str(claims.get("preferred_username") or claims.get("email") or "").lower()
        return Identity(str(claims["oid"]), login, str(claims.get("name", "")))
