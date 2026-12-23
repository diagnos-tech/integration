"""🇺🇸 The state a run of checked entries adds up to, and what the next entry may change about it.

"No entry goes back" lives here: owner, epoch, group generations and links
only move forward, and nothing a full-state entry leaves out disappears in
silence. Signatures are `log.py`'s business; these are the rules that need
none.

🇧🇷 O estado que uma sequência de entradas conferidas soma, e o que a próxima pode mudar nele.

"Nenhuma entrada volta atrás" mora aqui: dono, época, gerações de grupo e
links só andam para a frente, e o que uma entrada de estado inteiro omite não
some em silêncio. Assinatura é assunto do `log.py`; estas são as regras que
dispensam uma.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass

from .digests import identity_digest
from .entry import MAX_LINKS, OWNER_OVERRIDE, OWNER_TRANSFER, LogGroup, LogLink, Person, TrustEntry


@dataclass(frozen=True, slots=True)
class TrustFold:
    """🇺🇸 The workspace as the log proves it: who rules, which key each group uses, which roster stands.

    🇧🇷 O workspace como o log o prova: quem manda, que chave cada grupo usa, que rol vale.
    """

    workspace_id: str
    seq: int
    head_hash: str
    epoch: int
    identity: Mapping[str, str]
    owner: Person
    admins: Mapping[str, Person]
    groups: Mapping[str, LogGroup]
    generations: Mapping[tuple[str, int], LogGroup]
    """🇺🇸 Every generation seen, by group and number — older seals are still checked against theirs.

    🇧🇷 Toda geração vista, por grupo e número — selo antigo ainda é conferido contra a dele.
    """
    links: Mapping[str, LogLink]
    roster_digest: str


def base_of(workspace_id: str, entry: TrustEntry) -> TrustFold:
    """🇺🇸 The starting point: a full-state entry, already checked. 🇧🇷 O ponto de partida, já conferido."""
    return TrustFold(
        workspace_id=workspace_id,
        seq=entry.seq,
        head_hash=entry.hash,
        epoch=entry.epoch,
        identity=entry.identity or {},
        owner=entry.owner,
        admins={admin.member_id: admin for admin in entry.admins or ()},
        groups=dict(entry.groups),
        generations={(name, group.generation): group for name, group in entry.groups.items()},
        links=dict(entry.links),
        roster_digest=entry.roster_digest,
    )


def advance(fold: TrustFold, entry: TrustEntry) -> TrustFold:
    """🇺🇸 The next state; the previous one stays valid for whoever holds it. 🇧🇷 O próximo estado; o anterior segue."""
    seen = {(name, group.generation): group for name, group in entry.groups.items()}
    return dataclasses.replace(
        fold,
        seq=entry.seq,
        head_hash=entry.hash,
        epoch=entry.epoch,
        identity=entry.identity or fold.identity,
        owner=entry.owner,
        admins=fold.admins if entry.admins is None else {admin.member_id: admin for admin in entry.admins},
        groups={**fold.groups, **entry.groups},
        generations={**seen, **fold.generations},
        links=dict(entry.links) if entry.identity else {**fold.links, **entry.links},
        roster_digest=entry.roster_digest,
    )


def _epoch_problem(fold: TrustFold, entry: TrustEntry) -> str | None:
    """🇺🇸 A new identity opens the next epoch, and only it does. 🇧🇷 Só uma identidade nova abre a próxima época."""
    expected = fold.epoch + 1 if entry.identity else fold.epoch
    if entry.epoch != expected:
        return f"epoch {entry.epoch}, expected {expected} · época fora de ordem"
    if entry.identity and identity_digest(fold.workspace_id, entry.identity) == identity_digest(
        fold.workspace_id, fold.identity
    ):
        return "the new identity is the previous one · a identidade nova é a anterior"
    return None


def _transfer_problem(fold: TrustFold, entry: TrustEntry) -> str | None:
    """🇺🇸 A transfer changes the owner, to an existing admin, and nothing else. 🇧🇷 Uma transferência só troca o dono."""
    if entry.owner == fold.owner:
        return "a transfer needs a new owner · a transferência precisa de um dono novo"
    if fold.admins.get(entry.owner.member_id) != entry.owner:
        return "the new owner must already be an admin · o dono novo já precisa ser admin"
    if entry.identity or entry.changes_access or entry.roster_digest != fold.roster_digest:
        return "a transfer only changes the owner · a transferência só troca o dono"
    return None


def _owner_problem(fold: TrustFold, entry: TrustEntry) -> str | None:
    """🇺🇸 Only an `owner` entry touches the owner. 🇧🇷 Só uma entrada `owner` mexe no dono."""
    if entry.kind == "owner" and entry.reason == OWNER_TRANSFER:
        return _transfer_problem(fold, entry)
    if entry.kind == "owner" and entry.reason != OWNER_OVERRIDE:
        return "unknown owner entry · entrada owner desconhecida"
    return None if entry.owner == fold.owner else f"{entry.kind} does not change the owner · não troca o dono"


def _admins_problem(fold: TrustFold, entry: TrustEntry) -> str | None:
    """🇺🇸 No admin twice, and the owner always among them. 🇧🇷 Nenhum admin repetido, e o dono sempre entre eles."""
    after = tuple(fold.admins.values()) if entry.admins is None else entry.admins
    if len({admin.member_id for admin in after}) != len(after):
        return "repeated admin · admin repetido"
    return None if entry.owner in after else "admins must include the owner · admins sempre contém o dono"


def _group_problem(name: str, current: LogGroup | None, following: LogGroup, kind: str) -> str | None:
    """🇺🇸 A group's key only moves to a newer generation, with a new id. 🇧🇷 A chave só anda para geração nova."""
    if current is None:
        born = following.generation == 1 and following.gap is None
        return None if born else f"group {name!r} is born at generation 1 · nasce na geração 1"
    if following.generation < current.generation:
        return f"group {name!r} would go back a generation · voltaria de geração"
    if following.generation == current.generation:
        return None if following == current else f"group {name!r} would change key silently · trocaria a chave calado"
    if following.key_id == current.key_id:
        return f"group {name!r} repeats its key_id · repete o key_id"
    if following.gap is None:
        return None
    after, upto = following.gap
    if kind != "owner" or not after < upto == current.generation:
        return f"group {name!r} has a wrong gap · lacuna errada"
    return None


