"""🇺🇸 The keys of the token's groups (`docs/PROTOCOL.md §5`): the signed log, the roster it points at, the sealed keys.

The answers are a real founding entry and a real seal (`_trust.py`), so a
green run proves the SDK follows the log from the anchor in the token, finds
itself in the roster and opens the group key the log commits to. The chain
of older generations (`…/security-groups/{id}/generations`) is not here: it
takes a rotated group, which the vault covers in its own route tests.

🇧🇷 As chaves dos grupos do token (`docs/PROTOCOL.md §5`): o log assinado, o rol que ele aponta, as chaves seladas.

As respostas são uma entrada de fundação e um selo de verdade (`_trust.py`),
então uma rodada verde prova que o SDK segue o log a partir da âncora do
token, se acha no rol e abre a chave de grupo com que o log se compromete. A
cadeia de gerações antigas (`…/security-groups/{id}/generations`) não está
aqui: ela pede um grupo girado, que o cofre cobre nos próprios testes de rota.
"""

from __future__ import annotations

from typing import Any

from _trust import GROUP_ID, GROUP_KEY, WORKSPACE_ID, founding_entry, member_key, roster
from pact import Pact, match

from diagnos.session.key_source import VaultKeySource
from diagnos.session.keyring import Keyring

from _identity import token
from _wire import (
    B64URL,
    EXTERNAL_PREFIX,
    declare_clock,
    instant,
    literal,
    ok,
    path,
    sealed,
    session_keys,
    signed_headers,
    workspace_state,
)
from conftest import make_transport

_WORKSPACE = f"{EXTERNAL_PREFIX}/workspaces/{WORKSPACE_ID}"
_PATTERN = rf"^{EXTERNAL_PREFIX}/workspaces/[^/]+"
_EXPRESSION = f"{EXTERNAL_PREFIX}/workspaces/${{workspace_id}}"
STATE = "a security group key was sealed for the service account's key"


def _digest(example: str) -> object:
    """🇺🇸 Any base64url text. 🇧🇷 Qualquer texto base64url."""
    return match.regex(example, regex=B64URL)


def _person(person: dict[str, str]) -> dict[str, object]:
    """🇺🇸 Someone the log lists, with their public keys. 🇧🇷 Alguém que o log lista, com as chaves públicas."""
    keys = {name: _digest(value) for name, value in person.items() if name != "member_id"}
    return {"member_id": match.str(person["member_id"]), **keys}


def _entry(entry: dict[str, Any]) -> dict[str, object]:
    """🇺🇸 The founding entry by shape: everything the SDK hashes, checks or follows.

    🇧🇷 A entrada de fundação pela forma: tudo que o SDK resume, confere ou segue.
    """
    state = entry["groups"][GROUP_ID]
    return {
        "seq": literal(1),
        "prev_hash": None,
        "kind": literal("genesis"),
        "epoch": match.int(1),
        "reason": match.str(entry["reason"]),
        "created_at": instant(entry["created_at"]),
        "admins": match.each_like(_person(entry["admins"][0])),
        "identity": {name: _digest(value) for name, value in entry["identity"].items()},
        "owner": _person(entry["owner"]),
        "roster": {"digest": _digest(entry["roster"]["digest"])},
        "groups": match.each_value_matches(
            {GROUP_ID: state}, rules=match.like({"generation": 1, "key_id": "k", "commitment": "c"})
        ),
        "signatures": {name: _digest(value) for name, value in entry["signatures"].items()},
        "links": match.like({}),
    }


def test_the_token_follows_the_log_and_opens_its_groups(pact: Pact) -> None:
    """🇺🇸 `member-keys` → the log checks out → the roster it points at → the sealed key opens to the committed one.

    🇧🇷 `member-keys` → o log confere → o rol que ele aponta → a chave selada abre para a que o log compromete.
    """
    contract = token()
    pair = contract.keypair()
    roster_body = roster(contract.key_id, contract.public_keys)
    entry = founding_entry(roster_body)
    seal = member_key(contract.key_id, contract.public_keys, pair.x25519_public, pair.mlkem768_public)
    digest = entry["roster"]["digest"]
    name, params = workspace_state(STATE, security_group_id=GROUP_ID, roster_digest=digest)
    declare_clock(pact)
    (
        pact.upon_receiving("an SDK process fetches the seals of its service account key")
        .given(name, params)
        .with_request(
            "GET",
            path(
                f"{_WORKSPACE}/member-keys",
                pattern=rf"{_PATTERN}/member-keys$",
                expression=f"{_EXPRESSION}/member-keys",
            ),
        )
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body(
            ok(
                {
                    "log": match.each_like(_entry(entry)),
                    "groups": match.each_like(
                        {
                            "group_id": match.str(GROUP_ID),
                            "member_key": {
                                "key_id": match.str(seal["key_id"]),
                                "recipient_id": match.str(seal["recipient_id"]),
                                "bundle_digest": _digest(seal["bundle_digest"]),
                                "sealed": sealed(seal["sealed"]),
                            },
                        }
                    ),
                }
            ),
            content_type="application/json",
        )
    )
    owner, own = roster_body["entries"]
    (
        pact.upon_receiving("an SDK process reads the roster the log points at")
        .given(name, params)
        .with_request(
            "GET",
            path(
                f"{_WORKSPACE}/trust/roster/{digest}",
                pattern=rf"{_PATTERN}/trust/roster/[A-Za-z0-9_-]{{43}}$",
                expression=f"{_EXPRESSION}/trust/roster/${{roster_digest}}",
            ),
        )
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body(
            ok({"entries": [_roster_line(owner), _roster_line(own)], "link_uses": match.like({})}),
            content_type="application/json",
        )
    )

    with pact.serve() as server:
        source = VaultKeySource(make_transport(str(server.url)), contract)
        source.use_keypair(pair)
        keyring = Keyring(session=session_keys(), source=source)
        keyring.refresh()

    assert keyring.security_group_ids == [GROUP_ID]
    held = keyring.group_key(GROUP_ID)
    assert (held.generation, bytes(held.key.reveal())) == (1, GROUP_KEY)


def _roster_line(line: dict[str, Any]) -> dict[str, object]:
    """🇺🇸 One roster entry; `kind` is literal, because the SDK looks for its own by it. 🇧🇷 Uma linha do rol."""
    body: dict[str, object] = {
        "recipient_id": match.str(line["recipient_id"]),
        "member_id": match.str(line["member_id"]),
        "kind": literal(line["kind"]),
        "role": match.str(line["role"]),
        "bundle_digest": _digest(line["bundle_digest"]),
        "groups": match.each_like(match.str(GROUP_ID)),
    }
    if "capabilities" in line:
        body["capabilities"] = match.each_like(match.str(line["capabilities"][0]))
    return body
