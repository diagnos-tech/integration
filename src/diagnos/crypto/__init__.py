"""🇺🇸 Client-side cryptography: everything clinical is encrypted here, before the network; keys stay in the enclave.

🇧🇷 Criptografia do lado do cliente: tudo que é clínico é cifrado aqui, antes da rede; as chaves ficam no enclave.
"""

from __future__ import annotations

from . import labels
from .canonical import (
    associated_data,
    body_digest,
    canonical,
    digest,
)
from .encoding import (
    b64url_decode,
    b64url_encode,
)
from .entropy import (
    EntropyMixer,
)
from .envelope import (
    AeadEnvelope,
    Binding,
    derive,
    open_body,
    open_json,
    seal_body,
    seal_json,
    sealed_body_size,
    unwrap_key,
    wrap_key,
)
from .hkdf import (
    hkdf_sha256,
)
from .hybrid import (
    HybridKeyPair,
    HybridSealed,
    OpenedSession,
    seal_hybrid,
)
from .keys import (
    generate_key,
    sse_c_headers,
)
from .secure import (
    MemoryLockWarning,
    SecretBox,
    SecretLike,
    SecureError,
    as_secret,
    harden_process,
    memory_status,
    warn_if_unlocked,
    zero,
)
from .segments import (
    SEGMENT_BYTES,
    decrypt_object,
    encrypt_segment,
    object_size,
    segment_count,
)

__all__ = [
    "AeadEnvelope",
    "Binding",
    "EntropyMixer",
    "HybridKeyPair",
    "HybridSealed",
    "MemoryLockWarning",
    "OpenedSession",
    "SEGMENT_BYTES",
    "SecretBox",
    "SecretLike",
    "SecureError",
    "as_secret",
    "associated_data",
    "b64url_decode",
    "b64url_encode",
    "body_digest",
    "canonical",
    "decrypt_object",
    "derive",
    "digest",
    "encrypt_segment",
    "generate_key",
    "harden_process",
    "hkdf_sha256",
    "labels",
    "memory_status",
    "object_size",
    "open_body",
    "open_json",
    "seal_body",
    "seal_hybrid",
    "seal_json",
    "sealed_body_size",
    "segment_count",
    "sse_c_headers",
    "unwrap_key",
    "warn_if_unlocked",
    "wrap_key",
    "zero",
]
