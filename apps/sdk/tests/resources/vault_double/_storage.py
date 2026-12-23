"""🇺🇸 The R2 half of the double: presigned URLs, SSE-C validation, and the plain-bytes object store.

`_StorageMixin` only ever sees the same shapes the real R2 gives `VaultTransport` — a `PUT` locked to
the size a URL was signed for, a `GET` gated on the same SSE-C key an object was written with. It has
no idea whether the object behind a URL is a document version, a draft, or a drive node; that mapping
lives in `_documents.py`/`_nodes.py`, which only ever call `self._object_url` to name one.

🇧🇷 A metade R2 do duplo: URLs pré-assinadas, validação de SSE-C, e o armazenamento de objetos em bytes puros.

`_StorageMixin` só vê as mesmas formas que o R2 de verdade entrega ao `VaultTransport` — um `PUT` travado
no tamanho para o qual a URL foi assinada, um `GET` condicionado à mesma chave de SSE-C com que o objeto
foi gravado. Ele não sabe se o objeto atrás de uma URL é uma versão de documento, um rascunho, ou um nó
de drive; esse mapeamento vive em `_documents.py`/`_nodes.py`, que só chamam `self._object_url` para nomear um.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Any

import httpx

_SSE_C_ALGORITHM_HEADER = "x-amz-server-side-encryption-customer-algorithm"
_SSE_C_CLIENT_HEADERS = ["x-amz-server-side-encryption-customer-key", "x-amz-server-side-encryption-customer-key-md5"]

_INVALID_SSE_C = object()


def _sse_c_key_of(request: httpx.Request) -> object:
    """🇺🇸 The request's SSE-C key (`None` without one); `_INVALID_SSE_C` when the trio is incomplete or wrong.

    🇧🇷 A chave de SSE-C da requisição (`None` sem ela); `_INVALID_SSE_C` quando o trio está incompleto ou errado.
    """
    algorithm = request.headers.get("x-amz-server-side-encryption-customer-algorithm")
    key = request.headers.get("x-amz-server-side-encryption-customer-key")
    md5 = request.headers.get("x-amz-server-side-encryption-customer-key-md5")
    if algorithm is None and key is None and md5 is None:
        return None
    if algorithm != "AES256" or key is None or md5 is None:
        return _INVALID_SSE_C
    raw = base64.b64decode(key)
    expected = base64.b64encode(hashlib.md5(raw, usedforsecurity=False).digest()).decode("ascii")
    return key if len(raw) == 32 and md5 == expected else _INVALID_SSE_C


class _StorageMixin:
    """🇺🇸 R2 object storage: presigning, the SSE-C-aware `PUT`/`GET` handler, and key naming.

    🇧🇷 Armazenamento de objetos do R2: pré-assinatura, o handler de `PUT`/`GET` ciente de SSE-C, e nomeação de chave.
    """

    # 🇺🇸 Declared here so mypy would see them if tests were type-checked; the real values live on
    #    `FakeVault.__init__` in `_core.py`, which every mixin shares through `self`.
    # 🇧🇷 Declarados aqui para o mypy os ver se os testes fossem type-checked; os valores reais moram
    #    no `FakeVault.__init__` em `_core.py`, que todo mixin compartilha via `self`.
    _objects: dict[str, bytes]
    _sse_keys: dict[str, str | None]
    _signed_sizes: dict[str, int]
    put_requests: list[httpx.Request]
    get_requests: list[httpx.Request]
    multipart_requests: list[httpx.Request]

    def _object_url(self, key: str) -> str:
        """🇺🇸 A stable, opaque presigned-looking URL for one storage key.

        🇧🇷 Uma URL presigned opaca e estável para uma chave de armazenamento.
        """
        return f"https://storage.diagnosusercontent.com/objects/{key}"

    def _signed_upload(self, url: str, size: int, fixed: dict[str, str] | None = None) -> dict[str, Any]:
        """🇺🇸 `SignedUploadResponse`: the size is locked into the URL; SSE-C names ride alongside.

        🇧🇷 `SignedUploadResponse`: o tamanho fica travado na URL; os nomes de SSE-C vão junto.
        """
        self._signed_sizes[url] = size
        return {
            "url": url,
            "method": "PUT",
            "headers": {"content-length": str(size), _SSE_C_ALGORITHM_HEADER: "AES256", **(fixed or {})},
            "client_headers": list(_SSE_C_CLIENT_HEADERS),
            "expires_at": 9_999_999_999,
        }

    @staticmethod
    def _signed_download(url: str) -> dict[str, Any]:
        """🇺🇸 `SignedDownloadResponse`. 🇧🇷 `SignedDownloadResponse`."""
        return {
            "url": url,
            "method": "GET",
            "headers": {_SSE_C_ALGORITHM_HEADER: "AES256"},
            "client_headers": list(_SSE_C_CLIENT_HEADERS),
            "expires_at": 9_999_999_999,
        }

    def handle_storage(self, request: httpx.Request) -> httpx.Response:
        """🇺🇸 A `PUT`/`GET` against a presigned R2 URL, with R2's rules for size and SSE-C.

        A `PUT` must match the size the URL was signed for and carry an SSE-C
        key that matches its MD5; `If-None-Match: *` never overwrites; a `GET`
        must present the same SSE-C key the object was written with — R2
        answers `400` otherwise. `POST …?uploads` opens a multipart upload.

        🇧🇷 Um `PUT`/`GET` contra uma URL pré-assinada do R2, com as regras do R2 para tamanho e SSE-C.

        Um `PUT` precisa bater com o tamanho assinado e levar uma chave de
        SSE-C que bate com o MD5 dela; `If-None-Match: *` nunca regrava; um
        `GET` precisa apresentar a mesma chave de SSE-C com que o objeto foi
        gravado — o R2 responde `400` do contrário. `POST …?uploads` abre um
        upload multipart.
        """
        url = str(request.url)
        sse_key = _sse_c_key_of(request)
        if sse_key is _INVALID_SSE_C:
            return httpx.Response(400)
        if request.method == "PUT":
            self.put_requests.append(request)
            signed = self._signed_sizes.get(url)
            if signed is not None and signed != len(request.content):
                return httpx.Response(403)
            if sse_key is None:
                return httpx.Response(400)
            if request.headers.get("if-none-match") == "*" and url in self._objects:
                return httpx.Response(412)
            self._objects[url] = request.content
            self._sse_keys[url] = sse_key  # type: ignore[assignment]
            etag = f'"{secrets.token_hex(8)}"'
            return httpx.Response(200, headers={"ETag": etag})
        if request.method == "GET":
            self.get_requests.append(request)
            data = self._objects.get(url)
            if data is None:
                return httpx.Response(404)
            if self._sse_keys.get(url) != sse_key:
                return httpx.Response(400)
            return httpx.Response(200, content=data)
        if request.method == "POST" and request.url.query == b"uploads":
            if sse_key is None or not request.headers.get("authorization", "").startswith("AWS4-HMAC-SHA256 "):
                return httpx.Response(403)
            self.multipart_requests.append(request)
            upload_id = f"mpu_{len(self.multipart_requests)}"
            return httpx.Response(200, text=f"<R><UploadId>{upload_id}</UploadId></R>")
        raise AssertionError(f"FakeVault: unexpected storage method {request.method}")
