"""🇺🇸 The contract workspace's trust: its identity, its owner, one group key, the log and the roster — always the same.

`member-keys` hands the SDK a signed log and sealed keys, and the SDK opens
nothing until all of it checks out. So the example in the contract has to be
a real founding entry, signed with the hybrid pair of an identity and an
owner made from fixed labels (`fixed_bytes`), with ML-DSA in its
deterministic variant. The digests come from `diagnos.trust.digests`, which
the vault's own `trust-log.json` vector pins.

🇧🇷 A confiança do workspace do contrato: identidade, dono, uma chave de grupo, o log e o rol — sempre os mesmos.

O `member-keys` entrega ao SDK um log assinado e chaves seladas, e o SDK não
abre nada até tudo conferir. Então o exemplo no contrato precisa ser uma
entrada de fundação de verdade, assinada com o par híbrido de uma identidade
e de um dono feitos de rótulos fixos (`fixed_bytes`), com o ML-DSA na variante
determinística. Os digests vêm de `diagnos.trust.digests`, que o vetor
`trust-log.json` do próprio cofre trava.
"""

from __future__ import annotations

from typing import Any, Final

from diagnos.crypto.secure import SecretBox
from diagnos.crypto.token_keys import TokenKeys
from diagnos.trust.digests import (
    bundle_digest,
    entry_digest,
    entry_transcript,
    group_commitment,
    identity_digest,
    roster_digest,
)

from _crypto import b64url, canonical, fixed_bytes, seal_to

WORKSPACE_ID: Final = "ws-contract"
GROUP_ID: Final = "sg-contract"
GROUP_KEY: Final = fixed_bytes("group/key")
GROUP_KEY_ID: Final = "group-key-contract"
OWNER_ID: Final = "owner-contract"
CREATED_AT: Final = "2026-09-01T12:00:00.000Z"


def _keys(label: str) -> TokenKeys:
    """🇺🇸 A signing pair from a fixed label. 🇧🇷 Um par de assinatura de um rótulo fixo."""
    return TokenKeys.from_seed(SecretBox.from_bytes(bytearray(fixed_bytes(label))))


_IDENTITY: Final = _keys("trust/identity")
_OWNER: Final = _keys("trust/owner")


def _public(keys: TokenKeys) -> dict[str, str]:
    """🇺🇸 The four public keys. 🇧🇷 As quatro públicas."""
    return {
        "x25519": b64url(keys.x25519_public),
        "ed25519": b64url(keys.ed25519_public),
        "ml_kem_768": b64url(keys.mlkem768_public),
        "ml_dsa_65": b64url(keys.mldsa65_public),
    }


ANCHOR: Final = identity_digest(WORKSPACE_ID, _public(_IDENTITY))
"""🇺🇸 The identity digest the contract token carries. 🇧🇷 O digest da identidade que o token do contrato leva."""


def _owner() -> dict[str, str]:
    """🇺🇸 The owner as the log lists them. 🇧🇷 O dono como o log o lista."""
    public = _public(_OWNER)
    digest = bundle_digest(OWNER_ID, public)
    return {
        "member_id": OWNER_ID,
        "bundle_digest": digest,
        "ed25519": public["ed25519"],
        "ml_dsa_65": public["ml_dsa_65"],
    }


def roster(key_id: str, public_keys: dict[str, str]) -> dict[str, Any]:
    """🇺🇸 The owner and the service account's key. 🇧🇷 O dono e a chave da conta de serviço."""
    return {
        "entries": [
            {
                "recipient_id": OWNER_ID,
                "member_id": OWNER_ID,
                "kind": "person",
                "role": "admin",
                "bundle_digest": _owner()["bundle_digest"],
                "groups": [GROUP_ID],
            },
            {
                "recipient_id": key_id,
                "member_id": "service-account-contract",
                "kind": "service_account_key",
                "role": "member",
                "bundle_digest": bundle_digest(key_id, public_keys),
                "groups": [GROUP_ID],
                "capabilities": ["patients.view"],
            },
        ],
        "link_uses": {},
    }


def founding_entry(roster_body: dict[str, Any]) -> dict[str, Any]:
    """🇺🇸 The log's first entry, pointing at `roster_body` and signed by identity and owner.

    🇧🇷 A primeira entrada do log, apontando para `roster_body` e assinada pela identidade e pelo dono.
    """
    commitment = group_commitment(SecretBox.from_bytes(bytearray(GROUP_KEY)), WORKSPACE_ID, GROUP_ID, GROUP_KEY_ID)
    entry: dict[str, Any] = {
        "seq": 1,
        "prev_hash": None,
        "kind": "genesis",
        "epoch": 1,
        "reason": "workspace_created",
        "created_at": CREATED_AT,
        "admins": [_owner()],
        "identity": _public(_IDENTITY),
        "owner": _owner(),
        "roster": {"digest": roster_digest(WORKSPACE_ID, roster_body)},
        "groups": {GROUP_ID: {"generation": 1, "key_id": GROUP_KEY_ID, "commitment": commitment}},
        "links": {},
    }
    transcript = entry_transcript(WORKSPACE_ID, 1, entry_digest(WORKSPACE_ID, entry))
    signers = {"identity_current": _IDENTITY, "owner": _OWNER}
    signatures = {name: b64url(keys.sign_transcript(transcript, deterministic=True)) for name, keys in signers.items()}
    return {**entry, "signatures": signatures}


def member_key(key_id: str, public_keys: dict[str, str], x25519: bytes, mlkem768: bytes) -> dict[str, Any]:
    """🇺🇸 The group's key sealed to the contract token, by the oracle of `_crypto.py`.

    🇧🇷 A chave do grupo selada para o token do contrato, pelo oráculo de `_crypto.py`.
    """
    digest = bundle_digest(key_id, public_keys)
    place = canonical("ad/group-key-seal", "v1", WORKSPACE_ID, GROUP_ID, "1", GROUP_KEY_ID, key_id, digest)
    info = f"diagnos/v1/group-key-seal/{digest}".encode()
    return {
        "workspace_id": WORKSPACE_ID,
        "group_id": GROUP_ID,
        "key_id": GROUP_KEY_ID,
        "recipient_id": key_id,
        "member_id": "service-account-contract",
        "recipient_kind": "service_account_key",
        "bundle_digest": digest,
        "sealed": seal_to(x25519, mlkem768, GROUP_KEY, place, info=info, label="trust/member-key"),
        "sealed_at": CREATED_AT,
    }
