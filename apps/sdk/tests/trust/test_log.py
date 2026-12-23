"""🇺🇸 The trust log, attacked: every way a vault, an ex-admin or a cloned workspace could lie about it.

🇧🇷 O log de confiança, atacado: todo jeito de um cofre, um ex-admin ou um workspace clonado mentir sobre ele.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from typing import Any

import pytest
from _trust_world import Signer, TrustWorld

from diagnos.errors import TrustError
from diagnos.trust import follow_log
from diagnos.trust.digests import roster_digest

from conftest import VECTORS


@pytest.fixture
def world() -> TrustWorld:
    """🇺🇸 A founded workspace with one admin besides the owner. 🇧🇷 Um workspace fundado, com um admin além do dono."""
    return TrustWorld()


def follow(world: TrustWorld, log: list[Any] | None = None) -> Any:
    """🇺🇸 What the SDK concludes from the token's anchor. 🇧🇷 O que o SDK conclui a partir da âncora do token."""
    return follow_log(world.workspace_id, world.token.identity_digest, world.log if log is None else log)


def test_the_whole_history_folds_to_the_current_state(world: TrustWorld) -> None:
    """🇺🇸 Rotations of a group and of the identity, and an owner transfer, all follow from the token's anchor.

    🇧🇷 Rotações de um grupo e da identidade, e uma transferência de dono, tudo segue da âncora do token.
    """
    world.rotate_group("sg1")
    old_owner = world.owner
    transfer = {
        "kind": "owner",
        "reason": "owner_transfer",
        "owner": world.admin.person(),
        "roster": world.log[-1]["roster"],
    }
    world.sign_and_append(transfer, {"owner": old_owner, "new_owner": world.admin})
    world.owner = world.admin
    world.rotate_identity()

    fold = follow(world)
    assert (fold.seq, fold.epoch) == (5, 2)
    assert fold.owner.member_id == "uid_admin"
    assert fold.groups["sg1"].generation == 3
    assert {number for name, number in fold.generations if name == "sg1"} == {1, 2, 3}
    assert fold.identity == world.identity.public()


def test_the_log_may_start_at_a_later_epoch_for_a_newer_token(world: TrustWorld) -> None:
    """🇺🇸 A token minted after a rotation is anchored to that entry, not to genesis.

    🇧🇷 Um token feito depois de uma rotação se ancora naquela entrada, não na genesis.
    """
    world.rotate_identity()
    fold = follow_log(world.workspace_id, world.anchor(), world.log[-1:])
    assert fold.epoch == 2


def test_the_vaults_own_log_vector_folds() -> None:
    """🇺🇸 A log written by the vault's code: same hashes, signatures accepted. 🇧🇷 Um log do código do cofre."""
    vector = json.loads((VECTORS / "envelope" / "trust-log.json").read_text("utf-8"))
    entries = [item["entry"] for item in vector["entries"]]
    fold = follow_log(vector["workspace_id"], vector["identity_digest"], entries)
    assert fold.head_hash == vector["entries"][-1]["entry_hash"]
    assert fold.roster_digest == vector["roster_digest"] == roster_digest(vector["workspace_id"], vector["roster"])


def test_known_state_never_goes_back(world: TrustWorld) -> None:
    """🇺🇸 Entries continue from what was checked; an older or repeated log neither rewinds nor passes.

    🇧🇷 As entradas continuam do que foi conferido; um log mais velho ou repetido não volta nem passa.
    """
    first = follow(world)
    world.rotate_group("sg1")
    known = follow_log(world.workspace_id, world.token.identity_digest, world.log[-1:], first)
    assert known.seq == 3
    assert follow_log(world.workspace_id, world.token.identity_digest, [], known) is known
    with pytest.raises(TrustError):
        follow_log(world.workspace_id, world.token.identity_digest, world.log, known)


def test_an_owner_recovery_may_leave_a_gap(world: TrustWorld) -> None:
    """🇺🇸 Only the owner's recovery marks a gap, and it ends at the generation that leaves.

    🇧🇷 Só a recuperação do dono marca lacuna, e ela termina na geração que sai.
    """
    world.rotate_group("sg1")
    world.identity = Signer("workspace")
    for seen in world.generations.values():
        seen.append(world._generation("x", seen[-1].number + 1))
    world.generations["sg1"][-1].gap = {"after": 1, "upto": 2}
    world.epoch += 1
    body = {**world.full_state(), "kind": "owner", "reason": "owner_override"}
    signers = {"owner": world.owner, "identity_current": world.identity}
    world.sign_and_append(body, signers)
    assert follow(world).groups["sg1"].gap == (1, 2)

    wrong = copy.deepcopy(world.log[-1])
    wrong["groups"]["sg1"]["gap"] = {"after": 1, "upto": 1}
    with pytest.raises(TrustError, match="gap"):
        follow(world, [*world.log[:-1], world.resign(wrong, signers)])


