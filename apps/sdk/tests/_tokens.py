"""🇺🇸 Tokens minted inside the tests — fixtures from fresh random bytes, never a real secret.

🇧🇷 Tokens criados dentro dos testes — fixtures de bytes aleatórios novos, nunca um segredo de verdade.
"""

from __future__ import annotations

import secrets

from diagnos.crypto.encoding import b64url_encode
from diagnos.crypto.secure import SecretBox
from diagnos.crypto.token_keys import encode_token
from diagnos.transport.service_token import DiagnosToken


def mint(
    workspace_id: str = "wsTest", *, seed: bytes | None = None, key_id: str | None = None, identity: str | None = None
) -> str:
    """🇺🇸 The text of a fresh token for `workspace_id`; `identity` is the workspace's digest it is anchored to.

    🇧🇷 O texto de um token novo para `workspace_id`; `identity` é o digest do workspace em que ele se ancora.
    """
    raw = seed if seed is not None else secrets.token_bytes(32)
    anchor = identity or b64url_encode(secrets.token_bytes(32))
    box = SecretBox.from_bytes(bytearray(raw))
    return encode_token(key_id or f"svc_{secrets.token_hex(16)}", box, anchor, workspace_id)


def parsed(workspace_id: str = "wsTest") -> DiagnosToken:
    """🇺🇸 A fresh token, already parsed. 🇧🇷 Um token novo, já lido."""
    return DiagnosToken.parse(mint(workspace_id), source="test")
