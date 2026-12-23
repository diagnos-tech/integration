"""🇺🇸 Deterministic stand-ins for the vault's side of the cryptography, so the contract file never churns.

A Pact file records the *examples* each interaction was defined with. The
examples the SDK has to actually open — a sealed session, a sealed group key,
an encrypted record — must therefore be real ciphertext under keys the test
controls, and they must come out byte-identical on every run, or
`contracts/diagnos-sdk-diagnos-vault.json` would change on every
`make contract` without the contract having changed at all.

So every random input the protocol normally draws (ephemeral X25519 secret,
ML-KEM encapsulation coin, AEAD nonces) is derived here from a fixed label
with SHA-256. This is a test oracle, never a pattern to copy:
reusing a nonce under a real key is exactly what the SDK is built to never do.
Only `pynacl`, `kyber-py` and `cryptography` are used — independent
implementations, so a contract test that passes also cross-checks the Rust
enclave against a second implementation of `docs/PROTOCOL.md §4–§9`.

🇧🇷 Substitutos determinísticos do lado do cofre na criptografia, para o arquivo de contrato nunca mudar à toa.

Um arquivo Pact grava os *exemplos* com que cada interação foi definida. Os
exemplos que o SDK precisa de fato abrir — uma sessão selada, uma chave de
grupo selada, um registro cifrado — precisam então ser ciphertext de verdade
sob chaves que o teste controla, e precisam sair idênticos byte a byte em toda rodada, senão
`contracts/diagnos-sdk-diagnos-vault.json` mudaria a cada `make contract` sem
o contrato ter mudado nada.

Por isso toda entrada aleatória que o protocolo normalmente sorteia (secreta
X25519 efêmera, moeda do encapsulamento ML-KEM, nonces de AEAD) é derivada
aqui de um rótulo fixo com SHA-256. Isto é um oráculo de teste, nunca um
padrão a copiar: reusar nonce sob uma chave de verdade é exatamente o que o
SDK foi feito para nunca fazer. Só `pynacl`, `kyber-py` e `cryptography` são
usados — implementações independentes, então um teste de contrato que
passa também confere o enclave Rust contra uma segunda implementação de `docs/PROTOCOL.md §4–§9`.
"""

from __future__ import annotations

import base64
import hashlib
import struct
from dataclasses import dataclass

import nacl.bindings as nb
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from kyber_py.ml_kem import ML_KEM_768

# 🇺🇸 Frozen wire constant (`docs/PROTOCOL.md §6`) — the `imgexam-` prefix is historical.
# 🇧🇷 Constante de fio congelada (`docs/PROTOCOL.md §6`) — o prefixo `imgexam-` é histórico.
HYBRID_SEAL_INFO = b"imgexam-sdk-hybrid-seal-v1"


def fixed_bytes(label: str, length: int = 32) -> bytes:
    """🇺🇸 `length` bytes derived from `label` — the same label always gives the same bytes.

    🇧🇷 `length` bytes derivados de `label` — o mesmo rótulo sempre dá os mesmos bytes.
    """
    output = b""
    counter = 0
    while len(output) < length:
        output += hashlib.sha256(f"diagnos-contract/{label}/{counter}".encode()).digest()
        counter += 1
    return output[:length]


