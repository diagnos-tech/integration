"""🇺🇸 What the vault answers to a token opening its session, built for real over a `TrustWorld`.

The session JSON is sealed with the SDK's `seal_hybrid` to the token's
X25519 + ML-KEM-768 public keys, under the AAD the reference fixes; the log,
the roster and the group keys come from the world. Whoever uses this
exercises the enclave opening seals and the trust checks, not a mock of them.

🇧🇷 O que o cofre responde a um token que abre a sessão, montado de verdade sobre um `TrustWorld`.

O JSON da sessão é selado com o `seal_hybrid` do SDK para as públicas X25519 +
ML-KEM-768 do token, sob o AAD que a referência fixa; o log, o rol e as
chaves de grupo vêm do mundo. Quem usa isto exercita o enclave abrindo selos e
as checagens de confiança, não um mock delas.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from collections.abc import Callable
from typing import Any

import httpx
from _trust_world import TrustWorld

from diagnos.crypto.encoding import b64url_decode, b64url_encode
from diagnos.crypto.hybrid import seal_hybrid
from diagnos.session.keyring import Keyring
from diagnos.session.manager import SessionManager
from diagnos.session.token_session import session_aad
from diagnos.transport.config import Settings
from diagnos.transport.http import VaultTransport
from diagnos.transport.service_token import DiagnosToken

Tamper = Callable[[httpx.Request], httpx.Response | None]
FAR_FUTURE = 4_000_000_000


def session_answer(
    token: DiagnosToken,
    *,
    session_id: str = "ses_1",
    beside: str | None = None,
    aad_key_id: str | None = None,
    expires_at: int = FAR_FUTURE,
) -> dict[str, Any]:
    """🇺🇸 `POST …/session`'s result; `beside` is the session id outside the seal, `aad_key_id` a wrong place.

    🇧🇷 O resultado de `POST …/session`; `beside` é o id fora do selo, `aad_key_id` um lugar errado.
    """
    inner = {
        "session_id": session_id,
        "sign_key": b64url_encode(secrets.token_bytes(32)),
        "enc_key": b64url_encode(secrets.token_bytes(32)),
        "expires_at": expires_at,
    }
    keys = token.public_keys
    aad = session_aad(token.workspace_id, aad_key_id or token.key_id)
    sealed = seal_hybrid(
        b64url_decode(keys["x25519"]), b64url_decode(keys["ml_kem_768"]), json.dumps(inner).encode(), aad
    )
    return {"session_id": beside or session_id, "expires_at": expires_at, "sealed_session": sealed.to_dict()}


def success(result: object, status: int = 200) -> httpx.Response:
    """🇺🇸 The vault's success envelope. 🇧🇷 O envelope de sucesso do cofre."""
    return httpx.Response(status, json={"success": True, "status": "success", "status_code": status, "result": result})


def failure(code: str, status: int, details: dict[str, Any] | None = None) -> httpx.Response:
    """🇺🇸 The vault's error envelope. 🇧🇷 O envelope de erro do cofre."""
    error = {"code": code, "message": code, "trace_id": None, **({"details": details} if details else {})}
    return httpx.Response(status, json={"success": False, "status": "fail", "status_code": status, "errors": [error]})


class SessionVault:
    """🇺🇸 The session and trust routes over one `TrustWorld`; `None` for any other path.

    🇧🇷 As rotas de sessão e de confiança sobre um `TrustWorld`; `None` para qualquer outro path.
    """

    def __init__(self, world: TrustWorld) -> None:
        """🇺🇸 Counts what is opened and locked. 🇧🇷 Conta o que é aberto e travado."""
        self.world = world
        self.opened = 0
        self.locked = 0
        self.calls: list[str] = []
        self.expires_at = FAR_FUTURE

    def handle(self, request: httpx.Request) -> httpx.Response | None:
        """🇺🇸 Answers a session or trust route. 🇧🇷 Responde uma rota de sessão ou de confiança."""
        if request.url.path == "/time":
            return httpx.Response(200, json={"result": 1_700_000_000_000})
        base = f"/api/external/v1/workspaces/{self.world.workspace_id}"
        path = request.url.path.removeprefix(base)
        self.calls.append(f"{request.method} {path}")
        if path == "/session" and request.method == "POST":
            self.opened += 1
            answer = session_answer(self.world.token, session_id=f"ses_{self.opened}", expires_at=self.expires_at)
            return success(answer, 201)
        if path == "/session/lock":
            self.locked += 1
            return success({"locked": True})
        if path == "/member-keys":
            return success(self.world.member_keys(int(request.url.params.get("after_seq", 0))))
        if match := re.fullmatch(r"/trust/roster/([\w-]+)", path):
            roster = self.world.rosters.get(match[1])
            return success(roster) if roster else failure("RosterNotFound", 404)
        if match := re.fullmatch(r"/security-groups/([\w-]+)/generations", path):
            below = request.url.params.get("below")
            return success(self.world.generations_page(match[1], int(below) if below else None))
        self.calls.pop()
        return None


class Bench:
    """🇺🇸 A world, its vault and a live manager; `tamper` may answer a request first. 🇧🇷 Um mundo e o cofre dele."""

    def __init__(self, tamper: Tamper | None = None, now: Callable[[], float] = time.time) -> None:
        """🇺🇸 Nothing is opened until `unlock`. 🇧🇷 Nada é aberto até `unlock`."""
        self.world = TrustWorld()
        self.vault = SessionVault(self.world)
        self.tamper = tamper
        settings = Settings(token=self.world.token, vault_url="https://vault.example.test", harden_process=False)
        client = httpx.Client(transport=httpx.MockTransport(self._handle), base_url=settings.vault_url)
        self.transport = VaultTransport(
            settings,
            self.world.token,
            session_keys=lambda: self.manager.session_keys(),
            on_session_lost=lambda: self.manager.reopen(),
            client=client,
            sleep=lambda _seconds: None,
        )
        self.manager = SessionManager(settings, self.world.token, self.transport, now=now)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if self.tamper is not None and (answer := self.tamper(request)) is not None:
            return answer
        answer = self.vault.handle(request)
        assert answer is not None, request.url.path
        return answer

    def unlock(self) -> Keyring:
        """🇺🇸 The live keyring. 🇧🇷 O chaveiro vivo."""
        return self.manager.unlock()

    def raw(self, group: str, generation: int = 0) -> bytes:
        """🇺🇸 The clear key of a generation. 🇧🇷 A chave em claro de uma geração."""
        return self.world.generations[group][generation - 1].raw
