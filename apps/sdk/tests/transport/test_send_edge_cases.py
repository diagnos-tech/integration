"""🇺🇸 `transport/_send.py`: signing without a live session fails loudly, and before any request leaves.

🇧🇷 `transport/_send.py`: assinar sem sessão viva falha alto, e antes de qualquer requisição sair.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable

import httpx
import pytest
from _tokens import parsed

from diagnos.crypto.secure import SecretBox
from diagnos.errors import SessionExpiredError
from diagnos.session.keyring import SessionKeys
from diagnos.transport.config import Settings
from diagnos.transport.http import VaultTransport

_TOKEN = parsed("ws_1")
_WIDGET_PATH = "/api/external/v1/workspaces/ws_1/widgets"


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    """🇺🇸 An `httpx.Client` wired to a `MockTransport` instead of a socket.

    🇧🇷 Um `httpx.Client` ligado a um `MockTransport` em vez de um socket.
    """
    return httpx.Client(transport=httpx.MockTransport(handler), base_url="https://vault.example.test")


def _time_response(request: httpx.Request) -> httpx.Response:
    """🇺🇸 The raw (unenveloped) shape `GET /time` answers with. 🇧🇷 A forma crua de `GET /time`."""
    assert request.method == "GET"
    return httpx.Response(200, json={"result": 1_700_000_000_000})


def _fresh_session_keys() -> SessionKeys:
    """🇺🇸 A session that will not expire mid-test. 🇧🇷 Uma sessão que não expira no meio do teste."""
    return SessionKeys(
        session_id="sess_1",
        sign_key=SecretBox.from_bytes(bytearray(secrets.token_bytes(32))),
        enc_key=SecretBox.from_bytes(bytearray(secrets.token_bytes(32))),
        expires_at=9_999_999_999,
    )


def _make_transport(
    *,
    handler: Callable[[httpx.Request], httpx.Response],
    session_keys: Callable[[], SessionKeys | None],
) -> VaultTransport:
    """🇺🇸 A `VaultTransport` whose only moving part is `session_keys`.

    🇧🇷 Um `VaultTransport` cuja única peça móvel é `session_keys`.
    """
    settings = Settings(token=_TOKEN, vault_url="https://vault.example.test")
    return VaultTransport(
        settings,
        _TOKEN,
        session_keys=session_keys,
        client=_client(handler),
        storage_client=_client(lambda r: httpx.Response(200)),
        sleep=lambda seconds: None,
    )


# -- _send_once: signing without a live session fails closed -------------------


def test_a_signed_call_with_no_session_keys_raises_session_expired_before_any_request() -> None:
    """🇺🇸 `session_keys()` returning `None` on a signed call raises `SessionExpiredError`, not a bare `401`.

    🇧🇷 `session_keys()` devolvendo `None` numa chamada assinada lança `SessionExpiredError`, não um `401` cru.
    """
    called = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["n"] += 1
        raise AssertionError("no request should ever be sent without a live session")

    transport = _make_transport(handler=handler, session_keys=lambda: None)

    with pytest.raises(SessionExpiredError):
        transport.get(_WIDGET_PATH, signed=True)

    assert called["n"] == 0
