"""🇺🇸 One entry of the trust log, read strictly: exactly the fields and signatures its kind allows.

An unknown field or an extra signature is refused rather than ignored: the
signatures are outside the hash, so whatever this module let through unread
would be something nobody vouched for.

🇧🇷 Uma entrada do log de confiança, lida com rigor: exatamente os campos e assinaturas que o tipo dela permite.

Um campo desconhecido ou uma assinatura a mais é recusado, e não ignorado: as
assinaturas ficam fora do hash, então o que este módulo deixasse passar sem ler
seria algo por que ninguém responde.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

from diagnos.errors import TrustError

from .digests import entry_digest

OWNER_TRANSFER: Final = "owner_transfer"
OWNER_OVERRIDE: Final = "owner_override"
MAX_ADMINS: Final = 100
MAX_GROUPS: Final = 100
MAX_LINKS: Final = 500

Kind = Literal["genesis", "checkpoint", "rotation", "owner"]

_REQUIRED: Final[dict[str, frozenset[str]]] = {
    "genesis": frozenset({"identity_current", "owner"}),
    "checkpoint": frozenset({"actor"}),
    "rotation": frozenset({"actor", "identity_previous", "identity_current"}),
    "owner": frozenset({"owner"}),
}
_ALWAYS: Final = frozenset("seq prev_hash kind epoch reason created_at owner roster signatures".split())
_FIELDS: Final = _ALWAYS | frozenset("actor admins identity groups links rotate".split())
_IDENTITY_FIELDS: Final = frozenset({"x25519", "ed25519", "ml_kem_768", "ml_dsa_65"})
_DIGEST: Final = re.compile(r"[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]")
_BASE64URL: Final = re.compile(r"[A-Za-z0-9_-]+")
_KEY_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,128}")


def fail(reason: str) -> TrustError:
    """🇺🇸 The error for an entry that is not one. 🇧🇷 O erro de uma entrada que não é uma."""
    return TrustError(f"🇺🇸🇧🇷 trust log · log de confiança: {reason}")


def strict(value: Any, allowed: frozenset[str], required: frozenset[str], what: str) -> dict[str, Any]:
    """🇺🇸 An object with every required field and nothing beyond the allowed ones.

    🇧🇷 Um objeto com todo campo obrigatório e nada além dos permitidos.
    """
    if not isinstance(value, dict) or not required <= value.keys() <= allowed:
        raise fail(f"{what} is malformed · malformado")
    return cast("dict[str, Any]", value)


def _count(value: Any, what: str, *, least: int = 1) -> int:
    """🇺🇸 A whole number, never a boolean. 🇧🇷 Um número inteiro, nunca um booleano."""
    if type(value) is not int or value < least:
        raise fail(f"{what} is not a count · não é uma contagem")
    return value


def _text(value: Any, pattern: re.Pattern[str], what: str) -> str:
    """🇺🇸 A string of the given form. 🇧🇷 Uma string da forma dada."""
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise fail(f"{what} is malformed · malformado")
    return value


def digest_text(value: Any, what: str) -> str:
    """🇺🇸 A 32-byte digest in canonical base64url. 🇧🇷 Um digest de 32 bytes em base64url canônico."""
    return _text(value, _DIGEST, what)


@dataclass(frozen=True, slots=True)
class Person:
    """🇺🇸 An admin or the owner: who they are and the pair of keys they sign with.

    🇧🇷 Um admin ou o dono: quem é e o par de chaves com que assina.
    """

    member_id: str
    bundle_digest: str
    ed25519: str
    ml_dsa_65: str

    @classmethod
    def read(cls, value: Any) -> Person:
        """🇺🇸 Reads one, strictly. 🇧🇷 Lê um, com rigor."""
        names = frozenset({"member_id", "bundle_digest", "ed25519", "ml_dsa_65"})
        raw = strict(value, names, names, "person")
        if not isinstance(raw["member_id"], str):
            raise fail("person is malformed · malformada")
        keys = (_text(raw[name], _BASE64URL, name) for name in ("ed25519", "ml_dsa_65"))
        return cls(raw["member_id"], digest_text(raw["bundle_digest"], "bundle_digest"), *keys)


@dataclass(frozen=True, slots=True)
class LogGroup:
    """🇺🇸 One generation of a group's key, and what it commits to. 🇧🇷 Uma geração da chave de um grupo."""

    generation: int
    key_id: str
    commitment: str
    gap: tuple[int, int] | None = None
    """🇺🇸 `(after, upto)`: generations an owner recovery could not chain. 🇧🇷 O trecho que a recuperação não encadeou."""

    @classmethod
    def read(cls, value: Any) -> LogGroup:
        """🇺🇸 Reads one, strictly. 🇧🇷 Lê uma, com rigor."""
        required = frozenset({"generation", "key_id", "commitment"})
        raw = strict(value, required | {"gap"}, required, "group")
        gap = None
        if "gap" in raw:
            bounds = frozenset({"after", "upto"})
            pair = strict(raw["gap"], bounds, bounds, "gap")
            gap = (_count(pair["after"], "gap", least=0), _count(pair["upto"], "gap"))
        generation = _count(raw["generation"], "generation")
        return cls(
            generation, _text(raw["key_id"], _KEY_ID, "key_id"), digest_text(raw["commitment"], "commitment"), gap
        )


