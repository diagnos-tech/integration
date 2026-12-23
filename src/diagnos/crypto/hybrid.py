"""🇺🇸 HybridSeal — X25519 + ML-KEM-768 → HKDF-SHA256 → AES-256-GCM (PROTOCOL §6), private halves in the enclave.

The same construction seals the session (vault → SDK) and the security-group
keys (web app → SDK), each under its own `info`. Two KEMs, not one: an adversary
recording today's traffic and breaking X25519 tomorrow with a quantum
computer still has to break ML-KEM-768 too, and a flaw in ML-KEM's young
implementation still leaves X25519 standing. The shared secret only falls if
*both* primitives do. Reference: the vault's `hybridSeal`, pinned by `tests/vectors/hybrid_seal.json`.

The private halves never exist as Python objects: they are generated, stored
and used inside `diagnos._secure`, and what this module holds is a handle.

🇧🇷 HybridSeal — X25519 + ML-KEM-768 → HKDF-SHA256 → AES-256-GCM (PROTOCOL §6), metades privadas no enclave.

A mesma construção sela a sessão (cofre → SDK) e as chaves de security group
(app web → SDK), cada uma sob o próprio `info`. Dois KEMs, não um: um adversário
que grave o tráfego de hoje e quebre X25519 amanhã com computador quântico
ainda precisa quebrar ML-KEM-768; e um defeito na implementação jovem do
ML-KEM ainda deixa X25519 de pé. O segredo compartilhado só cai se *as duas*
primitivas caírem.

As metades privadas nunca existem como objetos Python: são geradas, guardadas
e usadas dentro de `diagnos._secure`, e o que este módulo segura é um handle.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from diagnos import _secure
from diagnos.errors import CryptoError

from .encoding import b64url_decode, b64url_encode
from .secure import SecretBox, SecretLike, as_secret

# 🇺🇸 Frozen wire constant: the session seal's label. The `imgexam-` prefix is historical (`docs/PROTOCOL.md`).
# 🇧🇷 Constante de fio congelada: o rótulo do selo da sessão. O prefixo `imgexam-` é histórico (`docs/PROTOCOL.md`).
HYBRID_SEAL_INFO = "imgexam-sdk-hybrid-seal-v1"
X25519_SECRET_BYTES = _secure.X25519_SECRET_BYTES
X25519_PUBLIC_BYTES = _secure.X25519_PUBLIC_BYTES
MLKEM768_PUBLIC_BYTES = _secure.MLKEM768_PUBLIC_BYTES
MLKEM768_SECRET_BYTES = _secure.MLKEM768_SECRET_BYTES
MLKEM768_CIPHERTEXT_BYTES = _secure.MLKEM768_CIPHERTEXT_BYTES


@dataclass(frozen=True, slots=True)
class HybridSealed:
    """🇺🇸 The `{salt, nonce, ciphertext}` shape (all b64url) of a hybrid seal; `salt` carries the KEM encapsulation.

    🇧🇷 O formato `{salt, nonce, ciphertext}` (tudo b64url) de um selo híbrido; `salt` leva o encapsulamento KEM.
    """

    salt: str
    nonce: str
    ciphertext: str

    def to_dict(self) -> dict[str, str]:
        """🇺🇸 The exact JSON shape the vault uses. 🇧🇷 O formato de JSON exato que o cofre usa."""
        return {"salt": self.salt, "nonce": self.nonce, "ciphertext": self.ciphertext}

    @classmethod
    def from_dict(cls, mapping: Mapping[str, Any]) -> HybridSealed:
        """🇺🇸 Validates the three required fields before trusting the seal; `CryptoError`, like a wrong key.

        🇧🇷 Valida os três campos obrigatórios antes de confiar no selo; `CryptoError`, como uma chave errada.
        """
        fields = [mapping.get(name) for name in ("salt", "nonce", "ciphertext")]
        if not all(isinstance(value, str) for value in fields):
            raise CryptoError("seal: expected {salt, nonce, ciphertext} in base64url · selo fora do formato")
        salt, nonce, ciphertext = (str(value) for value in fields)
        return cls(salt=salt, nonce=nonce, ciphertext=ciphertext)

    def decode(self) -> tuple[bytes, bytes, bytes]:
        """🇺🇸 The three fields as raw bytes; bad base64url is a `CryptoError` like any other failure to open.

        🇧🇷 Os três campos em bytes crus; base64url inválido é `CryptoError` como qualquer outra falha ao abrir.
        """
        try:
            return b64url_decode(self.salt), b64url_decode(self.nonce), b64url_decode(self.ciphertext)
        except ValueError:
            raise CryptoError("seal: salt/nonce/ciphertext are not base64url · não são base64url") from None


@dataclass(frozen=True, slots=True)
class OpenedSession:
    """🇺🇸 What `sealed_session` opens to (PROTOCOL §5), with both keys already locked.

    🇧🇷 Para o que `sealed_session` abre (PROTOCOL §5), com as duas chaves já travadas.
    """

    session_id: str
    expires_at: int
    sign_key: SecretBox
    enc_key: SecretBox


class HybridKeyPair:
    """🇺🇸 An SDK identity: one X25519 keypair plus one ML-KEM-768 keypair.

    Secrets live in the enclave for the whole life of the session manager —
    this pair is the thing that opens every session and group key the SDK
    ever receives — and are wiped by `zeroize()` when it closes.

    🇧🇷 Uma identidade de SDK: um par X25519 mais um par ML-KEM-768.

    Secretas vivem no enclave pela vida inteira do gerente de sessão — este
    par é o que abre toda sessão e chave de grupo que o SDK recebe — e são
    apagadas por `zeroize()` quando ele fecha.
    """

    __slots__ = ("_native",)

    def __init__(self, native: _secure.HybridKeyPair) -> None:
        """🇺🇸 Wraps an enclave keypair; use `generate()`/`from_secrets()`.

        🇧🇷 Embrulha um par do enclave; use `generate()`/`from_secrets()`.
        """
        self._native = native

    @classmethod
    def generate(cls) -> HybridKeyPair:
        """🇺🇸 A fresh identity, for tests; the real one comes from the token. 🇧🇷 Uma identidade nova, para testes."""
        return cls(_secure.HybridKeyPair.generate())

    @classmethod
    def from_secrets(cls, x25519_secret: SecretLike, mlkem768_secret: SecretLike) -> HybridKeyPair:
        """🇺🇸 Rebuilds a pair from its secrets (the vectors); the public keys are recomputed in the enclave.

        The ML-KEM-768 secret is the FIPS 203 expanded form (2400 bytes,
        `dk_pke ‖ ek ‖ H(ek) ‖ z`), the encoding every other implementation
        of the protocol produces.

        🇧🇷 Reconstrói um par a partir das secretas (os vetores); as públicas são recalculadas no enclave.

        A secreta ML-KEM-768 é a forma expandida da FIPS 203 (2400 bytes,
        `dk_pke ‖ ek ‖ H(ek) ‖ z`), a codificação que toda outra
        implementação do protocolo produz.
        """
        return cls(_secure.HybridKeyPair.from_secrets(as_secret(x25519_secret), as_secret(mlkem768_secret)))

    @property
    def x25519_public(self) -> bytes:
        """🇺🇸 32-byte X25519 public key. 🇧🇷 Chave pública X25519 de 32 bytes."""
        return self._native.x25519_public

    @property
    def mlkem768_public(self) -> bytes:
        """🇺🇸 1184-byte ML-KEM-768 encapsulation key. 🇧🇷 Chave de encapsulamento ML-KEM-768 de 1184 bytes."""
        return self._native.mlkem768_public

    @property
    def is_wiped(self) -> bool:
        """🇺🇸 Whether `zeroize()` already ran. 🇧🇷 Se `zeroize()` já rodou."""
        return self._native.is_wiped

    def x25519_secret(self) -> SecretBox:
        """🇺🇸 A locked copy of the X25519 secret.

        🇧🇷 Uma cópia travada da secreta X25519.
        """
        return self._native.x25519_secret()

    def mlkem768_secret(self) -> SecretBox:
        """🇺🇸 A locked copy of the expanded ML-KEM-768 secret.

        🇧🇷 Uma cópia travada da secreta ML-KEM-768 expandida.
        """
        return self._native.mlkem768_secret()

    def open(self, payload: HybridSealed, aad: str) -> bytes:
        """🇺🇸 Opens a seal to plain `bytes` — for content, never for keys (use `open_secret`).

        🇧🇷 Abre um selo para `bytes` — para conteúdo, nunca para chaves (use `open_secret`).
        """
        encapsulation, nonce, ciphertext = payload.decode()
        return self._native.open(encapsulation, nonce, ciphertext, aad.encode("utf-8"))

    def open_secret(self, payload: HybridSealed, aad: bytes, *, info: str) -> SecretBox:
        """🇺🇸 Opens a seal straight into a locked box (a group key); `info` is the seal's own domain.

        🇧🇷 Abre um selo direto numa caixa travada (uma chave de grupo); `info` é o domínio próprio do selo.
        """
        encapsulation, nonce, ciphertext = payload.decode()
        return self._native.open_secret(encapsulation, nonce, ciphertext, aad, info=info.encode("utf-8"))

    def open_session(self, payload: HybridSealed, aad: str) -> OpenedSession:
        """🇺🇸 Opens `sealed_session` (PROTOCOL §5); the JSON and both keys are parsed inside the enclave.

        🇧🇷 Abre `sealed_session` (PROTOCOL §5); o JSON e as duas chaves são lidos dentro do enclave.
        """
        encapsulation, nonce, ciphertext = payload.decode()
        session_id, expires_at, sign_key, enc_key = self._native.open_session(
            encapsulation, nonce, ciphertext, aad.encode("utf-8")
        )
        return OpenedSession(session_id=session_id, expires_at=expires_at, sign_key=sign_key, enc_key=enc_key)

    def zeroize(self) -> None:
        """🇺🇸 Wipes both secrets now; every later `open` fails.

        🇧🇷 Apaga as duas secretas agora; todo `open` depois falha.
        """
        self._native.wipe()

    def __repr__(self) -> str:
        """🇺🇸 Never the secrets. 🇧🇷 Nunca as secretas."""
        return f"HybridKeyPair(x25519={b64url_encode(self.x25519_public)[:8]}…, mlkem768=<1184 B>, secrets=<enclave>)"


def seal_hybrid(
    x25519_public: bytes, mlkem768_public: bytes, plaintext: bytes, aad: str | bytes, *, info: str = HYBRID_SEAL_INFO
) -> HybridSealed:
    """🇺🇸 Seals `plaintext` to a recipient's public keys; `aad` binds the seal to its place, `info` to its purpose.

    The SDK itself only *opens* seals; this exists for tests and for tooling
    that plays the vault's or the web app's role.

    🇧🇷 Sela `plaintext` para as públicas de um destinatário; `aad` amarra o selo ao lugar, `info` ao propósito.

    O SDK em si só *abre* selos; isto existe para testes e para ferramentas
    que fazem o papel do cofre ou do app web.
    """
    aad_bytes = aad.encode("utf-8") if isinstance(aad, str) else aad
    encapsulation, nonce, ciphertext = _secure.seal_hybrid(
        x25519_public, mlkem768_public, plaintext, aad_bytes, info=info.encode("utf-8")
    )
    return HybridSealed(
        salt=b64url_encode(encapsulation), nonce=b64url_encode(nonce), ciphertext=b64url_encode(ciphertext)
    )
