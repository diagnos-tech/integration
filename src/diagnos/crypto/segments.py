"""🇺🇸 A drive file's object: 5 MiB segments, each a secretstream of its own (PROTOCOL §9).

One segment is one part of a multipart upload, so parts can be sent, retried
and read in any order without re-encrypting the rest. What stops a segment
from being moved, dropped or repeated is its key:
`HKDF-SHA256(stream_key, info = "diagnos-node-segment-v1|<ad>|<index>|<count>")`.
A segment in the wrong position, of another object, or of an object with a
different number of segments simply does not open. Inside a segment the frames
are those of `secretstream.py`, 64 KiB of plaintext each, always closed by a
final frame.

🇧🇷 O objeto de um arquivo do drive: segmentos de 5 MiB, cada um com o próprio secretstream (PROTOCOL §9).

Um segmento é uma parte de um upload multipart, então as partes podem ser
enviadas, retentadas e lidas em qualquer ordem sem recifrar o resto. O que
impede um segmento de ser movido, tirado ou repetido é a chave dele:
`HKDF-SHA256(chave_do_stream, info = "diagnos-node-segment-v1|<ad>|<índice>|<total>")`.
Um segmento na posição errada, de outro objeto, ou de um objeto com outro
total de segmentos simplesmente não abre. Dentro do segmento, os frames são os
de `secretstream.py`, de 64 KiB de texto claro, sempre fechados por um frame
final.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Final

from diagnos.errors import CryptoError

from .encoding import b64url_encode
from .hkdf import hkdf_sha256
from .secretstream import decrypt_stream, encrypt_stream, encrypted_size
from .secure import SecretBox

SEGMENT_BYTES: Final = 5 * 1024 * 1024
SEGMENT_LABEL: Final = "diagnos-node-segment-v1"
SEGMENT_CIPHER_BYTES: Final = encrypted_size(SEGMENT_BYTES)
_EMPTY_CIPHER_BYTES: Final = encrypted_size(0)


def segment_count(plaintext_size: int) -> int:
    """🇺🇸 Segments of a file; an empty file has one. 🇧🇷 Segmentos de um arquivo; um arquivo vazio tem um."""
    return max(1, -(-plaintext_size // SEGMENT_BYTES))


def object_size(plaintext_size: int) -> int:
    """🇺🇸 The object's exact size in the bucket, which the reservation declares before anything is sent.

    🇧🇷 O tamanho exato do objeto no bucket, que a reserva declara antes de qualquer envio.
    """
    last = plaintext_size - (segment_count(plaintext_size) - 1) * SEGMENT_BYTES
    return (segment_count(plaintext_size) - 1) * SEGMENT_CIPHER_BYTES + encrypted_size(last)


def _segment_key(stream_key: SecretBox, ad: bytes, index: int, count: int) -> SecretBox:
    """🇺🇸 The key of segment `index` of `count`. 🇧🇷 A chave do segmento `index` de `count`."""
    return hkdf_sha256(stream_key, f"{SEGMENT_LABEL}|{b64url_encode(ad)}|{index}|{count}")


def encrypt_segment(stream_key: SecretBox, ad: bytes, plaintext: bytes, index: int, count: int) -> bytes:
    """🇺🇸 One segment, ready to be sent as one part. 🇧🇷 Um segmento, pronto para ir como uma parte."""
    return b"".join(encrypt_stream(_segment_key(stream_key, ad, index, count), [plaintext]))


def _spans(cipher_size: int) -> list[int]:
    """🇺🇸 Each segment's size, from the object's. 🇧🇷 O tamanho de cada segmento, a partir do tamanho do objeto."""
    full, rest = divmod(cipher_size, SEGMENT_CIPHER_BYTES)
    sizes = [SEGMENT_CIPHER_BYTES] * full + ([rest] if rest else [])
    # 🇺🇸 Only a whole empty file ends in an empty segment. 🇧🇷 Só um arquivo inteiro vazio termina num segmento vazio.
    smallest = _EMPTY_CIPHER_BYTES if len(sizes) == 1 else _EMPTY_CIPHER_BYTES + 1
    if not sizes or sizes[-1] < smallest:
        raise CryptoError(f"object of {cipher_size} bytes does not follow the layout · objeto fora do layout")
    return sizes


class _Reader:
    """🇺🇸 Cuts a byte stream at exact positions. 🇧🇷 Corta um stream de bytes em posições exatas."""

    def __init__(self, source: Iterable[bytes]) -> None:
        """🇺🇸 Nothing is read until asked. 🇧🇷 Nada é lido até ser pedido."""
        self._source = iter(source)
        self._rest = b""

    def take(self, size: int) -> Iterator[bytes]:
        """🇺🇸 The next `size` bytes, in pieces; fewer means a cut object. 🇧🇷 Os próximos `size` bytes, em pedaços."""
        while size > 0:
            piece = self._rest or next(self._source, None)
            if piece is None:
                raise CryptoError("object ends before its last segment · o objeto termina antes do último segmento")
            taken, self._rest = piece[:size], piece[size:]
            size -= len(taken)
            yield taken

    def ensure_finished(self) -> None:
        """🇺🇸 Bytes after the last segment are not part of the file. 🇧🇷 Bytes depois do último não são do arquivo."""
        if self._rest or any(self._source):
            raise CryptoError("bytes after the last segment · bytes depois do último segmento")


def decrypt_object(stream_key: SecretBox, ad: bytes, source: Iterable[bytes], cipher_size: int) -> Iterator[bytes]:
    """🇺🇸 The file's plaintext, one authenticated frame at a time; `cipher_size` is the object's whole size.

    A wrong `cipher_size` changes the segment count and therefore every key,
    so a vault that lies about it gets a `CryptoError`, never a shorter file.

    🇧🇷 O texto claro do arquivo, um frame autenticado por vez; `cipher_size` é o tamanho inteiro do objeto.

    Um `cipher_size` errado muda o total de segmentos e com ele toda chave,
    então um cofre que mente sobre ele leva um `CryptoError`, nunca um arquivo
    mais curto.
    """
    spans = _spans(cipher_size)
    reader = _Reader(source)
    for index, span in enumerate(spans):
        yield from decrypt_stream(_segment_key(stream_key, ad, index, len(spans)), reader.take(span))
    reader.ensure_finished()
