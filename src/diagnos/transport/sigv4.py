"""🇺🇸 AWS Signature Version 4, for the one storage request the SDK signs itself: opening a multipart upload.

The vault hands out a temporary credential locked to that action and object.
Signing here, not there, is what lets the SSE-C key (which only this side
knows) be part of the signature without the vault ever seeing it.

🇧🇷 AWS Signature Version 4, para a única requisição de armazenamento que o SDK assina: abrir um upload multipart.

O cofre entrega uma credencial temporária presa a essa ação e a esse objeto.
Assinar aqui, e não lá, é o que deixa a chave de SSE-C (que só este lado
conhece) fazer parte da assinatura sem o cofre nunca vê-la.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final
from urllib.parse import parse_qsl, quote

import httpx

EMPTY_PAYLOAD_SHA256: Final = hashlib.sha256(b"").hexdigest()
_SERVICE: Final = "s3"


def _canonical_query(raw_query: str) -> str:
    """🇺🇸 RFC 3986-encoded pairs in order; `uploads` without a value becomes `uploads=`. 🇧🇷 Pares em ordem."""
    pairs = parse_qsl(raw_query, keep_blank_values=True)
    return "&".join(
        f"{name}={value}" for name, value in sorted((quote(n, safe="~"), quote(v, safe="~")) for n, v in pairs)
    )


def signed_headers(
    url: httpx.URL,
    headers: Mapping[str, str],
    *,
    region: str,
    access_key_id: str,
    secret_access_key: str,
    session_token: str,
    now: datetime | None = None,
) -> dict[str, str]:
    """🇺🇸 The headers of a body-less `POST` to `url`: `headers`, plus the ones SigV4 adds, all of them signed.

    🇧🇷 Os headers de um `POST` sem corpo para `url`: `headers`, mais os que o SigV4 soma, todos assinados.
    """
    instant = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    wire = {
        **{name.lower(): value.strip() for name, value in headers.items()},
        "x-amz-date": instant,
        "x-amz-content-sha256": EMPTY_PAYLOAD_SHA256,
        "x-amz-security-token": session_token,
    }
    signed = dict(sorted({**wire, "host": url.netloc.decode("ascii")}.items()))
    names = ";".join(signed)
    path, _, raw_query = url.raw_path.decode("ascii").partition("?")
    canonical_headers = "".join(f"{name}:{value}\n" for name, value in signed.items())
    request = "\n".join(
        ["POST", path or "/", _canonical_query(raw_query), canonical_headers, names, EMPTY_PAYLOAD_SHA256]
    )
    scope = f"{instant[:8]}/{region}/{_SERVICE}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", instant, scope, hashlib.sha256(request.encode()).hexdigest()])
    key = f"AWS4{secret_access_key}".encode()
    for part in (instant[:8], region, _SERVICE, "aws4_request"):
        key = hmac.digest(key, part.encode(), "sha256")
    signature = hmac.digest(key, to_sign.encode(), "sha256").hex()
    credential = f"Credential={access_key_id}/{scope}"
    return {**wire, "authorization": f"AWS4-HMAC-SHA256 {credential}, SignedHeaders={names}, Signature={signature}"}