# -- attacks -----------------------------------------------------------------


def _swap_commitment(world: TrustWorld) -> list[Any]:
    log = copy.deepcopy(world.log)
    log[0]["groups"]["sg1"]["commitment"] = "A" * 43
    return log


def _drop_middle(world: TrustWorld) -> list[Any]:
    world.rotate_group("sg1")
    return [world.log[0], world.log[2]]


def _extra_field(world: TrustWorld) -> list[Any]:
    log = copy.deepcopy(world.log)
    log[1]["note"] = "x"
    return log


def _extra_signature(world: TrustWorld) -> list[Any]:
    log = copy.deepcopy(world.log)
    log[1]["signatures"]["owner"] = log[0]["signatures"]["owner"]
    return log


def _signed_by_a_stranger(world: TrustWorld) -> list[Any]:
    world.checkpoint(by=Signer("uid_stranger"))
    return world.log


def _signed_under_another_name(world: TrustWorld) -> list[Any]:
    world.checkpoint(by=Signer("uid_admin"))
    return world.log


def _ex_admin(world: TrustWorld) -> list[Any]:
    world.checkpoint(reason="admin_removed", admins=[world.owner.person()], rotate={"scope": "full"})
    world.checkpoint(by=world.admin, admins=[world.owner.person(), world.admin.person()])
    return world.log


def _ex_admin_with_the_identity(world: TrustWorld) -> list[Any]:
    world.checkpoint(reason="admin_removed", admins=[world.owner.person()], rotate={"scope": "full"})
    owner, previous = world.owner, world.identity
    world.identity = Signer("workspace")
    for name, seen in world.generations.items():
        seen.append(world._generation(name, seen[-1].number + 1))
    world.epoch += 1
    body = {**world.full_state(), "kind": "rotation", "reason": "manual", "actor": world.admin.member_id}
    assert owner is world.owner
    signers = {"actor": world.admin, "identity_previous": previous, "identity_current": world.identity}
    world.sign_and_append(body, signers)
    return world.log


def _admin_takes_ownership(world: TrustWorld) -> list[Any]:
    world.checkpoint(by=world.admin, owner=world.admin.person())
    return world.log


def _group_goes_back(world: TrustWorld) -> list[Any]:
    first = world._logged("sg1")
    world.rotate_group("sg1")
    world.checkpoint(groups={"sg1": first})
    return world.log


def _same_generation_new_key(world: TrustWorld) -> list[Any]:
    world.checkpoint(groups={"sg1": {**world._logged("sg1"), "key_id": "key_other"}})
    return world.log


def _group_born_old(world: TrustWorld) -> list[Any]:
    world.checkpoint(groups={"sg9": {**world._logged("sg1"), "generation": 4}})
    return world.log


def _rotation_leaves_a_group(world: TrustWorld) -> list[Any]:
    previous, world.identity = world.identity, Signer("workspace")
    world.epoch += 1
    body = {**world.full_state(), "kind": "rotation", "reason": "manual", "actor": world.owner.member_id}
    signers = {"actor": world.owner, "identity_previous": previous, "identity_current": world.identity}
    world.sign_and_append(body, signers)
    return world.log


def _revoked_link_returns(world: TrustWorld) -> list[Any]:
    link = {"terms_digest": "B" * 42 + "A", "status": "active"}
    world.checkpoint(links={"l1": link})
    world.checkpoint(links={"l1": {**link, "status": "revoked"}})
    world.checkpoint(links={"l1": link})
    return world.log


def _rotation_of_nothing(world: TrustWorld) -> list[Any]:
    world.checkpoint(rotate={"scope": ["sg_nope"]})
    return world.log


def _owner_out_of_admins(world: TrustWorld) -> list[Any]:
    world.checkpoint(admins=[world.admin.person()])
    return world.log


