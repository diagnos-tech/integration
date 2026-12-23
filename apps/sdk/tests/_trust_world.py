"""🇺🇸 `TrustWorld`: a workspace's trust, made for real — identity, owner, admins, groups, roster, signed log, seals.

Everything the web app does when it manages a workspace, in miniature:
entries are hashed and signed with actual Ed25519 + ML-DSA-65 keys, group
keys sealed to the token's own public keys. So a test that alters one byte,
drops an entry or signs with the wrong person exercises the SDK's actual
checks, and a test double can answer `member-keys` like the vault does.

🇧🇷 `TrustWorld`: a confiança de um workspace, de verdade — identidade, dono, admins, grupos, rol, log assinado, selos.

Tudo o que o app web faz ao administrar um workspace, em miniatura: as
entradas são resumidas e assinadas com chaves Ed25519 + ML-DSA-65 reais, as
chaves de grupo seladas para as públicas do próprio token. Então um teste que
altera um byte, tira uma entrada ou assina com a pessoa errada exercita as
checagens de verdade do SDK, e um dublê consegue responder `member-keys` como
o cofre.
"""

from __future__ import annotations

import copy
import secrets
from dataclasses import dataclass, field
from typing import Any

from _tokens import mint

from diagnos.crypto import SecretBox, seal_hybrid, wrap_key
from diagnos.crypto.encoding import b64url_decode, b64url_encode
from diagnos.crypto.labels import group_key_chain
from diagnos.crypto.token_keys import TokenKeys
from diagnos.transport.service_token import DiagnosToken
from diagnos.trust.digests import (
    bundle_digest,
    entry_digest,
    entry_transcript,
    group_commitment,
    identity_digest,
    roster_digest,
)
from diagnos.trust.group_keys import Recipient, seal_info, seal_place


@dataclass
class Signer:
    """🇺🇸 Someone (or the workspace itself) with a pair of signing keys. 🇧🇷 Alguém (ou o workspace) com chaves."""

    member_id: str
    keys: TokenKeys = field(default_factory=lambda: TokenKeys.from_seed(SecretBox.random(32)))

    def public(self) -> dict[str, str]:
        """🇺🇸 The four public keys. 🇧🇷 As quatro públicas."""
        return {
            "x25519": b64url_encode(self.keys.x25519_public),
            "ed25519": b64url_encode(self.keys.ed25519_public),
            "ml_kem_768": b64url_encode(self.keys.mlkem768_public),
            "ml_dsa_65": b64url_encode(self.keys.mldsa65_public),
        }

    def person(self) -> dict[str, str]:
        """🇺🇸 How the log lists them. 🇧🇷 Como o log o lista."""
        public = self.public()
        return {
            "member_id": self.member_id,
            "bundle_digest": bundle_digest(self.member_id, public),
            "ed25519": public["ed25519"],
            "ml_dsa_65": public["ml_dsa_65"],
        }


@dataclass
class Generation:
    """🇺🇸 One generation of a group's key, with the clear key the tests need. 🇧🇷 Uma geração, com a chave em claro."""

    number: int
    key_id: str
    raw: bytes
    gap: dict[str, int] | None = None

    def box(self) -> SecretBox:
        """🇺🇸 The key, boxed. 🇧🇷 A chave, numa caixa."""
        return SecretBox.from_bytes(self.raw)


