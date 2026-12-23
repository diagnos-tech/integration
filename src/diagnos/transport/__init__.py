"""🇺🇸 Everything the rest of the SDK needs to talk to the vault over HTTP.

🇧🇷 Tudo que o resto do SDK precisa para falar com o cofre por HTTP.
"""

from .config import Settings
from .envelope import unwrap_result
from .http import VaultTransport
from .message_signature import new_nonce
from .service_token import DiagnosToken
from .signing import canonical_string, normalize_query, sign_canonical, signature_headers
from .timesync import ClockSync

__all__ = [
    "ClockSync",
    "DiagnosToken",
    "Settings",
    "VaultTransport",
    "canonical_string",
    "new_nonce",
    "normalize_query",
    "sign_canonical",
    "signature_headers",
    "unwrap_result",
]