def b64url(data: bytes) -> str:
    """🇺🇸 RFC 4648 §5 without padding (`docs/PROTOCOL.md §0`). 🇧🇷 RFC 4648 §5 sem padding."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def seal_to(
    x25519_public: bytes, mlkem768_public: bytes, plaintext: bytes, aad: bytes, *, info: bytes, label: str
) -> dict[str, str]:
    """🇺🇸 Seals `plaintext` to a recipient the way the vault/web app does (`docs/PROTOCOL.md §6`), deterministically.

    🇧🇷 Sela `plaintext` para um destinatário como o cofre/app web faz (`docs/PROTOCOL.md §6`), deterministicamente.
    """
    eph_secret = fixed_bytes(f"{label}/eph")
    eph_public = nb.crypto_scalarmult_base(eph_secret)
    shared_1 = nb.crypto_scalarmult(eph_secret, x25519_public)
    shared_2, kem_ciphertext = ML_KEM_768._encaps_internal(mlkem768_public, fixed_bytes(f"{label}/kem"))
    encapsulation = eph_public + kem_ciphertext
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info + encapsulation).derive(shared_1 + shared_2)
    nonce = fixed_bytes(f"{label}/nonce", 12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return {"salt": b64url(encapsulation), "nonce": b64url(nonce), "ciphertext": b64url(ciphertext)}


# -- the vault's envelope (`docs/PROTOCOL.md §7`) --------------------------------


def canonical(purpose: str, *fields: str) -> bytes:
    """🇺🇸 `0x01 ‖ lp("diagnos") ‖ lp(purpose) ‖ lp(field)…`, `lp` being a 2-byte length and the text.

    🇧🇷 `0x01 ‖ lp("diagnos") ‖ lp(propósito) ‖ lp(campo)…`, sendo `lp` 2 bytes de comprimento e o texto.
    """
    encoded = [text.encode("utf-8") for text in ("diagnos", purpose, *fields)]
    return b"\x01" + b"".join(struct.pack(">H", len(text)) + text for text in encoded)


def derive(parent: bytes, label: str, *ids: str) -> bytes:
    """🇺🇸 A key under `parent`: BLAKE2b-256 keyed by it. 🇧🇷 Uma chave sob `parent`: BLAKE2b-256 com ela como chave."""
    return hashlib.blake2b(canonical(f"kdf/{label}", *ids), key=parent, digest_size=32).digest()


@dataclass(frozen=True)
class Place:
    """🇺🇸 Where one envelope belongs, written by hand in the tests — never imported from the SDK.

    The oracle must not use the SDK's own table (`crypto/labels.py`), or a
    wrong label would agree with itself.

    🇧🇷 A que lugar um envelope pertence, escrito à mão nos testes — nunca importado do SDK.

    O oráculo não pode usar a tabela do próprio SDK (`crypto/labels.py`),
    senão um rótulo errado concordaria consigo mesmo.
    """

    label: str
    kdf: tuple[str, ...]
    ad: tuple[str, ...]
    block: int = 0

    def key(self, parent: bytes) -> bytes:
        """🇺🇸 The key derived for this place. 🇧🇷 A chave derivada para este lugar."""
        return derive(parent, self.label, *self.kdf)

    def associated_data(self) -> bytes:
        """🇺🇸 What binds the ciphertext here. 🇧🇷 O que prende o cifrado aqui."""
        return canonical(f"ad/{self.label}", "v1", *self.ad)


def _pad(plaintext: bytes, block: int) -> bytes:
    """🇺🇸 `0x80` and zeros up to the next block. 🇧🇷 `0x80` e zeros até o próximo bloco."""
    if not block:
        return plaintext
    return plaintext + b"\x80" + bytes(block - 1 - len(plaintext) % block)


def _seal(parent: bytes, place: Place, plaintext: bytes, label: str) -> tuple[bytes, bytes]:
    """🇺🇸 XChaCha20-Poly1305 with a fixed nonce. 🇧🇷 XChaCha20-Poly1305 com nonce fixo."""
    nonce = fixed_bytes(f"{label}/nonce", 24)
    padded = _pad(plaintext, place.block)
    sealed = nb.crypto_aead_xchacha20poly1305_ietf_encrypt(padded, place.associated_data(), nonce, place.key(parent))
    return nonce, sealed


def seal_json(parent: bytes, place: Place, plaintext: bytes, *, label: str) -> dict[str, object]:
    """🇺🇸 A wrapped key or a summary: `{version, nonce, ciphertext}`. 🇧🇷 Uma chave embrulhada ou um resumo."""
    nonce, sealed = _seal(parent, place, plaintext, label)
    return {"version": 1, "nonce": b64url(nonce), "ciphertext": b64url(sealed)}


def seal_body(parent: bytes, place: Place, plaintext: bytes, *, label: str) -> bytes:
    """🇺🇸 A stored object: `0x01 ‖ nonce(24) ‖ ciphertext‖tag`. 🇧🇷 Um objeto guardado."""
    nonce, sealed = _seal(parent, place, plaintext, label)
    return b"\x01" + nonce + sealed


def open_body(parent: bytes, place: Place, body: bytes) -> bytes:
    """🇺🇸 The inverse of `seal_body`, padding removed. 🇧🇷 O inverso de `seal_body`, sem o preenchimento."""
    assert body[0] == 1
    padded: bytes = nb.crypto_aead_xchacha20poly1305_ietf_decrypt(
        body[25:], place.associated_data(), body[1:25], place.key(parent)
    )
    return padded.rstrip(b"\x00")[:-1] if place.block else padded


def body_length(plaintext: bytes, block: int) -> int:
    """🇺🇸 The size of `seal_body`'s output, declared in every reservation. 🇧🇷 O tamanho que toda reserva declara."""
    return 1 + 24 + len(_pad(plaintext, block)) + 16


