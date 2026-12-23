"""🇺🇸 AWS Signature V4 for the one storage request the SDK signs: byte for byte what the web app's signer makes.

🇧🇷 AWS Signature V4 da única requisição de armazenamento que o SDK assina: byte a byte o que o app web gera.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import httpx
import pytest

from diagnos.transport.sigv4 import signed_headers

from conftest import VECTORS

VECTOR: dict[str, Any] = json.loads((VECTORS / "multipart_open.json").read_text(encoding="utf-8"))


def _signed(url: str = VECTOR["url"], **headers: str) -> dict[str, str]:
    """🇺🇸 The vector's request, with `headers` on top. 🇧🇷 A requisição do vetor, com `headers` por cima."""
    credential = VECTOR["credential"]
    return signed_headers(
        httpx.URL(url),
        {**VECTOR["headers"], **headers},
        region=VECTOR["region"],
        access_key_id=credential["accessKeyId"],
        secret_access_key=credential["secretAccessKey"],
        session_token=credential["sessionToken"],
        now=datetime.fromisoformat(VECTOR["now"]),
    )


def test_opening_a_multipart_upload_signs_like_the_web_app() -> None:
    """🇺🇸 Same instant and credential, same headers and signature. 🇧🇷 Mesmo instante e credencial, mesma assinatura."""
    assert _signed() == VECTOR["signed_headers"]


@pytest.mark.parametrize(
    ("url", "headers"),
    [
        (VECTOR["url"].replace("balde", "outro"), {}),
        (VECTOR["url"].replace("conta", "outra"), {}),
        (VECTOR["url"], {"x-amz-server-side-encryption-customer-key": "b3V0cmE="}),
    ],
    ids=["object", "host", "sse_c_key"],
)
def test_the_signature_covers_object_host_and_storage_key(url: str, headers: dict[str, str]) -> None:
    """🇺🇸 Changing any of them changes the signature. 🇧🇷 Mudar qualquer um muda a assinatura."""
    assert _signed(url, **headers)["authorization"] != VECTOR["signed_headers"]["authorization"]


def test_the_secret_never_travels() -> None:
    """🇺🇸 Only the signature made with it does. 🇧🇷 Só a assinatura feita com ele viaja."""
    assert VECTOR["credential"]["secretAccessKey"] not in json.dumps(_signed())
