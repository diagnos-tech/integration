"""🇺🇸 JCS (RFC 8785), the canonical JSON text the trust log is hashed over — the subset the vault uses.

Keys are sorted by UTF-16 code units, there is no whitespace, and strings
escape only what JSON requires. Numbers are integers in the range JavaScript
represents exactly: the log has no other kind, so a float here is a broken
body and is refused instead of formatted by a rule both sides would have to
agree on.

🇧🇷 JCS (RFC 8785), o texto JSON canônico sobre o qual o log de confiança é resumido — o subconjunto que o cofre usa.

As chaves vão em ordem de unidades UTF-16, sem espaço, e as strings escapam
só o que o JSON exige. Números são inteiros na faixa que o JavaScript
representa sem perda: o log não tem de outro tipo, então um float aqui é um
corpo quebrado e é recusado, em vez de formatado por uma regra em que os dois
lados teriam de concordar.
"""

from __future__ import annotations

import json
from typing import Any, Final

from diagnos.errors import CryptoError

MAX_SAFE_INTEGER: Final = 2**53 - 1


def _utf16_order(key: str) -> bytes:
    """🇺🇸 JavaScript's string order, as a sort key. 🇧🇷 A ordem de string do JavaScript, como chave de ordenação."""
    return key.encode("utf-16-be", "surrogatepass")


def jcs(value: Any) -> str:
    """🇺🇸 The canonical text of a parsed JSON value; `CryptoError` for what the vault never sends.

    🇧🇷 O texto canônico de um valor JSON já lido; `CryptoError` para o que o cofre nunca manda.
    """
    if value is None or isinstance(value, (bool, str)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int) and abs(value) <= MAX_SAFE_INTEGER:
        return str(value)
    if isinstance(value, list):
        return "[" + ",".join(jcs(item) for item in value) + "]"
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        members = (
            f"{json.dumps(key, ensure_ascii=False)}:{jcs(value[key])}" for key in sorted(value, key=_utf16_order)
        )
        return "{" + ",".join(members) + "}"
    raise CryptoError(f"jcs: {type(value).__name__} has no canonical form here · não tem forma canônica aqui")