def _wrong_epoch(world: TrustWorld) -> list[Any]:
    world.checkpoint(epoch=2)
    return world.log


def _transfer_to_a_stranger(world: TrustWorld) -> list[Any]:
    stranger = Signer("uid_stranger")
    body = {"kind": "owner", "reason": "owner_transfer", "owner": stranger.person(), "roster": world.log[-1]["roster"]}
    world.sign_and_append(body, {"owner": world.owner, "new_owner": stranger})
    return world.log


def _transfer_that_also_grants(world: TrustWorld) -> list[Any]:
    body = {
        "kind": "owner",
        "reason": "owner_transfer",
        "owner": world.admin.person(),
        "roster": world.log[-1]["roster"],
        "groups": {"sg1": world._logged("sg1")},
    }
    world.sign_and_append(body, {"owner": world.owner, "new_owner": world.admin})
    return world.log


def _another_genesis(world: TrustWorld) -> list[Any]:
    return [world.log[0], world.log[0]]


def _empty(_world: TrustWorld) -> list[Any]:
    return []


def _starts_after_the_anchor(world: TrustWorld) -> list[Any]:
    return world.log[1:]


# 🇺🇸 Each attack and why it is refused: the right reason, not just any refusal.
# 🇧🇷 Cada ataque e por que é recusado: o motivo certo, não uma recusa qualquer.
ATTACKS: dict[Callable[[TrustWorld], list[Any]], str] = {
    _swap_commitment: "identity_current",
    _drop_middle: "does not follow",
    _extra_field: "malformed",
    _extra_signature: "wrong set of signatures",
    _signed_by_a_stranger: "not an admin",
    _signed_under_another_name: "'actor' does not verify",
    _ex_admin: "not an admin",
    _ex_admin_with_the_identity: "not an admin",
    _admin_takes_ownership: "does not change the owner",
    _group_goes_back: "go back a generation",
    _same_generation_new_key: "change key silently",
    _group_born_old: "born at generation 1",
    _rotation_leaves_a_group: "left group 'sg1' behind",
    _revoked_link_returns: "link 'l1' would change",
    _rotation_of_nothing: "unknown group",
    _owner_out_of_admins: "must include the owner",
    _wrong_epoch: "epoch 2",
    _transfer_to_a_stranger: "already be an admin",
    _transfer_that_also_grants: "only changes the owner",
    _another_genesis: "does not follow",
    _empty: "empty trust log",
    _starts_after_the_anchor: "does not start at",
}


@pytest.mark.parametrize("attack", ATTACKS, ids=lambda attack: attack.__name__.strip("_"))
def test_a_dishonest_log_is_refused(world: TrustWorld, attack: Callable[[TrustWorld], list[Any]]) -> None:
    """🇺🇸 Each one is a `TrustError`, never a state to work with. 🇧🇷 Cada um é um `TrustError`, nunca um estado."""
    with pytest.raises(TrustError, match=ATTACKS[attack]):
        follow(world, attack(world))


def test_a_clone_with_its_own_identity_does_not_match_the_token(world: TrustWorld) -> None:
    """🇺🇸 A perfectly valid log of another workspace, or of this id re-founded, is not this token's.

    🇧🇷 Um log perfeitamente válido de outro workspace, ou deste id refundado, não é o deste token.
    """
    clone = TrustWorld(world.workspace_id)
    with pytest.raises(TrustError, match="identity"):
        follow_log(world.workspace_id, world.token.identity_digest, clone.log)


def test_quoting_the_real_identity_is_not_enough(world: TrustWorld) -> None:
    """🇺🇸 The identity's public half is no secret: an entry that quotes it must also be signed by it.

    🇧🇷 A metade pública da identidade não é segredo: uma entrada que a cita precisa também da assinatura dela.
    """
    forged = {**world.log[0], "owner": world.admin.person(), "admins": [world.admin.person()]}
    forged = world.resign(forged, {"identity_current": Signer("fake"), "owner": world.admin})
    with pytest.raises(TrustError, match="identity_current"):
        follow(world, [forged])


@pytest.mark.parametrize("value", [None, 7, "x", [], {"seq": 1}])
def test_garbage_is_a_trust_error(world: TrustWorld, value: Any) -> None:
    """🇺🇸 Whatever arrives instead of an entry. 🇧🇷 O que quer que chegue no lugar de uma entrada."""
    with pytest.raises(TrustError):
        follow(world, [value])
