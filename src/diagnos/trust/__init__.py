"""🇺🇸 The workspace's trust log, checked by the SDK itself: who may hand it a key, and which key is the right one.

The vault relays the log, the roster and the sealed group keys, but it is not
believed about any of them. The token carries the digest of the workspace's
identity; from that anchor the SDK checks every entry's signatures and
transitions (`log.py`), then that the roster is the one the log points at and
lists this very key (`roster.py`), then that each group key it opens matches
the commitment in the log (`group_keys.py`). A vault that swaps a key, adds a
recipient or replays an older state is caught here.

🇧🇷 O log de confiança do workspace, conferido pelo próprio SDK: quem pode lhe dar uma chave, e qual é a certa.

O cofre repassa o log, o rol e as chaves de grupo seladas, mas não é
acreditado sobre nada disso. O token leva o digest da identidade do
workspace; dessa âncora o SDK confere as assinaturas e transições de cada
entrada (`log.py`), depois se o rol é o que o log aponta e lista esta mesma
chave (`roster.py`), depois se cada chave de grupo que ele abre bate com o
compromisso no log (`group_keys.py`). Um cofre que troca uma chave, acrescenta
um destinatário ou repete um estado antigo é pego aqui.
"""

from __future__ import annotations

from .digests import bundle_digest, group_commitment, identity_digest
from .entry import LogGroup, Person, TrustEntry
from .fold import TrustFold
from .log import follow_log
from .roster import OwnEntry, check_roster

__all__ = [
    "LogGroup",
    "OwnEntry",
    "Person",
    "TrustEntry",
    "TrustFold",
    "bundle_digest",
    "check_roster",
    "follow_log",
    "group_commitment",
    "identity_digest",
]
