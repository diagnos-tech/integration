"""🇺🇸 The session the token opens by itself: one POST signed by the token alone, a seal bound by its AAD.

A fake vault seals real material to the token's own X25519 + ML-KEM-768
pair, so every test exercises the enclave opening the seal, not a mock.

🇧🇷 A sessão que o token abre sozinho: um POST assinado só pelo token, um selo preso pelo AAD.

Um cofre falso sela material de verdade para o próprio par X25519 +
ML-KEM-768 do token, então todo teste exercita o enclave abrindo o selo, não um
mock.
"""

from __future__ import annotations

from typing import Any

import pytest
from _token_vault import FAR_FUTURE, session_answer
from _tokens import parsed

from diagnos.errors import CryptoError, ProtocolError
from diagnos.session.token_session import lock_path, open_token_session, session_path
from diagnos.transport.service_token import DiagnosToken


class _Vault:
    """🇺🇸 `transport.post` for the session route, recording what was asked. 🇧🇷 `transport.post` da rota de sessão."""

    def __init__(self, token: DiagnosToken, **answer: Any) -> None:
        """🇺🇸 Answers built for `token`. 🇧🇷 Respostas montadas para `token`."""
        self.token = token
        self.answer = answer
        self.posts: list[tuple[str, bool]] = []

    def post(self, path: str, *, json: Any | None = None, signed: bool = True) -> Any:
        """🇺🇸 The sealed session; the route takes no body. 🇧🇷 A sessão selada; a rota não tem corpo."""
        assert json is None
        self.posts.append((path, signed))
        return session_answer(self.token, **self.answer)


def test_one_post_without_a_session_hmac_opens_the_session() -> None:
    """🇺🇸 `signed=False`, because no session exists yet; the keys come out of the seal.

    🇧🇷 `signed=False`, porque ainda não existe sessão; as chaves saem do selo.
    """
    token = parsed("wsSes")
    vault = _Vault(token)
    session = open_token_session(vault, token, token.keypair())  # type: ignore[arg-type]
    assert vault.posts == [("/api/external/v1/workspaces/wsSes/session", False)]
    assert session_path("wsSes") == vault.posts[0][0]
    assert lock_path("wsSes") == "/api/external/v1/workspaces/wsSes/session/lock"
    assert (session.session_id, session.expires_at) == ("ses_1", FAR_FUTURE)
    assert len(session.sign_key) == len(session.enc_key) == 32


def test_a_seal_bound_to_another_key_does_not_open() -> None:
    """🇺🇸 Same recipient, AAD of another `key_id`: a swapped seal never opens. 🇧🇷 Selo trocado nunca abre."""
    token = parsed()
    vault = _Vault(token, aad_key_id="svc_" + "0" * 32)
    with pytest.raises(CryptoError):
        open_token_session(vault, token, token.keypair())  # type: ignore[arg-type]


def test_a_session_id_beside_the_seal_must_agree_with_the_one_inside() -> None:
    """🇺🇸 The authenticated id wins; a disagreeing copy is a protocol error. 🇧🇷 Divergir do id selado é erro."""
    token = parsed()
    with pytest.raises(ProtocolError, match="disagrees"):
        open_token_session(_Vault(token, beside="ses_other"), token, token.keypair())  # type: ignore[arg-type]
