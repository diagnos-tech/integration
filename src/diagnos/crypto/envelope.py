"""🇺🇸 The vault's data envelope: XChaCha20-Poly1305 under a derived key, bound to its place (PROTOCOL §7).

Every envelope is described by a `Binding`: which key is derived from the
parent (`label` and `kdf_fields`), which ids go into the associated data
(`ad_fields`), and the padding block that hides the plaintext's exact size.
The bindings live in `labels.py`; this module only applies them. An envelope
moved to another patient, version or workspace does not open: its
associated data no longer matches.

A key goes in and comes out as a `SecretBox` (it never touches the Python
heap); content goes in and comes out as `bytes` (it is the caller's data).
Small envelopes travel as JSON (`AeadEnvelope`); object bodies as raw bytes,
`0x01 ‖ nonce(24) ‖ ciphertext‖tag`, because base64 would only add a third to
bandwidth and billable storage.

🇧🇷 O envelope de dado do cofre: XChaCha20-Poly1305 sob uma chave derivada, preso ao próprio lugar (PROTOCOL §7).

Todo envelope é descrito por um `Binding`: que chave se deriva da chave-pai
(`label` e `kdf_fields`), que ids entram na AD (`ad_fields`), e o bloco de
preenchimento que esconde o tamanho exato do texto claro. Os bindings moram em
`labels.py`; este módulo só os aplica. Um envelope levado para outro paciente,
versão ou workspace não abre: a AD dele deixa de bater.

Uma chave entra e sai como `SecretBox` (nunca toca o heap do Python); conteúdo
entra e sai como `bytes` (é dado de quem chama). Envelopes pequenos viajam em
JSON (`AeadEnvelope`); corpos de objeto em bytes crus, `0x01 ‖ nonce(24) ‖
ciphertext‖tag`, porque base64 só somaria um terço à banda e ao armazenamento
faturável.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from diagnos import _secure
from diagnos.errors import CryptoError

from .canonical import associated_data, canonical
from .encoding import b64url_decode, b64url_encode
from .secure import SecretBox, SecureError

ENVELOPE_VERSION: Final = 1
NONCE_BYTES: Final = _secure.VAULT_NONCE_BYTES
TAG_BYTES: Final = _secure.VAULT_TAG_BYTES
_HEADER_BYTES: Final = 1 + NONCE_BYTES


@dataclass(frozen=True, slots=True)
class Binding:
    """🇺🇸 Where one envelope belongs: the derived key's label and ids, and the ids its associated data carries.

    🇧🇷 A que lugar um envelope pertence: rótulo e ids da chave derivada, e os ids que a AD leva.
    """

    label: str
    kdf_fields: tuple[str, ...]
    ad_fields: tuple[str, ...]
    padding: int = 0

    def key(self, parent: SecretBox) -> SecretBox:
        """🇺🇸 The key this envelope is sealed under. 🇧🇷 A chave sob a qual este envelope é selado."""
        return derive(parent, self.label, *self.kdf_fields)

    def ad(self) -> bytes:
        """🇺🇸 The associated data. 🇧🇷 A AD."""
        return associated_data(self.label, *self.ad_fields)


@dataclass(frozen=True, slots=True)
class AeadEnvelope:
    """🇺🇸 `{version: 1, nonce, ciphertext}` (base64url), the JSON form that crosses the wire.

    🇧🇷 `{version: 1, nonce, ciphertext}` (base64url), a forma JSON que atravessa a rede.
    """

    nonce: str
    ciphertext: str

    def to_dict(self) -> dict[str, Any]:
        """🇺🇸 The exact JSON shape the vault expects. 🇧🇷 O formato de JSON exato que o cofre espera."""
        return {"version": ENVELOPE_VERSION, "nonce": self.nonce, "ciphertext": self.ciphertext}

    @classmethod
    def from_dict(cls, mapping: Mapping[str, Any]) -> AeadEnvelope:
        """🇺🇸 Reads the three fields; anything else is a `CryptoError`, like a wrong key.

        🇧🇷 Lê os três campos; qualquer outra coisa é `CryptoError`, como uma chave errada.
        """
        nonce, ciphertext = mapping.get("nonce"), mapping.get("ciphertext")
        if mapping.get("version") != ENVELOPE_VERSION or not isinstance(nonce, str) or not isinstance(ciphertext, str):
            raise CryptoError("envelope: expected {version: 1, nonce, ciphertext} · envelope fora do formato")
        return cls(nonce=nonce, ciphertext=ciphertext)

    def decode(self) -> tuple[bytes, bytes]:
        """🇺🇸 Nonce and ciphertext as raw bytes. 🇧🇷 Nonce e ciphertext em bytes crus."""
        try:
            nonce, ciphertext = b64url_decode(self.nonce), b64url_decode(self.ciphertext)
        except ValueError:
            raise CryptoError("envelope: nonce/ciphertext are not base64url · não são base64url") from None
        if len(nonce) != NONCE_BYTES:
            raise CryptoError("envelope: wrong nonce length · nonce de tamanho errado")
        return nonce, ciphertext


def derive(parent: SecretBox, label: str, *fields: str) -> SecretBox:
    """🇺🇸 `BLAKE2b-256(key = parent, canonical("kdf/" + label, fields))`, born in the enclave.

    🇧🇷 `BLAKE2b-256(chave = parent, canonical("kdf/" + rótulo, campos))`, nascida no enclave.
    """
    return _secure.vault_kdf(parent, canonical(f"kdf/{label}", *fields))


def wrap_key(parent: SecretBox, binding: Binding, key: SecretBox) -> AeadEnvelope:
    """🇺🇸 Encrypts a key under its parent; the key never leaves the enclave to be sealed.

    🇧🇷 Cifra uma chave sob a chave-pai; a chave nunca sai do enclave para ser selada.
    """
    nonce = secrets.token_bytes(NONCE_BYTES)
    sealed = _secure.vault_seal_secret(binding.key(parent), nonce, key, binding.ad())
    return AeadEnvelope(nonce=b64url_encode(nonce), ciphertext=b64url_encode(sealed))


def unwrap_key(parent: SecretBox, binding: Binding, envelope: AeadEnvelope) -> SecretBox:
    """🇺🇸 The inverse of `wrap_key`; the key is born inside a locked box.

    🇧🇷 O inverso de `wrap_key`; a chave nasce dentro de uma caixa travada.
    """
    nonce, ciphertext = envelope.decode()
    try:
        return _secure.vault_open_secret(binding.key(parent), nonce, ciphertext, binding.ad())
    except SecureError as exc:
        raise CryptoError(f"{binding.label}: does not open here · não abre aqui") from exc


def _open(parent: SecretBox, binding: Binding, nonce: bytes, ciphertext: bytes) -> bytes:
    """🇺🇸 Opens content; one error for every cause. 🇧🇷 Abre conteúdo; um erro só para toda causa."""
    try:
        return _secure.vault_open(binding.key(parent), nonce, ciphertext, binding.ad(), binding.padding)
    except SecureError as exc:
        raise CryptoError(f"{binding.label}: does not open here · não abre aqui") from exc


def seal_json(parent: SecretBox, binding: Binding, plaintext: bytes) -> AeadEnvelope:
    """🇺🇸 Seals content into the JSON envelope (a summary, a file's name).

    🇧🇷 Sela conteúdo no envelope JSON (um resumo, o nome de um arquivo).
    """
    nonce = secrets.token_bytes(NONCE_BYTES)
    sealed = _secure.vault_seal(binding.key(parent), nonce, plaintext, binding.ad(), binding.padding)
    return AeadEnvelope(nonce=b64url_encode(nonce), ciphertext=b64url_encode(sealed))


def open_json(parent: SecretBox, binding: Binding, envelope: AeadEnvelope) -> bytes:
    """🇺🇸 The inverse of `seal_json`. 🇧🇷 O inverso de `seal_json`."""
    return _open(parent, binding, *envelope.decode())


def seal_body(parent: SecretBox, binding: Binding, plaintext: bytes) -> bytes:
    """🇺🇸 Seals an object body: `0x01 ‖ nonce ‖ ciphertext‖tag`. 🇧🇷 Sela o corpo de um objeto."""
    nonce = secrets.token_bytes(NONCE_BYTES)
    sealed = _secure.vault_seal(binding.key(parent), nonce, plaintext, binding.ad(), binding.padding)
    return bytes([ENVELOPE_VERSION]) + nonce + sealed


def open_body(parent: SecretBox, binding: Binding, sealed: bytes) -> bytes:
    """🇺🇸 The inverse of `seal_body`. 🇧🇷 O inverso de `seal_body`."""
    if len(sealed) < _HEADER_BYTES + TAG_BYTES or sealed[0] != ENVELOPE_VERSION:
        raise CryptoError(f"{binding.label}: not an envelope · não é um envelope")
    return _open(parent, binding, sealed[1:_HEADER_BYTES], sealed[_HEADER_BYTES:])


def sealed_body_size(plaintext_size: int, padding: int) -> int:
    """🇺🇸 The exact size of `seal_body`'s output. The signed PUT locks it, so it is declared before sealing.

    🇧🇷 O tamanho exato do que `seal_body` produz. O PUT assinado o trava, então ele é declarado antes de selar.
    """
    padded = plaintext_size - plaintext_size % padding + padding if padding else plaintext_size
    return _HEADER_BYTES + padded + TAG_BYTES
