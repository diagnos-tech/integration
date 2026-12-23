"""🇺🇸 `VaultKeySource`: fetches the trust log, the roster and the sealed group keys, and lets `diagnos.trust` judge.

`GET …/member-keys` answers the log since the token's anchor (or since the
last entry this process checked) and this key's newest seal per group;
`GET …/trust/roster/{digest}` the roster the log points at. The state checked
once is kept for the life of the process, so a vault that later answers with
an older log cannot take the SDK back to it.

🇧🇷 `VaultKeySource`: busca o log de confiança, o rol e as chaves de grupo seladas, e deixa `diagnos.trust` julgar.

`GET …/member-keys` responde o log desde a âncora do token (ou desde a última
entrada que este processo conferiu) e o selo mais novo desta chave por grupo;
`GET …/trust/roster/{digest}`, o rol que o log aponta. O estado conferido uma
vez fica pela vida do processo, então um cofre que depois responde com um log
mais velho não leva o SDK de volta a ele.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from diagnos.errors import CryptoError, ProtocolError, SessionExpiredError, TrustError
from diagnos.trust.digests import bundle_digest
from diagnos.trust.fold import TrustFold
from diagnos.trust.group_keys import GenerationChain, GroupKey, Recipient, open_group_key
from diagnos.trust.log import follow_log
from diagnos.trust.roster import OwnEntry, check_roster

from .keyring import Keyring

# 🇺🇸 Type-only: `diagnos.transport` imports `diagnos.session.keyring` at import time.
# 🇧🇷 Só de tipo: `diagnos.transport` importa `diagnos.session.keyring` no import.
if TYPE_CHECKING:
    from diagnos.crypto.hybrid import HybridKeyPair
    from diagnos.transport.http import VaultTransport
    from diagnos.transport.service_token import DiagnosToken

logger = logging.getLogger("diagnos")


class VaultKeySource:
    """🇺🇸 The group keys of one token, as the vault relays them and the log proves them.

    🇧🇷 As chaves de grupo de um token, como o cofre as repassa e o log as prova.
    """

    def __init__(self, transport: VaultTransport, token: DiagnosToken) -> None:
        """🇺🇸 Nothing opens before `use_keypair`. 🇧🇷 Nada abre antes de `use_keypair`."""
        self._transport = transport
        self._anchor = token.identity_digest
        self._base = f"/api/external/v1/workspaces/{token.workspace_id}"
        self._workspace_id = token.workspace_id
        self._key_id = token.key_id
        self._bundle_digest = bundle_digest(token.key_id, token.public_keys)
        self._keypair: HybridKeyPair | None = None
        self._fold: TrustFold | None = None
        self._own: tuple[str, OwnEntry] | None = None

    def use_keypair(self, keypair: HybridKeyPair) -> None:
        """🇺🇸 The token's pair, for the seals; its owner wipes it. 🇧🇷 O par do token, para os selos."""
        self._keypair = keypair

    @property
    def fold(self) -> TrustFold | None:
        """🇺🇸 The state of the log as last checked. 🇧🇷 O estado do log na última conferência."""
        return self._fold

    @property
    def capabilities(self) -> tuple[str, ...]:
        """🇺🇸 What the roster lets this token do. 🇧🇷 O que o rol deixa este token fazer."""
        return self._own[1].capabilities if self._own else ()

    def refresh(self, keyring: Keyring) -> None:
        """🇺🇸 Follow the log to its head, then open every group key the roster grants; one bad seal closes one group.

        🇧🇷 Segue o log até a cabeça, depois abre toda chave de grupo que o rol concede; um selo ruim fecha um grupo.
        """
        if self._keypair is None:
            raise SessionExpiredError("🇺🇸 no live session. 🇧🇷 nenhuma sessão viva.")
        recipient = Recipient(self._key_id, self._bundle_digest, self._keypair)
        query = {"after_seq": self._fold.seq} if self._fold else None
        answer = self._transport.get(f"{self._base}/member-keys", query=query)
        if not isinstance(answer, dict) or not isinstance(answer.get("log"), list):
            raise ProtocolError("🇺🇸 malformed member-keys answer. 🇧🇷 resposta de member-keys malformada.")
        fold = follow_log(self._workspace_id, self._anchor, answer["log"], self._fold)
        own = self._own_entry(fold)
        self._fold = fold
        opened: dict[str, GroupKey] = {}
        closed = dict.fromkeys(own.groups, "not delivered yet · ainda não entregue")
        for item in answer.get("groups") or []:
            group_id = str(item.get("group_id"))
            if group_id not in closed:
                continue
            try:
                opened[group_id] = open_group_key(fold, recipient, group_id, item.get("member_key") or {})
                del closed[group_id]
            except (CryptoError, TrustError) as exc:
                closed[group_id] = str(exc)
                logger.warning("group %s stays closed: %s", group_id, exc)
        keyring.replace_group_keys(opened, closed)

    def _own_entry(self, fold: TrustFold) -> OwnEntry:
        """🇺🇸 This token's line of the current roster, fetched only when the log points at a new one.

        🇧🇷 A linha deste token no rol corrente, buscada só quando o log aponta para um novo.
        """
        if self._own is None or self._own[0] != fold.roster_digest:
            roster: Any = self._transport.get(f"{self._base}/trust/roster/{fold.roster_digest}")
            own = check_roster(fold, roster, key_id=self._key_id, own_bundle_digest=self._bundle_digest)
            self._own = (fold.roster_digest, own)
        return self._own[1]

    def descend(self, start: GroupKey, generation: int) -> list[GroupKey]:
        """🇺🇸 The keys from `start` down to `generation`, reading only the pages it needs.

        🇧🇷 As chaves de `start` até `generation`, lendo só as páginas de que precisa.
        """
        if self._fold is None:
            return []
        records: dict[int, dict[str, Any]] = {}
        chain = GenerationChain(self._fold, start.group_id, records)
        reached: list[GroupKey] = []
        current = start
        while current.generation > generation:
            following = chain.step(current, generation)
            if isinstance(following, int):
                if not self._load(start.group_id, following, records):
                    return reached
            elif following is None:
                return reached
            else:
                reached.append(following)
                current = following
        return reached

    def _load(self, group_id: str, generation: int, records: dict[int, dict[str, Any]]) -> bool:
        """🇺🇸 One page of the chain starting at `generation`; `False` if it is not there. 🇧🇷 Uma página da cadeia."""
        path = f"{self._base}/security-groups/{quote(group_id, safe='')}/generations"
        page = self._transport.get(path, query={"below": generation + 1})
        for record in page.get("generations") or []:
            records[int(record["generation"])] = record
        return generation in records