class TrustWorld:
    """🇺🇸 One workspace with an owner, an admin, some groups and one service account token.

    🇧🇷 Um workspace com um dono, um admin, alguns grupos e um token de conta de serviço.
    """

    def __init__(
        self, workspace_id: str = "ws_1", groups: tuple[str, ...] = ("sg1", "sg2"), *, seed: bytes | None = None
    ) -> None:
        """🇺🇸 Genesis, then a checkpoint whose roster lists the token, made from `seed`. 🇧🇷 Funda o workspace."""
        self.workspace_id = workspace_id
        self.identity = Signer("workspace")
        self.owner = Signer("uid_owner")
        self.admin = Signer("uid_admin")
        self.token_text = mint(workspace_id, seed=seed, identity=self.anchor())
        self.token = DiagnosToken.parse(self.token_text, source="test")
        self.generations = {name: [self._generation(name, 1)] for name in groups}
        self.granted = list(groups)
        self.capabilities = ["patients.view", "patients.edit"]
        self.rosters: dict[str, dict[str, Any]] = {}
        self.log: list[dict[str, Any]] = []
        self.epoch = 1
        self.sign_and_append(
            {**self.full_state(), "kind": "genesis", "reason": "workspace_created"},
            {"identity_current": self.identity, "owner": self.owner},
        )
        self.checkpoint(reason="service_account_created", admins=[self.owner.person(), self.admin.person()])

    # -- building blocks -----------------------------------------------------

    def anchor(self) -> str:
        """🇺🇸 The identity digest a token minted now would carry. 🇧🇷 O digest que um token feito agora levaria."""
        return identity_digest(self.workspace_id, self.identity.public())

    @staticmethod
    def _generation(name: str, number: int) -> Generation:
        """🇺🇸 A fresh key for a group. 🇧🇷 Uma chave nova para um grupo."""
        return Generation(number, f"key_{name}_{number}_{secrets.token_hex(3)}", secrets.token_bytes(32))

    def _logged(self, name: str) -> dict[str, Any]:
        """🇺🇸 A group's newest generation as the log states it. 🇧🇷 A geração mais nova de um grupo, como no log."""
        newest = self.generations[name][-1]
        commitment = group_commitment(newest.box(), self.workspace_id, name, newest.key_id)
        entry: dict[str, Any] = {"generation": newest.number, "key_id": newest.key_id, "commitment": commitment}
        return entry if newest.gap is None else {**entry, "gap": newest.gap}

    def full_state(self) -> dict[str, Any]:
        """🇺🇸 The fields of an entry that carries the whole state. 🇧🇷 Os campos de uma entrada de estado inteiro."""
        return {
            "admins": [self.owner.person()],
            "identity": self.identity.public(),
            "groups": {name: self._logged(name) for name in self.generations},
            "links": {},
        }

    def roster(self, **own: Any) -> dict[str, Any]:
        """🇺🇸 The owner and this token; `own` overrides the token's line. 🇧🇷 O dono e este token."""
        owner = self.owner.person()
        entries = [
            {
                "recipient_id": owner["member_id"],
                "member_id": owner["member_id"],
                "kind": "person",
                "role": "admin",
                "bundle_digest": owner["bundle_digest"],
                "groups": ["admin", *self.generations],
            },
            {
                "recipient_id": self.token.key_id,
                "member_id": "svc_bot",
                "kind": "service_account_key",
                "role": "member",
                "bundle_digest": bundle_digest(self.token.key_id, self.token.public_keys),
                "groups": list(self.granted),
                "capabilities": list(self.capabilities),
                **own,
            },
        ]
        return {"entries": entries, "link_uses": {}}

    def point_at(self, roster: dict[str, Any]) -> dict[str, str]:
        """🇺🇸 Publishes `roster` and gives what an entry says about it. 🇧🇷 Publica o rol e dá o que a entrada diz."""
        digest = roster_digest(self.workspace_id, roster)
        self.rosters[digest] = roster
        return {"digest": digest}

    # -- entries -------------------------------------------------------------

    def signed(self, body: dict[str, Any], signers: dict[str, Signer]) -> dict[str, Any]:
        """🇺🇸 `body` as the next entry of the log, signed by `signers`, not appended. 🇧🇷 `body` como próxima entrada."""
        last = self.log[-1] if self.log else None
        entry = {
            "seq": last["seq"] + 1 if last else 1,
            "prev_hash": entry_digest(self.workspace_id, last) if last else None,
            "epoch": self.epoch,
            "created_at": "2026-12-01T12:00:00.000Z",
            "owner": self.owner.person(),
            "roster": self.point_at(self.roster()),
            **body,
        }
        return self.resign(entry, signers)

    def resign(self, entry: dict[str, Any], signers: dict[str, Signer]) -> dict[str, Any]:
        """🇺🇸 `entry` with fresh signatures over what it says now. 🇧🇷 `entry` com assinaturas novas sobre o que diz."""
        entry = {name: value for name, value in entry.items() if name != "signatures"}
        transcript = entry_transcript(self.workspace_id, entry["seq"], entry_digest(self.workspace_id, entry))
        signatures = {name: b64url_encode(who.keys.sign_transcript(transcript)) for name, who in signers.items()}
        return {**entry, "signatures": signatures}

    def sign_and_append(self, body: dict[str, Any], signers: dict[str, Signer]) -> None:
        """🇺🇸 One more entry in the log. 🇧🇷 Mais uma entrada no log."""
        self.log.append(self.signed(body, signers))

    def checkpoint(self, *, reason: str = "group_rotated", by: Signer | None = None, **fields: Any) -> None:
        """🇺🇸 An admin's entry: groups, admins, links or a new roster. 🇧🇷 Uma entrada de admin."""
        actor = by or self.owner
        self.sign_and_append(
            {"kind": "checkpoint", "reason": reason, "actor": actor.member_id, **fields}, {"actor": actor}
        )

    def rotate_group(self, name: str) -> None:
        """🇺🇸 Someone left the group: a new generation, stated in the log. 🇧🇷 Alguém saiu do grupo: geração nova."""
        self.generations[name].append(self._generation(name, len(self.generations[name]) + 1))
        self.checkpoint(groups={name: self._logged(name)})

    def rotate_identity(self) -> None:
        """🇺🇸 A new epoch: new identity, every group rotated. 🇧🇷 Uma época nova: identidade nova, todo grupo girado."""
        previous, self.identity = self.identity, Signer("workspace")
        for name, seen in self.generations.items():
            seen.append(self._generation(name, seen[-1].number + 1))
        self.epoch += 1
        self.sign_and_append(
            {**self.full_state(), "kind": "rotation", "reason": "admin_removed", "actor": self.owner.member_id},
            {"actor": self.owner, "identity_previous": previous, "identity_current": self.identity},
        )

    # -- what the vault answers ----------------------------------------------

    def recipient(self) -> Recipient:
        """🇺🇸 The token, as the seals address it. 🇧🇷 O token, como os selos o endereçam."""
        digest = bundle_digest(self.token.key_id, self.token.public_keys)
        return Recipient(self.token.key_id, digest, self.token.keypair())

    def seal(self, name: str, *, raw: bytes | None = None, generation: Generation | None = None) -> dict[str, Any]:
        """🇺🇸 A group's `member_key`: the newest key sealed to the token. 🇧🇷 A `member_key` de um grupo."""
        newest = generation or self.generations[name][-1]
        recipient = self.recipient()
        keys = self.token.public_keys
        sealed = seal_hybrid(
            b64url_decode(keys["x25519"]),
            b64url_decode(keys["ml_kem_768"]),
            raw or newest.raw,
            seal_place(self.workspace_id, name, newest.number, newest.key_id, recipient),
            info=seal_info(recipient.bundle_digest),
        )
        return {
            "workspace_id": self.workspace_id,
            "group_id": name,
            "key_id": newest.key_id,
            "recipient_id": recipient.key_id,
            "member_id": "svc_bot",
            "recipient_kind": "service_account_key",
            "bundle_digest": recipient.bundle_digest,
            "sealed": sealed.to_dict(),
            "sealed_at": "2026-12-01T12:00:00.000Z",
        }

    def member_keys(self, after_seq: int = 0) -> dict[str, Any]:
        """🇺🇸 `GET …/member-keys`. 🇧🇷 `GET …/member-keys`."""
        log = [copy.deepcopy(entry) for entry in self.log if entry["seq"] > after_seq]
        return {"log": log, "groups": [{"group_id": name, "member_key": self.seal(name)} for name in self.granted]}

    def generations_page(self, name: str, below: int | None, page: int = 2) -> dict[str, Any]:
        """🇺🇸 `GET …/security-groups/{id}/generations`, newest first. 🇧🇷 As gerações de um grupo, da mais nova."""
        seen = self.generations[name]
        records = []
        for position in range(len(seen) - 1, -1, -1):
            current = seen[position]
            target = seen[current.gap["after"] - 1] if current.gap and current.gap["after"] else None
            if current.gap is None and position > 0:
                target = seen[position - 1]
            record: dict[str, Any] = {"key_id": current.key_id, "generation": current.number, "epoch": 1}
            if target is not None:
                record["chain_wrap"] = self.chain_wrap(name, current, target)
            records.append(record if current.gap is None else {**record, "gap": current.gap})
        kept = [record for record in records if below is None or record["generation"] < below]
        rest = kept[page:]
        return {"generations": kept[:page], "next_below": rest[0]["generation"] + 1 if rest else None}

    def chain_wrap(self, name: str, holder: Generation, target: Generation) -> dict[str, Any]:
        """🇺🇸 `target`'s key wrapped under `holder`'s. 🇧🇷 A chave de `target` embrulhada sob a de `holder`."""
        place = group_key_chain(self.workspace_id, name, target.number, target.key_id)
        return wrap_key(holder.box(), place, target.box()).to_dict()
