"""🇺🇸 The vault's one byte encoding for everything that is hashed, signed or bound to a ciphertext (PROTOCOL §7).

`canonical(purpose, fields)` is `0x01 ‖ lp("diagnos") ‖ lp(purpose) ‖ lp(field)…`,
where `lp` is a 2-byte big-endian length followed by the UTF-8 of the NFC
form. The length prefixes are what make it injective: `("ab", "c")` and
`("a", "bc")` never collide. The purpose separates domains: a hash made for
one thing never passes for another. A field over 65535 bytes, or a lone
surrogate, is refused rather than truncated or replaced.

🇧🇷 A codificação única do cofre para tudo que é resumido, assinado ou preso a um cifrado (PROTOCOL §7).

`canonical(propósito, campos)` é `0x01 ‖ lp("diagnos") ‖ lp(propósito) ‖
lp(campo)…`, onde `lp` são 2 bytes de comprimento big-endian e o UTF-8 da
forma NFC. Os prefixos de comprimento são o que a torna injetiva:
`("ab", "c")` e `("a", "bc")` nunca colidem. O propósito separa os domínios:
um resumo feito para uma coisa nunca passa por outra. Campo acima de 65535
bytes, ou surrogate solto, é recusado em vez de cortado ou trocado.
"""

from __future__ import annotations

import hashlib
import unicodedata
from typing import Any, Final

from diagnos.errors import CryptoError

from .encoding import b64url_encode
from .jcs import jcs

DIGEST_BYTES: Final = 32
# 🇺🇸 Version of the associated data's shape, always its first field. 🇧🇷 Versão do formato da AD, sempre o 1º campo.
AD_VERSION: Final = "v1"
MAX_FIELD_BYTES: Final = 0xFFFF
# 🇺🇸 16 pieces cover 1 MiB, the most a log entry can weigh. 🇧🇷 16 pedaços cobrem 1 MiB, o máximo de uma entrada do log.
MAX_BODY_PIECES: Final = 16

_VERSION: Final = b"\x01"
_NAMESPACE: Final = "diagnos"


def _length_prefixed(text: str) -> bytes:
    """🇺🇸 `u16be(len) ‖ utf8(nfc(text))`. 🇧🇷 `u16be(len) ‖ utf8(nfc(texto))`."""
    try:
        encoded = unicodedata.normalize("NFC", text).encode("utf-8")
    except UnicodeEncodeError:
        raise CryptoError("canonical: lone surrogate in a field · surrogate solto num campo") from None
    if len(encoded) > MAX_FIELD_BYTES:
        raise CryptoError(
            f"canonical: field of {len(encoded)} bytes, the limit is {MAX_FIELD_BYTES} · campo longo demais"
        )
    return len(encoded).to_bytes(2, "big") + encoded


def canonical(purpose: str, *fields: str) -> bytes:
    """🇺🇸 The bytes of `fields` under `purpose`; see the module docstring.

    🇧🇷 Os bytes de `fields` sob `purpose`; ver a docstring do módulo.
    """
    return _VERSION + b"".join(_length_prefixed(text) for text in (_NAMESPACE, purpose, *fields))


def associated_data(purpose: str, *fields: str) -> bytes:
    """🇺🇸 The associated data of an envelope: its purpose, the format version and the ids it belongs to.

    🇧🇷 A AD de um envelope: o propósito, a versão do formato e os ids a que ele pertence.
    """
    return canonical(f"ad/{purpose}", AD_VERSION, *fields)


def digest(purpose: str, *fields: str) -> str:
    """🇺🇸 BLAKE2b-256 of `canonical(purpose, fields)`, in base64url.

    🇧🇷 BLAKE2b-256 de `canonical(propósito, campos)`, em base64url.
    """
    return b64url_encode(hashlib.blake2b(canonical(purpose, *fields), digest_size=DIGEST_BYTES).digest())


def _body_fields(body: Any) -> list[str]:
    """🇺🇸 The JSON body as one field, or as a count and its 65535-character pieces when it does not fit in one.

    🇧🇷 O corpo JSON como um campo, ou como a quantidade e os pedaços de 65535 caracteres quando não cabe em um.
    """
    text = jcs(body)
    if not unicodedata.is_normalized("NFC", text):
        # 🇺🇸 The digest covers the NFC form, so another spelling of the same id would pass unnoticed.
        # 🇧🇷 O digest cobre a forma NFC, então outra grafia do mesmo id passaria sem ninguém notar.
        raise CryptoError("canonical: body is not in NFC form · o corpo não está na forma NFC")
    if len(text) <= MAX_FIELD_BYTES:
        return [text]
    pieces = [text[start : start + MAX_FIELD_BYTES] for start in range(0, len(text), MAX_FIELD_BYTES)]
    if len(pieces) > MAX_BODY_PIECES:
        raise CryptoError(
            f"canonical: body in {len(pieces)} pieces, the limit is {MAX_BODY_PIECES} · corpo grande demais"
        )
    return [str(len(pieces)), *pieces]


def body_digest(purpose: str, fields: tuple[str, ...], body: Any) -> str:
    """🇺🇸 The digest of a JSON body under a domain, `fields` before it. 🇧🇷 O digest de um corpo JSON sob um domínio."""
    return digest(purpose, *fields, *_body_fields(body))