@dataclass(frozen=True, slots=True)
class LogLink:
    """🇺🇸 A join link's terms and whether it still stands. 🇧🇷 Os termos de um link de entrada e se ele ainda vale."""

    terms_digest: str
    active: bool

    @classmethod
    def read(cls, value: Any) -> LogLink:
        """🇺🇸 Reads one, strictly. 🇧🇷 Lê um, com rigor."""
        names = frozenset({"terms_digest", "status"})
        raw = strict(value, names, names, "link")
        if raw["status"] not in ("active", "revoked"):
            raise fail("link is malformed · malformado")
        return cls(digest_text(raw["terms_digest"], "terms_digest"), raw["status"] == "active")


@dataclass(frozen=True, slots=True)
class TrustEntry:
    """🇺🇸 An entry of the right shape, with its hash; nothing about it is trusted yet.

    🇧🇷 Uma entrada da forma certa, com o hash dela; nada nela é confiável ainda.
    """

    seq: int
    prev_hash: str | None
    kind: Kind
    epoch: int
    reason: str
    actor: str | None
    admins: tuple[Person, ...] | None
    identity: Mapping[str, str] | None
    owner: Person
    roster_digest: str
    groups: Mapping[str, LogGroup]
    links: Mapping[str, LogLink]
    rotate_groups: tuple[str, ...]
    changes_access: bool
    """🇺🇸 Whether it carries admins, groups, links or a rotation. 🇧🇷 Se traz admins, grupos, links ou rotação."""
    signatures: Mapping[str, str]
    hash: str

    @classmethod
    def read(cls, workspace_id: str, value: Any) -> TrustEntry:
        """🇺🇸 Reads an entry as the vault relays it. 🇧🇷 Lê uma entrada como o cofre a repassa."""
        raw = strict(value, _FIELDS, _ALWAYS, "entry")
        if raw["kind"] not in _REQUIRED or not isinstance(raw["reason"], str) or not isinstance(raw["created_at"], str):
            raise fail("entry is malformed · malformada")
        _check_shape(raw)
        roster_field = frozenset({"digest"})
        return cls(
            seq=_count(raw["seq"], "seq"),
            prev_hash=None if raw["prev_hash"] is None else digest_text(raw["prev_hash"], "prev_hash"),
            kind=raw["kind"],
            epoch=_count(raw["epoch"], "epoch"),
            reason=raw["reason"],
            actor=raw.get("actor"),
            admins=_admins(raw.get("admins")),
            identity=_identity(raw.get("identity")),
            owner=Person.read(raw["owner"]),
            roster_digest=digest_text(strict(raw["roster"], roster_field, roster_field, "roster")["digest"], "roster"),
            groups={name: LogGroup.read(group) for name, group in _table(raw.get("groups"), MAX_GROUPS).items()},
            links={name: LogLink.read(link) for name, link in _table(raw.get("links"), MAX_LINKS).items()},
            rotate_groups=_rotate(raw.get("rotate")),
            changes_access=any(name in raw for name in ("admins", "groups", "links", "rotate")),
            signatures=raw["signatures"],
            hash=entry_digest(workspace_id, raw),
        )