def sse_c_headers(key: bytes) -> dict[str, str]:
    """🇺🇸 The three SSE-C headers of a storage key, in standard base64. 🇧🇷 Os três headers de SSE-C de uma chave."""
    # 🇺🇸 MD5 here is R2's integrity check of the key, not a security primitive.
    # 🇧🇷 O MD5 aqui é a checagem de integridade da chave pelo R2, não uma primitiva de segurança.
    digest = hashlib.md5(key, usedforsecurity=False).digest()
    return {
        "x-amz-server-side-encryption-customer-algorithm": "AES256",
        "x-amz-server-side-encryption-customer-key": base64.b64encode(key).decode("ascii"),
        "x-amz-server-side-encryption-customer-key-md5": base64.b64encode(digest).decode("ascii"),
    }


# -- a file's object (`docs/PROTOCOL.md §9`) -------------------------------------

SEGMENT_BYTES = 5 * 1024 * 1024
FRAME_BYTES = 64 * 1024
_TAG_MESSAGE = nb.crypto_secretstream_xchacha20poly1305_TAG_MESSAGE
_TAG_FINAL = nb.crypto_secretstream_xchacha20poly1305_TAG_FINAL


def _segment_key(stream_key: bytes, associated_data: bytes, index: int, count: int) -> bytes:
    """🇺🇸 Each segment has its own key, bound to its position and to how many there are. 🇧🇷 Chave por segmento."""
    info = f"diagnos-node-segment-v1|{b64url(associated_data)}|{index}|{count}".encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(stream_key)


def segment_length(plaintext: int) -> int:
    """🇺🇸 `header(24)`, then `len(4) ‖ frame ‖ tag(17)` per 64 KiB and one final frame. 🇧🇷 O tamanho de um segmento."""
    return 24 + plaintext + (plaintext // FRAME_BYTES + 1) * 21


def seal_file(stream_key: bytes, place: Place, plaintext: bytes) -> bytes:
    """🇺🇸 A one-segment file as the web app writes it: `header(24) ‖ (len_u32_be ‖ frame)*`, the last frame `FINAL`.

    libsodium draws the header itself, so this body is not deterministic;
    it never enters the contract.

    🇧🇷 Um arquivo de um segmento como o app web grava: `header(24) ‖ (len_u32_be ‖ frame)*`, o último `FINAL`.

    A libsodium sorteia o header sozinha, então este corpo não é
    determinístico; ele nunca entra no contrato.
    """
    key = _segment_key(stream_key, place.associated_data(), 0, 1)
    state = nb.crypto_secretstream_xchacha20poly1305_state()
    out = bytearray(nb.crypto_secretstream_xchacha20poly1305_init_push(state, key))
    full = len(plaintext) - len(plaintext) % FRAME_BYTES
    for start in range(0, full, FRAME_BYTES):
        piece = plaintext[start : start + FRAME_BYTES]
        frame = nb.crypto_secretstream_xchacha20poly1305_push(state, piece, tag=_TAG_MESSAGE)
        out += struct.pack(">I", len(frame)) + frame
    frame = nb.crypto_secretstream_xchacha20poly1305_push(state, plaintext[full:], tag=_TAG_FINAL)
    out += struct.pack(">I", len(frame)) + frame
    return bytes(out)


def open_segment(stream_key: bytes, place: Place, body: bytes, index: int = 0, count: int = 1) -> bytes:
    """🇺🇸 One segment back to plaintext; fails unless the last frame is `FINAL` and nothing follows it.

    🇧🇷 Um segmento de volta ao texto; falha a menos que o último frame seja `FINAL` e nada venha depois dele.
    """
    key = _segment_key(stream_key, place.associated_data(), index, count)
    header_bytes = nb.crypto_secretstream_xchacha20poly1305_HEADERBYTES
    state = nb.crypto_secretstream_xchacha20poly1305_state()
    nb.crypto_secretstream_xchacha20poly1305_init_pull(state, body[:header_bytes], key)
    offset, plaintext = header_bytes, bytearray()
    while True:
        (length,) = struct.unpack(">I", body[offset : offset + 4])
        message, tag = nb.crypto_secretstream_xchacha20poly1305_pull(state, body[offset + 4 : offset + 4 + length])
        plaintext += message
        offset += 4 + length
        if tag == _TAG_FINAL:
            if offset != len(body):
                raise ValueError("bytes after the FINAL frame")
            return bytes(plaintext)
