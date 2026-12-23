"""🇺🇸 The roster: who receives keys, believed only as far as the digest the log signs.

🇧🇷 O rol: quem recebe chave, acreditado só até onde vai o digest que o log assina.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from diagnos.errors import CryptoError

from .digests import roster_digest
from .entry import fail
from .fold import TrustFold


@dataclass(frozen=True, slots=True)
class OwnEntry:
    """🇺🇸 What the workspace granted this token: its groups and what it may do in them.

    🇧🇷 O que o workspace concedeu a este token: os grupos dele e o que ele pode neles.
    """

    groups: tuple[str, ...]
    capabilities: tuple[str, ...]


def _strings(value: Any) -> tuple[str, ...]:
    """🇺🇸 A list of strings. 🇧🇷 Uma lista de strings."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise fail("roster entry is malformed · entrada do rol malformada")
    return tuple(value)


def check_roster(fold: TrustFold, roster: Any, *, key_id: str, own_bundle_digest: str) -> OwnEntry:
    """🇺🇸 This token's line of the roster, once the roster itself checks out; `TrustError` otherwise.

    The digest is checked before the content: what does not match has no
    reason to be read. A roster without the owner is refused, and so is one
    that lists this key id with someone else's public keys.

    🇧🇷 A linha deste token no rol, depois que o próprio rol confere; senão, `TrustError`.

    O digest é conferido antes do conteúdo: o que não bate não tem por que ser
    lido. Um rol sem o dono é recusado, e também um que lista este id de chave
    com as chaves públicas de outro.
    """
    try:
        matches = isinstance(roster, dict) and roster_digest(fold.workspace_id, roster) == fold.roster_digest
    except CryptoError:
        matches = False
    entries = roster.get("entries") if matches else None
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise fail("the roster is not the one the log points at · o rol não é o que o log aponta")
    owner = (fold.owner.member_id, fold.owner.bundle_digest)
    if not any((entry.get("member_id"), entry.get("bundle_digest")) == owner for entry in entries):
        raise fail("the roster leaves the owner out · o rol não traz o dono")
    own = [entry for entry in entries if entry.get("recipient_id") == key_id]
    if len(own) != 1 or own[0].get("kind") != "service_account_key" or own[0].get("bundle_digest") != own_bundle_digest:
        raise fail("this token is not in the roster · este token não está no rol")
    return OwnEntry(groups=_strings(own[0].get("groups")), capabilities=_strings(own[0].get("capabilities")))
