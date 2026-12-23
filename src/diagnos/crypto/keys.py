"""🇺🇸 Fresh keys, and the one derived key that goes on the wire: SSE-C (PROTOCOL §10).

Every key this process creates — a patient's, an exam's, a file's — is 32
random bytes born in a locked box. What each one may encrypt is fixed by
`labels.py`, never here.

🇧🇷 Chaves novas, e a única chave derivada que vai pelo fio: a de SSE-C (PROTOCOL §10).

Toda chave que este processo cria — de um paciente, de um exame, de um
arquivo — são 32 bytes aleatórios nascidos numa caixa travada. O que cada uma
pode cifrar quem fixa é o `labels.py`, nunca este módulo.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Final

from .entropy import EntropyMixer
from .secure import SecretBox, zero

KEY_BYTES: Final = 32


def generate_key(entropy: EntropyMixer) -> SecretBox:
    """🇺🇸 32 random bytes — one key per patient, exam or file — born inside a locked box.

    Drawn from the mixer rather than `os.urandom` alone so the vault's
    per-response seed (PROTOCOL §4) reaches every key this process creates,
    the same composed-entropy rule the web app follows.

    🇧🇷 32 bytes aleatórios — uma chave por paciente, exame ou arquivo — nascidos dentro de uma caixa travada.

    Tirados do misturador em vez de só `os.urandom` para a semente por
    resposta do cofre (PROTOCOL §4) alcançar toda chave que este processo cria,
    a mesma regra de entropia composta que o app web segue.
    """
    return entropy.random_secret(KEY_BYTES)


def sse_c_headers(key: SecretBox) -> dict[str, str]:
    """🇺🇸 The three R2/S3 SSE-C headers for `key` (standard base64, with padding), as the web app sends them.

    SSE-C is R2's second layer on top of the end-to-end encrypted body, and
    this key goes on the wire as a header — the one derived key that
    deliberately leaves the enclave. It is a *sister* of the content key (a
    different label), so whoever learns it (R2, anyone who sees the request)
    learns nothing about the key that protects the plaintext. R2 requires the
    key's MD5 as an integrity check on the header itself, not as a security
    property.

    🇧🇷 Os três headers de SSE-C do R2/S3 para `key` (base64 padrão, com padding), como o app web os manda.

    O SSE-C é a segunda camada do R2 sobre o corpo cifrado ponta a ponta, e
    esta chave vai pelo fio como header — a única chave derivada que sai de
    propósito do enclave. Ela é *irmã* da chave de conteúdo (outro rótulo),
    então quem a conhece (o R2, quem vê a requisição) não aprende nada sobre a
    chave que protege o texto claro. O R2 exige o MD5 da chave como checagem
    de integridade do próprio header, não como propriedade de segurança.
    """
    revealed = key.reveal()
    try:
        digest = hashlib.md5(revealed, usedforsecurity=False).digest()
        encoded = base64.b64encode(revealed).decode("ascii")
    finally:
        zero(revealed)
    return {
        "x-amz-server-side-encryption-customer-algorithm": "AES256",
        "x-amz-server-side-encryption-customer-key": encoded,
        "x-amz-server-side-encryption-customer-key-md5": base64.b64encode(digest).decode("ascii"),
    }
