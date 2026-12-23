"""🇺🇸 The roster: believed only as far as its digest, and only if it lists the owner and this very key.

🇧🇷 O rol: acreditado só até onde vai o digest, e só se lista o dono e esta mesma chave.
"""

from __future__ import annotations

from typing import Any

import pytest
from _trust_world import TrustWorld

from diagnos.errors import TrustError
from diagnos.trust import bundle_digest, check_roster, follow_log


def check(world: TrustWorld, roster: Any) -> Any:
    """🇺🇸 What the SDK concludes about `roster` at the head of the log. 🇧🇷 O que o SDK conclui sobre `roster`."""
    fold = follow_log(world.workspace_id, world.token.identity_digest, world.log)
    own = bundle_digest(world.token.key_id, world.token.public_keys)
    return check_roster(fold, roster, key_id=world.token.key_id, own_bundle_digest=own)


def test_the_current_roster_gives_the_tokens_line() -> None:
    """🇺🇸 Groups and capabilities come from the roster. 🇧🇷 Grupos e capacidades vêm do rol."""
    world = TrustWorld()
    own = check(world, world.roster())
    assert own.groups == ("sg1", "sg2")
    assert own.capabilities == ("patients.view", "patients.edit")


@pytest.mark.parametrize("roster", [None, [], {}, {"entries": 1.5}, {"entries": [], "link_uses": {}}])
def test_a_roster_the_log_does_not_point_at_is_refused(roster: Any) -> None:
    """🇺🇸 Another roster, or something that is not one. 🇧🇷 Outro rol, ou algo que não é um."""
    with pytest.raises(TrustError, match="not the one the log points at"):
        check(TrustWorld(), roster)


def test_widening_the_tokens_groups_changes_the_digest() -> None:
    """🇺🇸 The vault cannot grant what no admin signed. 🇧🇷 O cofre não concede o que nenhum admin assinou."""
    world = TrustWorld(groups=("sg1", "sg2"))
    with pytest.raises(TrustError, match="not the one the log points at"):
        check(world, world.roster(groups=["sg1", "sg2", "admin"]))


@pytest.mark.parametrize(
    ("own", "reason"),
    [
        ({"recipient_id": "svc_other"}, "not in the roster"),
        ({"kind": "person"}, "not in the roster"),
        ({"bundle_digest": "C" * 42 + "A"}, "not in the roster"),
        ({"groups": "sg1"}, "malformed"),
    ],
)
def test_a_signed_roster_that_does_not_list_this_key_is_refused(own: dict[str, Any], reason: str) -> None:
    """🇺🇸 Even one an admin signed: a token taken out opens nothing. 🇧🇷 Mesmo assinado: token retirado não abre nada."""
    world = TrustWorld()
    roster = world.roster(**own)
    world.checkpoint(reason="member_removed", roster=world.point_at(roster))
    with pytest.raises(TrustError, match=reason):
        check(world, roster)


def test_a_signed_roster_without_the_owner_is_refused() -> None:
    """🇺🇸 A hostile admin cannot leave the owner out. 🇧🇷 Um admin hostil não deixa o dono de fora."""
    world = TrustWorld()
    roster = world.roster()
    roster["entries"] = roster["entries"][1:]
    world.checkpoint(reason="member_removed", roster=world.point_at(roster))
    with pytest.raises(TrustError, match="leaves the owner out"):
        check(world, roster)
