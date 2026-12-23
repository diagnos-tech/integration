"""🇺🇸 `Diagnos`: what it wires together when a caller does *not* pass `transport`/`session` at all.

Split out of `test_client.py` (its ~400-line convention) — this file is
specifically about the construction branch `Diagnos.__init__` takes when
`transport`/`session` stay `None`: a real `VaultTransport`/`SessionManager`
get built. None of this makes a network call at construction time, so it is safe to
build against the default (production) `vault_url`.

🇧🇷 `Diagnos`: o que ele conecta quando quem chama *não* passa
`transport`/`session` nenhum.

Separado de `test_client.py` (a convenção de ~400 linhas do pacote) — este
arquivo é especificamente sobre o ramo de construção que `Diagnos.__init__`
segue quando `transport`/`session` ficam `None`: um `VaultTransport`/
`SessionManager` de verdade são construídos. Nada disso faz chamada de rede na
construção, então é seguro construir contra o `vault_url` padrão (produção).
"""

from __future__ import annotations

import httpx
from _tokens import parsed

from diagnos.client import Diagnos
from diagnos.crypto.secure import SecretBox
from diagnos.session.keyring import Keyring, SessionKeys
from diagnos.session.manager import SessionManager
from diagnos.transport.config import Settings
from diagnos.transport.http import VaultTransport


def _settings() -> Settings:
    """🇺🇸 `Settings` with a valid token for `ws_1`. 🇧🇷 `Settings` com um token válido para `ws_1`."""
    return Settings(token=parsed("ws_1"))


def test_current_session_keys_callback_reaches_the_live_session() -> None:
    """🇺🇸 The bound `_current_session_keys` callback wired into a real `VaultTransport` signs from the session.

    Every other test in this file either checks types only or never sends a
    signed request, so `Diagnos._current_session_keys` — the private
    callback `VaultTransport(session_keys=...)` actually polls — never runs.
    This test builds the real default transport (`transport=None`) and
    swaps only its inner `httpx.Client` for a `MockTransport`, so a signed
    `GET` exercises the callback exactly as production does.

    🇧🇷 O callback `_current_session_keys`, ligado a um `VaultTransport` de
    verdade, assina a partir da sessão.

    Todo outro teste deste arquivo ou só confere tipos ou nunca manda uma
    requisição assinada, então `Diagnos._current_session_keys` — o callback
    privado que `VaultTransport(session_keys=...)` de fato consulta — nunca
    roda. Este teste constrói o transporte padrão de verdade
    (`transport=None`) e troca só o `httpx.Client` interno dele por um
    `MockTransport`, para um `GET` assinado exercitar o callback exatamente
    como em produção.
    """
    keyring = Keyring(
        session=SessionKeys(
            session_id="sess_1",
            sign_key=SecretBox.random(32),
            enc_key=SecretBox.random(32),
            expires_at=9_999_999_999,
        ),
        group_keys={},
    )

    class _UnlockedSession:
        def session_keys(self) -> SessionKeys:
            return keyring.session

    vault = Diagnos(settings=_settings(), session=_UnlockedSession())  # type: ignore[arg-type]
    seen_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/time":
            return httpx.Response(200, json={"result": 1_700_000_000_000})
        seen_headers.update(request.headers)
        return httpx.Response(
            200,
            json={"success": True, "status": "success", "status_code": 200, "result": {"ok": True}, "docs": "d"},
        )

    vault._transport._client = httpx.Client(  # noqa: SLF001 — swapping the real client for a mock one
        transport=httpx.MockTransport(handler), base_url="https://vault.example.test"
    )

    try:
        result = vault._transport.get(f"/api/external/v1/workspaces/{vault.workspace_id}/widgets")  # noqa: SLF001
    finally:
        vault.close()

    assert result == {"ok": True}
    # 🇺🇸/🇧🇷 signed with the fake session's own key · assinado com a chave da sessão falsa
    assert "x-signature-hmac" in seen_headers


def test_default_wiring_builds_a_real_transport_and_session_manager() -> None:
    """🇺🇸 Without `transport`/`session`, `Diagnos` builds a real `VaultTransport`/`SessionManager`.

    🇧🇷 Sem `transport`/`session`, `Diagnos` constrói um `VaultTransport`/`SessionManager` de verdade.
    """
    vault = Diagnos(settings=_settings())
    try:
        assert isinstance(vault._transport, VaultTransport)  # noqa: SLF001
        assert isinstance(vault._session, SessionManager)  # noqa: SLF001
    finally:
        vault.close()