def _table(value: Any, limit: int) -> dict[str, Any]:
    """🇺🇸 An optional map, within its ceiling. 🇧🇷 Um mapa opcional, dentro do teto dele."""
    if value is None:
        return {}
    if not isinstance(value, dict) or len(value) > limit:
        raise fail("entry is malformed · malformada")
    return value


def _admins(value: Any) -> tuple[Person, ...] | None:
    """🇺🇸 The whole admin list, when present. 🇧🇷 A lista inteira de admins, quando presente."""
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > MAX_ADMINS:
        raise fail("admins is malformed · malformado")
    return tuple(Person.read(person) for person in value)


def _identity(value: Any) -> dict[str, str] | None:
    """🇺🇸 The four public keys of the workspace, when present. 🇧🇷 As quatro públicas do workspace, se presentes."""
    if value is None:
        return None
    raw = strict(value, _IDENTITY_FIELDS, _IDENTITY_FIELDS, "identity")
    return {name: _text(raw[name], _BASE64URL, name) for name in _IDENTITY_FIELDS}


def _rotate(value: Any) -> tuple[str, ...]:
    """🇺🇸 The groups an entry marks for a new generation; `full` marks all, so names none.

    🇧🇷 Os grupos que a entrada marca para geração nova; `full` marca todos, então não nomeia nenhum.
    """
    if value is None:
        return ()
    scope = strict(value, frozenset({"scope"}), frozenset({"scope"}), "rotate")["scope"]
    if scope == "full":
        return ()
    if not isinstance(scope, list) or not scope or not all(isinstance(group, str) for group in scope):
        raise fail("rotate is malformed · malformado")
    return tuple(scope)


def _check_shape(raw: dict[str, Any]) -> None:
    """🇺🇸 What each kind must and must not carry, the exact set of signatures included.

    🇧🇷 O que cada tipo tem e não tem de trazer, o conjunto exato de assinaturas inclusive.
    """
    kind, reason = raw["kind"], raw["reason"]
    override = kind == "owner" and reason == OWNER_OVERRIDE
    if (kind in ("checkpoint", "rotation")) != isinstance(raw.get("actor"), str) or raw.get("actor", "") is None:
        raise fail(f"{kind}: wrong actor · actor errado")
    if kind != "owner" or override:
        if (kind != "checkpoint") != ("identity" in raw):
            raise fail(f"{kind}: wrong identity · identidade errada")
    if "identity" in raw and not all(name in raw for name in ("admins", "groups", "links")):
        raise fail("an entry with an identity carries the whole state · entrada com identidade traz o estado inteiro")
    if (kind == "genesis") != (raw["prev_hash"] is None):
        raise fail("only the first entry has no previous one · só a primeira entrada não tem anterior")
    required = set(_REQUIRED[kind])
    if kind == "owner" and reason == OWNER_TRANSFER:
        required.add("new_owner")
    if override:
        required.add("identity_current")
    signatures = raw["signatures"]
    if not isinstance(signatures, dict) or signatures.keys() != required:
        raise fail(f"{kind}: wrong set of signatures · conjunto errado de assinaturas")
    if not all(isinstance(signature, str) for signature in signatures.values()):
        raise fail(f"{kind}: malformed signature · assinatura malformada")