def _groups_problem(fold: TrustFold, entry: TrustEntry) -> str | None:
    """🇺🇸 Each group's own rule; a new identity rotates every one. 🇧🇷 Uma identidade nova gira todo grupo."""
    for name, following in entry.groups.items():
        problem = _group_problem(name, fold.groups.get(name), following, entry.kind)
        if problem:
            return problem
    if entry.identity:
        for name, current in fold.groups.items():
            if name not in entry.groups or entry.groups[name].generation <= current.generation:
                return f"the rotation left group {name!r} behind · a rotação deixou o grupo para trás"
    return None


def _links_problem(fold: TrustFold, entry: TrustEntry) -> str | None:
    """🇺🇸 A link's terms never change and a revoked one never returns. 🇧🇷 Termo não muda, revogado não volta."""
    for name, link in entry.links.items():
        current = fold.links.get(name)
        if current and (current.terms_digest != link.terms_digest or (link.active and not current.active)):
            return f"link {name!r} would change · mudaria"
    if entry.identity:
        missing = [name for name, link in fold.links.items() if link.active and name not in entry.links]
        return f"active link {missing[0]!r} vanished · sumiu" if missing else None
    return "too many links · links demais" if len({*fold.links, *entry.links}) > MAX_LINKS else None


def transition_problem(fold: TrustFold, entry: TrustEntry) -> str | None:
    """🇺🇸 Why `entry` cannot follow `fold`, or `None`; no signature is looked at here.

    🇧🇷 Por que `entry` não pode vir depois de `fold`, ou `None`; nenhuma assinatura é olhada aqui.
    """
    for rule in (_epoch_problem, _owner_problem, _admins_problem, _groups_problem, _links_problem):
        problem = rule(fold, entry)
        if problem:
            return problem
    unknown = [name for name in entry.rotate_groups if name not in fold.groups and name not in entry.groups]
    return f"rotation of unknown group {unknown[0]!r} · rotação de grupo que não existe" if unknown else None
