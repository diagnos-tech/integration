"""🇺🇸 Opening a session with the token (PROTOCOL §5): one signed request, no pairing, no human in the loop.

`POST /api/external/v1/workspaces/{workspace_id}/session` carries only the
token's hybrid signature (RFC 9421) — no session exists yet, so there is no
session HMAC. The vault answers with the session's HMAC and AES keys sealed
to the token's X25519 + ML-KEM-768 pair, opened here inside the enclave. The
seal's AAD binds it to the workspace and the key, so a seal swapped in the
vault's database fails to open instead of handing over the wrong session.
The group keys come next, from `session/key_source.py`.

🇧🇷 Abrir uma sessão com o token (PROTOCOL §5): uma requisição assinada, sem pareamento, sem pessoa no meio.

`POST /api/external/v1/workspaces/{workspace_id}/session` leva só a
assinatura híbrida do token (RFC 9421) — ainda não existe sessão, então não
há HMAC de sessão. O cofre responde com as chaves HMAC e AES da sessão
seladas para o par X25519 + ML-KEM-768 do token, abertas aqui dentro do
enclave. O AAD do selo o amarra ao workspace e à chave, então um selo trocado
no banco do cofre deixa de abrir em vez de entregar a sessão errada. As
chaves de grupo vêm depois, de `session/key_source.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from diagnos.crypto.hybrid import HybridKeyPair, HybridSealed
from diagnos.errors import ProtocolError
from diagnos.session.keyring import SessionKeys

# 🇺🇸 Type-only: `diagnos.transport` imports `diagnos.session.keyring` at import time.
# 🇧🇷 Só de tipo: `diagnos.transport` importa `diagnos.session.keyring` no import.
if TYPE_CHECKING:
    from diagnos.transport.http import VaultTransport
    from diagnos.transport.service_token import DiagnosToken

SESSION_AAD_PREFIX: Final = "diagnos-sa-session-v1"


def session_path(workspace_id: str) -> str:
    """🇺🇸 The route that opens a session. 🇧🇷 A rota que abre uma sessão."""
    return f"/api/external/v1/workspaces/{workspace_id}/session"


def lock_path(workspace_id: str) -> str:
    """🇺🇸 The route that ends one. 🇧🇷 A rota que encerra uma."""
    return f"{session_path(workspace_id)}/lock"


def session_aad(workspace_id: str, key_id: str) -> str:
    """🇺🇸 `diagnos-sa-session-v1:<workspace_id>:<key_id>`. 🇧🇷 O AAD do selo da sessão."""
    return f"{SESSION_AAD_PREFIX}:{workspace_id}:{key_id}"


def open_token_session(transport: VaultTransport, token: DiagnosToken, keypair: HybridKeyPair) -> SessionKeys:
    """🇺🇸 Ask the vault for a session and open what it sealed; `keypair` is the token's (`token.keypair()`).

    `signed=False`: there is no session HMAC before the session exists. The
    token's own signature, on every request, is what authenticates this one.
    The session id and expiry are read from inside the seal — the copies
    beside it are only for scheduling — and must agree with them.

    🇧🇷 Pede uma sessão ao cofre e abre o que ele selou; `keypair` é o do token (`token.keypair()`).

    `signed=False`: não há HMAC de sessão antes de a sessão existir. A própria
    assinatura do token, em toda requisição, é o que autentica esta. O id e a
    validade da sessão são lidos de dentro do selo — as cópias ao lado servem
    só para agendar — e precisam concordar com eles.
    """
    result = transport.post(session_path(token.workspace_id), signed=False)
    payload = HybridSealed.from_dict(result["sealed_session"])
    opened = keypair.open_session(payload, session_aad(token.workspace_id, token.key_id))
    session = SessionKeys(
        session_id=opened.session_id, sign_key=opened.sign_key, enc_key=opened.enc_key, expires_at=opened.expires_at
    )
    if result.get("session_id", opened.session_id) != opened.session_id:
        session.zeroize()
        raise ProtocolError(
            "🇺🇸 the vault's session id disagrees with the sealed one. 🇧🇷 o id de sessão do cofre discorda do selado."
        )
    return session
