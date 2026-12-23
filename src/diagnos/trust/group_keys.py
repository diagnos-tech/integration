"""🇺🇸 Opening the group keys the vault relays: each seal under its own place, each key against the log (PROTOCOL §6).

The generation and the commitment come from the log, never from the answer
that carries the seal. A seal the vault moved from another group, or made
itself for a key of its own choosing, does not open or does not match.

🇧🇷 Abrir as chaves de grupo que o cofre repassa: cada selo no próprio lugar, cada chave contra o log (PROTOCOL §6).

A geração e o compromisso vêm do log, nunca da resposta que traz o selo. Um
selo que o cofre moveu de outro grupo, ou que fez ele mesmo para uma chave de
escolha dele, não abre ou não bate.
"""

from __future__ import annotations

import hmac
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from diagnos.crypto.canonical import associated_data
from diagnos.crypto.envelope import AeadEnvelope, unwrap_key
from diagnos.crypto.hybrid import HybridKeyPair, HybridSealed
from diagnos.crypto.labels import group_key_chain
from diagnos.crypto.secure import SecretBox
from diagnos.errors import CryptoError

from .digests import group_commitment
from .entry import fail
from .fold import TrustFold

GROUP_SEAL: Final = "group-key-seal"


@dataclass(frozen=True, slots=True)
class GroupKey:
    """🇺🇸 One generation of a group's key, open. 🇧🇷 Uma geração da chave de um grupo, aberta."""

    group_id: str
    generation: int
    key_id: str
    key: SecretBox


@dataclass(frozen=True, slots=True)
class Recipient:
    """🇺🇸 Who the seals are made for: this token's key id and the digest of its four public keys.

    🇧🇷 Para quem os selos são feitos: o id da chave deste token e o digest das quatro públicas dele.
    """

    key_id: str
    bundle_digest: str
    keypair: HybridKeyPair


def seal_info(bundle_digest: str) -> str:
    """🇺🇸 The seal's domain, bound to the recipient's keys. 🇧🇷 O domínio do selo, preso às chaves de quem recebe."""
    return f"diagnos/v1/{GROUP_SEAL}/{bundle_digest}"


def seal_place(workspace_id: str, group_id: str, generation: int, key_id: str, recipient: Recipient) -> bytes:
    """🇺🇸 The associated data of a group key's seal. 🇧🇷 A AD do selo de uma chave de grupo."""
    ids = (workspace_id, group_id, str(generation), key_id, recipient.key_id, recipient.bundle_digest)
    return associated_data(GROUP_SEAL, *ids)


def open_group_key(fold: TrustFold, recipient: Recipient, group_id: str, member_key: Mapping[str, Any]) -> GroupKey:
    """🇺🇸 One group's key, checked against the commitment in the log; `CryptoError`/`TrustError` otherwise.

    🇧🇷 A chave de um grupo, conferida contra o compromisso no log; senão, `CryptoError`/`TrustError`.
    """
    key_id = member_key.get("key_id")
    logged = next(
        (known for (name, _), known in fold.generations.items() if name == group_id and known.key_id == key_id), None
    )
    if logged is None:
        raise fail(f"group {group_id!r}: the log has no such key · o log não tem essa chave")
    place = seal_place(fold.workspace_id, group_id, logged.generation, logged.key_id, recipient)
    sealed = HybridSealed.from_dict(member_key.get("sealed") or {})
    key = recipient.keypair.open_secret(sealed, place, info=seal_info(recipient.bundle_digest))
    _match(fold, group_id, logged.key_id, logged.commitment, key)
    return GroupKey(group_id, logged.generation, logged.key_id, key)


def _match(fold: TrustFold, group_id: str, key_id: str, commitment: str, key: SecretBox) -> None:
    """🇺🇸 The key is the one the log committed to, or it is wiped. 🇧🇷 A chave é a do compromisso, ou é apagada."""
    if not hmac.compare_digest(group_commitment(key, fold.workspace_id, group_id, key_id), commitment):
        key.wipe()
        raise fail(f"group {group_id!r}: the sealed key is not the log's · a chave selada não é a do log")


class GenerationChain:
    """🇺🇸 The way back from a group's open generation to an older one, one wrapped key at a time.

    Each generation's record wraps the one before it. An owner recovery may
    leave a gap: there the record points at `gap.after`, and what is inside
    the gap is only reachable by a bridge someone published.

    🇧🇷 O caminho de volta da geração aberta de um grupo até uma mais antiga, uma chave embrulhada por vez.

    O registro de cada geração embrulha a anterior. Uma recuperação do dono
    pode deixar uma lacuna: ali o registro aponta para `gap.after`, e o que
    está dentro dela só se alcança por uma ponte que alguém publicou.
    """

    def __init__(self, fold: TrustFold, group_id: str, records: Mapping[int, Mapping[str, Any]]) -> None:
        """🇺🇸 `records` by generation, as the vault answered them. 🇧🇷 `records` por geração, como o cofre os deu."""
        self._fold = fold
        self._group_id = group_id
        self._records = records

    def step(self, current: GroupKey, wanted: int) -> GroupKey | int | None:
        """🇺🇸 The next key down towards `wanted`; the generation whose record is missing; or `None`, unreachable.

        🇧🇷 A próxima chave para baixo rumo a `wanted`; a geração cujo registro falta; ou `None`, inalcançável.
        """
        record = self._records.get(current.generation)
        if record is None:
            return current.generation
        gap = record.get("gap")
        target = int(gap["after"]) if gap else current.generation - 1
        wrapped = record.get("chain_wrap")
        if target < wanted:
            bridges = {int(name): wrap for name, wrap in (record.get("bridge_wraps") or {}).items()}
            target = min((generation for generation in bridges if generation >= wanted), default=0)
            wrapped = bridges.get(target)
        if not wrapped or not 1 <= target < current.generation:
            return None
        older = self._records.get(target)
        if older is None:
            return target
        return self._unwrap(current, target, str(older["key_id"]), wrapped)

    def _unwrap(self, holder: GroupKey, generation: int, key_id: str, wrapped: Mapping[str, Any]) -> GroupKey:
        """🇺🇸 Opens `generation` under `holder`, against the log when it saw that one. 🇧🇷 Abre sob `holder`."""
        place = group_key_chain(self._fold.workspace_id, self._group_id, generation, key_id)
        key = unwrap_key(holder.key, place, AeadEnvelope.from_dict(wrapped))
        logged = self._fold.generations.get((self._group_id, generation))
        if logged is not None:
            if logged.key_id != key_id:
                key.wipe()
                raise CryptoError(f"group {self._group_id!r}: wrong key for a generation · chave errada da geração")
            _match(self._fold, self._group_id, key_id, logged.commitment, key)
        return GroupKey(self._group_id, generation, key_id, key)
