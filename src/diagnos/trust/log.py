"""🇺🇸 Checking the trust log from the token's anchor to its head: who signed each entry, and whether they could.

The workspace's identity alone authorizes nothing. Every entry has a personal
author who must be an admin in the state folded up to the entry before it, or
be the owner in an `owner` entry. Someone removed at `s` cannot write `s + 1`,
even holding every key of that epoch.

🇧🇷 A conferência do log de confiança, da âncora do token até a cabeça: quem assinou cada entrada, e se podia.

A identidade do workspace sozinha não autoriza nada. Toda entrada tem um autor
pessoal, que precisa ser admin no estado dobrado até a entrada anterior, ou ser
o dono numa entrada `owner`. Quem saiu em `s` não escreve `s + 1`, mesmo com
toda chave daquela época na mão.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from diagnos.crypto.encoding import b64url_decode
from diagnos.crypto.token_keys import verify_transcript
from diagnos.errors import CryptoError, TrustError

from .digests import entry_transcript, identity_digest
from .entry import OWNER_TRANSFER, Person, TrustEntry, fail
from .fold import TrustFold, advance, base_of, transition_problem

Signer = Person | Mapping[str, str]


def _signed(workspace_id: str, entry: TrustEntry, name: str, signer: Signer) -> None:
    """🇺🇸 Demands the signature `name`, made by `signer`. 🇧🇷 Exige a assinatura `name`, feita por `signer`."""
    if isinstance(signer, Person):
        keys = (signer.ed25519, signer.ml_dsa_65)
    else:
        keys = (signer["ed25519"], signer["ml_dsa_65"])
    transcript = entry_transcript(workspace_id, entry.seq, entry.hash)
    try:
        ed25519, ml_dsa_65, signature = (b64url_decode(text) for text in (*keys, entry.signatures[name]))
        valid = verify_transcript(ed25519, ml_dsa_65, transcript, signature)
    except (CryptoError, KeyError, ValueError):
        valid = False
    if not valid:
        raise fail(f"seq {entry.seq}: signature {name!r} does not verify · a assinatura não confere")


def _base(workspace_id: str, anchor: str, entry: TrustEntry) -> TrustFold:
    """🇺🇸 The entry the token points at. The identity must sign it: its public half alone could be quoted by anyone.

    🇧🇷 A entrada que o token aponta. A identidade precisa assiná-la: a metade pública dela qualquer um cita.
    """
    if entry.identity is None or identity_digest(workspace_id, entry.identity) != anchor:
        raise fail("the log does not start at this token's workspace identity · o log não parte da identidade do token")
    if entry.owner not in (entry.admins or ()):
        raise fail("admins must include the owner · admins sempre contém o dono")
    if entry.kind == "genesis" and (entry.seq, entry.epoch) != (1, 1):
        raise fail("genesis is seq 1 of epoch 1 · genesis é a seq 1 da época 1")
    _signed(workspace_id, entry, "identity_current", entry.identity)
    if entry.kind != "rotation":
        _signed(workspace_id, entry, "owner", entry.owner)
    return base_of(workspace_id, entry)


def _authors(fold: TrustFold, entry: TrustEntry) -> dict[str, Signer]:
    """🇺🇸 Who must have signed `entry`, by the state before it. 🇧🇷 Quem deve ter assinado, pelo estado anterior."""
    if entry.kind == "owner":
        if entry.reason == OWNER_TRANSFER:
            return {"owner": fold.owner, "new_owner": entry.owner}
        return {"owner": fold.owner, "identity_current": entry.identity or {}}
    actor = fold.admins.get(entry.actor or "")
    if actor is None:
        raise fail(f"seq {entry.seq}: the author is not an admin · quem assinou não é admin")
    if entry.kind == "checkpoint":
        return {"actor": actor}
    return {"actor": actor, "identity_previous": fold.identity, "identity_current": entry.identity or {}}


def _next(fold: TrustFold, entry: TrustEntry) -> TrustFold:
    """🇺🇸 One more entry on top of `fold`. 🇧🇷 Mais uma entrada sobre `fold`."""
    if entry.kind == "genesis" or entry.seq != fold.seq + 1 or entry.prev_hash != fold.head_hash:
        raise fail(f"seq {entry.seq} does not follow seq {fold.seq} · não encadeia")
    problem = transition_problem(fold, entry)
    if problem:
        raise fail(f"seq {entry.seq}: {problem}")
    for name, signer in _authors(fold, entry).items():
        _signed(fold.workspace_id, entry, name, signer)
    return advance(fold, entry)


def follow_log(workspace_id: str, anchor: str, entries: Sequence[Any], known: TrustFold | None = None) -> TrustFold:
    """🇺🇸 The state at the head of `entries`; `anchor` is the token's identity digest.

    With `known`, the entries continue from a state this process already
    checked, so a vault that answers with an older log cannot take it back.

    🇧🇷 O estado na cabeça de `entries`; `anchor` é o digest de identidade do token.

    Com `known`, as entradas continuam de um estado que este processo já
    conferiu, então um cofre que responde com um log mais velho não o faz
    voltar.
    """
    fold = known
    for raw in entries:
        entry = TrustEntry.read(workspace_id, raw)
        fold = _base(workspace_id, anchor, entry) if fold is None else _next(fold, entry)
    if fold is None:
        raise TrustError("🇺🇸 the vault sent an empty trust log. 🇧🇷 o cofre mandou um log de confiança vazio.")
    return fold
