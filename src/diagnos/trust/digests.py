"""🇺🇸 The hashes that tie the trust log together, each under its own domain (PROTOCOL §6).

🇧🇷 Os hashes que amarram o log de confiança, cada um sob o próprio domínio (PROTOCOL §6).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from diagnos import _secure
from diagnos.crypto.canonical import AD_VERSION, body_digest, canonical, digest
from diagnos.crypto.encoding import b64url_encode
from diagnos.crypto.secure import SecretBox

# 🇺🇸 A token's bundle never changes: a new key is a new token. 🇧🇷 O pacote de um token não muda: chave nova, token novo.
_BUNDLE_VERSION: Final = "1"


def identity_digest(workspace_id: str, identity: Mapping[str, str]) -> str:
    """🇺🇸 The workspace's fingerprint, as the token carries it; the workspace id inside makes a clone detectable.

    🇧🇷 A impressão digital do workspace, como o token a leva; o id do workspace dentro torna um clone detectável.
    """
    keys = (identity["ed25519"], identity["ml_dsa_65"], identity["x25519"], identity["ml_kem_768"])
    return digest("workspace-identity", AD_VERSION, workspace_id, *keys)


def bundle_digest(key_id: str, public_keys: Mapping[str, str]) -> str:
    """🇺🇸 The digest of this token's own four public keys, as the roster lists it.

    🇧🇷 O digest das quatro chaves públicas deste token, como o rol o lista.
    """
    keys = (public_keys["x25519"], public_keys["ed25519"], public_keys["ml_kem_768"], public_keys["ml_dsa_65"])
    return digest("key-bundle", AD_VERSION, key_id, *keys, _BUNDLE_VERSION)


def entry_digest(workspace_id: str, body: Mapping[str, Any]) -> str:
    """🇺🇸 The hash an entry is signed and chained by; `signatures` stays out, it is what they sign.

    🇧🇷 O hash pelo qual uma entrada é assinada e encadeada; `signatures` fica fora, é o que elas assinam.
    """
    unsigned = {name: value for name, value in body.items() if name != "signatures"}
    fields = (AD_VERSION, workspace_id, str(body["seq"]), body["prev_hash"] or "")
    return body_digest("trust-log-entry", fields, unsigned)


def roster_digest(workspace_id: str, roster: Mapping[str, Any]) -> str:
    """🇺🇸 The only thing that vouches for a roster: the log signs this digest. 🇧🇷 O único aval de um rol."""
    return body_digest("roster", (AD_VERSION, workspace_id), dict(roster))


def entry_transcript(workspace_id: str, seq: int, entry_hash: str) -> bytes:
    """🇺🇸 The bytes every signature of an entry covers. 🇧🇷 Os bytes que toda assinatura de uma entrada cobre."""
    return canonical("trust-log-entry", AD_VERSION, workspace_id, str(seq), entry_hash)


def group_commitment(key: SecretBox, workspace_id: str, group_id: str, key_id: str) -> str:
    """🇺🇸 What the log says a group key must hash to: whoever seals a different key is caught here.

    🇧🇷 O resumo que o log diz que uma chave de grupo tem: quem selar outra chave é pego aqui.
    """
    return b64url_encode(_secure.vault_mac(key, canonical("group-key-commitment", workspace_id, group_id, key_id)))
