"""🇺🇸 The token's session (spec §5): one signed `POST …/session` opens it, `POST …/session/lock` ends it.

The answer is real ciphertext: the session, sealed to the contract token's
own X25519 + ML-KEM-768 pair with the reference's AAD, by the independent
oracles of `_crypto.py` — so the contract proves the SDK
opens what the vault seals, and still never changes between runs. On the
provider side, the state `a service account token can open a session`
creates a real key and the request filter re-signs with it, so the vault
seals to that key instead; only the shapes here are pinned.

🇧🇷 A sessão do token (spec §5): um `POST …/session` assinado a abre, `POST …/session/lock` a encerra.

A resposta é ciphertext de verdade: a sessão, selada para o par X25519 +
ML-KEM-768 do próprio token do contrato com o AAD da referência, pelos
oráculos independentes de `_crypto.py` — então o contrato
prova que o SDK abre o que o cofre sela, e ainda assim nunca muda entre
rodadas. Do lado do provider, o state `a service account token can open a
session` cria uma chave de verdade e o filtro de requisição reassina com ela,
então o cofre sela para essa chave; aqui só as formas são travadas.
"""

from __future__ import annotations

import json

import pytest
from _trust import WORKSPACE_ID
from pact import Pact, match

from diagnos import CredentialRevokedError
from diagnos.session.keyring import Keyring
from diagnos.session.manager import SessionManager
from diagnos.session.token_session import open_token_session
from diagnos.transport.config import Settings

from _crypto import HYBRID_SEAL_INFO, b64url, fixed_bytes, seal_to
from _identity import identity_headers, token
from _wire import (
    EXTERNAL_PREFIX,
    SESSION_ID,
    declare_clock,
    failure,
    ok,
    path,
    sealed,
    session_keys,
    signed_headers,
    workspace_state,
)
from conftest import make_transport

EXPIRES_AT = 1_780_086_400
SESSION = f"{EXTERNAL_PREFIX}/workspaces/{WORKSPACE_ID}/session"
SESSION_PATTERN = rf"^{EXTERNAL_PREFIX}/workspaces/[^/]+/session$"
SESSION_EXPRESSION = f"{EXTERNAL_PREFIX}/workspaces/${{workspace_id}}/session"


def _opened() -> dict[str, object]:
    """🇺🇸 `OpenServiceAccountSessionResponse`, sealed to the contract token for real. 🇧🇷 Selada de verdade."""
    contract = token()
    pair = contract.keypair()
    plaintext = json.dumps(
        {
            "session_id": SESSION_ID,
            "sign_key": b64url(fixed_bytes("session/sign-key")),
            "enc_key": b64url(fixed_bytes("session/enc-key")),
            "expires_at": EXPIRES_AT,
        },
        separators=(",", ":"),
    ).encode()
    aad = f"diagnos-sa-session-v1:{WORKSPACE_ID}:{contract.key_id}".encode()
    sealed_session = seal_to(
        pair.x25519_public, pair.mlkem768_public, plaintext, aad, info=HYBRID_SEAL_INFO, label="token/session"
    )
    return {
        "session_id": match.str(SESSION_ID),
        "expires_at": match.int(EXPIRES_AT),
        "sealed_session": sealed(sealed_session),
    }


def _declare_session(pact: Pact, *, state: str, description: str, status: int, body: dict[str, object]) -> None:
    """🇺🇸 `POST …/session`: no body, only the token's signature, answering `body`.

    🇧🇷 `POST …/session`: sem corpo, só a assinatura do token, respondendo `body`.
    """
    name, params = workspace_state(state)
    (
        pact.upon_receiving(description)
        .given(name, params)
        .with_request("POST", path(SESSION, pattern=SESSION_PATTERN, expression=SESSION_EXPRESSION))
        .with_headers(identity_headers())
        .will_respond_with(status)
        .with_body(body, content_type="application/json")
    )


def test_the_token_opens_a_session(pact: Pact) -> None:
    """🇺🇸 One signed POST; the SDK opens the sealed session with the token's own pair.

    🇧🇷 Um POST assinado; o SDK abre a sessão selada com o próprio par do token.
    """
    declare_clock(pact)
    _declare_session(
        pact,
        state="a service account token can open a session",
        description="an SDK process opens a session with its service account token",
        status=201,
        body=ok(_opened()),
    )

    contract = token()
    with pact.serve() as server:
        session = open_token_session(make_transport(str(server.url), signed=False), contract, contract.keypair())

    assert (session.session_id, session.expires_at) == (SESSION_ID, EXPIRES_AT)
    assert bytes(session.sign_key.reveal()) == fixed_bytes("session/sign-key")


def test_a_revoked_token_cannot_open_a_session(pact: Pact) -> None:
    """🇺🇸 `401 CredentialKeyRevoked` becomes `CredentialRevokedError`, saying to ask an admin for a new token.

    🇧🇷 `401 CredentialKeyRevoked` vira `CredentialRevokedError`, dizendo para criar um token novo.
    """
    declare_clock(pact)
    _declare_session(
        pact,
        state="the service account's key was revoked",
        description="an SDK process opens a session with a revoked service account token",
        status=401,
        body=failure("CredentialKeyRevoked"),
    )

    contract = token()
    with pact.serve() as server, pytest.raises(CredentialRevokedError, match="Ask a workspace admin for a new token"):
        open_token_session(make_transport(str(server.url), signed=False), contract, contract.keypair())


def test_lock_ends_the_tokens_session_on_its_workspace_route(pact: Pact) -> None:
    """🇺🇸 `lock()` sends a signed `POST …/workspaces/{ws}/session/lock`.

    `SessionManager.lock()` is best-effort and swallows errors, so the
    request itself is asserted by Pact: every interaction must have been
    matched when `serve()` exits.

    🇧🇷 `lock()` manda um `POST …/workspaces/{ws}/session/lock` assinado.

    `SessionManager.lock()` é best-effort e engole erros, então a requisição
    em si é conferida pelo Pact: toda interação precisa ter sido casada
    quando `serve()` sai.
    """
    declare_clock(pact)
    name, params = workspace_state("an SDK session is active")
    (
        pact.upon_receiving("an SDK process ends the session of its service account token")
        .given(name, params)
        .with_request(
            "POST",
            path(
                f"{SESSION}/lock",
                pattern=rf"^{EXTERNAL_PREFIX}/workspaces/[^/]+/session/lock$",
                expression=f"{SESSION_EXPRESSION}/lock",
            ),
        )
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body({"success": True}, content_type="application/json")
    )

    with pact.serve() as server:
        transport = make_transport(str(server.url))
        contract = token()
        manager = SessionManager(Settings(token=contract, vault_url=str(server.url)), contract, transport)
        manager._keyring = Keyring(session=session_keys())  # noqa: SLF001 — a session opened earlier
        manager.lock()
