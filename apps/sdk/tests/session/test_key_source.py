"""🇺🇸 `VaultKeySource` over a real transport: which group keys open, which stay closed, and how far back they reach.

🇧🇷 `VaultKeySource` sobre um transporte de verdade: que chaves de grupo abrem, quais ficam fechadas, e até onde voltam.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from _token_vault import Bench, Tamper, success
from _trust_world import Generation, TrustWorld

from diagnos.errors import ProtocolError, TrustError
from diagnos.session.key_source import VaultKeySource
from diagnos.session.keyring import GroupKeyUnavailable


def member_keys(change: Callable[[dict[str, Any]], None], world: TrustWorld) -> Tamper:
    """🇺🇸 Answers `member-keys` with `change` applied to the honest answer. 🇧🇷 `member-keys` adulterado."""

    def tamper(request: httpx.Request) -> httpx.Response | None:
        """🇺🇸 Only that route. 🇧🇷 Só essa rota."""
        if not request.url.path.endswith("/member-keys"):
            return None
        answer = world.member_keys(int(request.url.params.get("after_seq", 0)))
        change(answer)
        return success(answer)

    return tamper


def test_every_granted_group_opens_to_the_key_the_log_commits_to() -> None:
    """🇺🇸 Both groups, at generation 1, one roster fetch. 🇧🇷 Os dois grupos, na geração 1, um rol buscado."""
    bench = Bench()
    keyring = bench.unlock()
    assert keyring.security_group_ids == ["sg1", "sg2"]
    held = keyring.group_key("sg1")
    assert (held.generation, bytes(held.key.reveal())) == (1, bench.raw("sg1"))
    assert [call.split("/")[1] for call in bench.vault.calls] == ["session", "member-keys", "trust"]


@pytest.mark.parametrize(
    "change",
    [
        lambda item: item["member_key"].update(key_id="key_unknown"),
        lambda item: item["member_key"]["sealed"].update(nonce="AAAAAAAAAAAAAAAA"),
        lambda item: item.update(member_key=None),
    ],
    ids=["unknown_key", "altered_seal", "no_seal"],
)
def test_one_bad_seal_closes_one_group(change: Callable[[dict[str, Any]], None]) -> None:
    """🇺🇸 The other group keeps working, and the closed one says why. 🇧🇷 O outro segue, e o fechado diz por quê."""
    bench = Bench()
    bench.tamper = member_keys(lambda answer: change(answer["groups"][0]), bench.world)
    keyring = bench.unlock()
    assert keyring.security_group_ids == ["sg2"]
    with pytest.raises(GroupKeyUnavailable, match="sg1"):
        keyring.group_key("sg1")


def test_a_key_the_vault_chose_does_not_match_the_commitment() -> None:
    """🇺🇸 A perfectly good seal of the wrong key — what a hostile vault could make — is refused.

    🇧🇷 Um selo perfeito da chave errada — o que um cofre hostil conseguiria fazer — é recusado.
    """
    bench = Bench()
    forged = bench.world.seal("sg1", raw=b"\x07" * 32)
    bench.tamper = member_keys(lambda answer: answer["groups"][0].update(member_key=forged), bench.world)
    keyring = bench.unlock()
    assert "not the log's" in keyring.closed_groups["sg1"]


def test_a_seal_moved_between_groups_does_not_open() -> None:
    """🇺🇸 The place is part of the seal. 🇧🇷 O lugar faz parte do selo."""
    bench = Bench()

    def swap(answer: dict[str, Any]) -> None:
        """🇺🇸 `sg2`'s seal in `sg1`'s place. 🇧🇷 O selo de `sg2` no lugar do de `sg1`."""
        answer["groups"][0]["member_key"]["sealed"] = answer["groups"][1]["member_key"]["sealed"]

    bench.tamper = member_keys(swap, bench.world)
    assert bench.unlock().security_group_ids == ["sg2"]


def test_a_group_outside_the_roster_is_ignored() -> None:
    """🇺🇸 The vault cannot add a group by sending its seal. 🇧🇷 O cofre não acrescenta um grupo mandando o selo."""
    bench = Bench()
    bench.world.granted = ["sg1"]
    bench.world.checkpoint(reason="member_changed")
    extra = {"group_id": "sg2", "member_key": bench.world.seal("sg2")}
    bench.tamper = member_keys(lambda answer: answer["groups"].append(extra), bench.world)
    assert bench.unlock().security_group_ids == ["sg1"]


def test_a_dishonest_log_leaves_no_session_behind() -> None:
    """🇺🇸 `unlock` fails whole: no keyring, no pair. 🇧🇷 O `unlock` falha inteiro: sem chaveiro, sem par."""
    bench = Bench()
    bench.tamper = member_keys(lambda answer: answer["log"].pop(0), bench.world)
    with pytest.raises(TrustError):
        bench.unlock()
    assert bench.manager.session_keys() is None


def test_a_malformed_answer_is_a_protocol_error() -> None:
    """🇺🇸 Not even the right shape. 🇧🇷 Nem a forma certa."""
    bench = Bench(lambda request: success([]) if request.url.path.endswith("/member-keys") else None)
    with pytest.raises(ProtocolError):
        bench.unlock()


def test_refresh_continues_the_log_and_keeps_the_old_generation() -> None:
    """🇺🇸 After a rotation only the new entry is read, and what the old key wrapped still opens.

    🇧🇷 Depois de uma rotação só a entrada nova é lida, e o que a chave antiga embrulhou ainda abre.
    """
    bench = Bench()
    keyring = bench.unlock()
    bench.world.rotate_group("sg1")
    assert bytes(keyring.group_key_at("sg1", 2).reveal()) == bench.raw("sg1", 2)
    assert keyring.group_key("sg1").generation == 2
    assert bytes(keyring.group_key_at("sg1", 1).reveal()) == bench.raw("sg1", 1)
    assert not any("generations" in call for call in bench.vault.calls)


def test_older_generations_are_reached_down_the_chain_once() -> None:
    """🇺🇸 A token born at generation 5 walks back page by page, and remembers the way.

    🇧🇷 Um token nascido na geração 5 volta página a página, e lembra o caminho.
    """
    bench = Bench()
    for _ in range(4):
        bench.world.rotate_group("sg1")
    keyring = bench.unlock()
    assert bytes(keyring.group_key_at("sg1", 2).reveal()) == bench.raw("sg1", 2)
    walked = len(bench.vault.calls)
    assert bytes(keyring.group_key_at("sg1", 3).reveal()) == bench.raw("sg1", 3)
    assert len(bench.vault.calls) == walked
    assert bytes(keyring.group_key_at("sg1", 1).reveal()) == bench.raw("sg1", 1)


def test_a_wrong_link_in_the_chain_does_not_open() -> None:
    """🇺🇸 A record that names another key for a generation is refused. 🇧🇷 Registro que nomeia outra chave é recusado."""
    bench = Bench()
    bench.world.rotate_group("sg1")
    page = bench.world.generations_page("sg1", None)
    page["generations"][1]["key_id"] = "key_other"
    keyring = bench.unlock()
    bench.tamper = lambda request: success(page) if request.url.path.endswith("/generations") else None
    with pytest.raises(Exception, match="group-key-chain-wrap"):
        keyring.group_key_at("sg1", 1)


def _with_gap(bench: Bench) -> dict[str, Any]:
    """🇺🇸 Generation 4 marks a gap over 2 and 3: its record points at 1. 🇧🇷 A geração 4 marca uma lacuna em 2 e 3."""
    for _ in range(3):
        bench.world.rotate_group("sg1")
    bench.world.generations["sg1"][3].gap = {"after": 1, "upto": 3}
    return bench.world.generations_page("sg1", None, page=9)


def test_a_gap_is_crossed_by_the_chain_and_entered_by_a_bridge() -> None:
    """🇺🇸 Outside the gap the chain is enough; inside it only a published bridge. 🇧🇷 Dentro da lacuna só por ponte."""
    bench = Bench()
    page = _with_gap(bench)
    seen: list[Generation] = bench.world.generations["sg1"]
    keyring = bench.unlock()
    bench.tamper = lambda request: success(page) if request.url.path.endswith("/generations") else None
    assert bytes(keyring.group_key_at("sg1", 1).reveal()) == seen[0].raw
    with pytest.raises(GroupKeyUnavailable, match="generation 2"):
        keyring.group_key_at("sg1", 2)

    page["generations"][0]["bridge_wraps"] = {"3": bench.world.chain_wrap("sg1", seen[3], seen[2])}
    assert bytes(keyring.group_key_at("sg1", 2).reveal()) == seen[1].raw


def test_a_generation_that_does_not_exist_is_unavailable() -> None:
    """🇺🇸 A record that claims a future generation asks once, then says so. 🇧🇷 Geração futura: pergunta uma vez."""
    bench = Bench()
    keyring = bench.unlock()
    with pytest.raises(GroupKeyUnavailable, match="generation 9"):
        keyring.group_key_at("sg1", 9)


def test_a_group_taken_away_loses_its_keys() -> None:
    """🇺🇸 Refresh after the roster dropped a group: its keys are wiped. 🇧🇷 Grupo retirado do rol: chaves apagadas."""
    bench = Bench()
    keyring = bench.unlock()
    taken = keyring.group_key("sg2").key
    bench.world.granted = ["sg1"]
    bench.world.checkpoint(reason="member_changed")
    keyring.refresh()
    assert taken.is_wiped
    assert keyring.security_group_ids == ["sg1"]


def test_nothing_opens_without_the_tokens_pair() -> None:
    """🇺🇸 A source outside a session refuses. 🇧🇷 Uma fonte fora de sessão recusa."""
    bench = Bench()
    keyring = bench.unlock()
    with pytest.raises(Exception, match="no live session"):
        VaultKeySource(bench.transport, bench.world.token).refresh(keyring)
