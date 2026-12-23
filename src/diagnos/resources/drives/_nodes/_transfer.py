"""🇺🇸 `_Transfer`: the byte-moving primitives — single `PUT`, multipart parts, abort, and batch completion.

Split out of `_writing.py` so that module stays about *what* gets uploaded
(batching, staging, folders) while this one is purely about *how* the sealed
bytes of one already-staged node reach storage.

🇧🇷 `_Transfer`: as primitivas de mover bytes — `PUT` único, partes de multipart, abort e conclusão em lote.

Separado de `_writing.py` para aquele módulo ficar sobre *o que* é
enviado (lote, reserva, pastas) enquanto este é puramente sobre *como* os
bytes selados de um nó já reservado chegam ao armazenamento.
"""

from __future__ import annotations

import builtins
from collections.abc import Iterator
from typing import Any

from diagnos.crypto import SecretBox, encrypt_segment, segment_count
from diagnos.crypto.segments import SEGMENT_CIPHER_BYTES
from diagnos.errors import ConflictError, ProtocolError
from diagnos.models import DriveNode, MultipartCreate, StagedNode
from diagnos.resources._key_chain import segment

from ._base import _NodesBase
from ._support import MAX_IDS_PER_COMPLETE_CALL, MAX_PARTS_PER_SIGN_REQUEST, _PreparedUpload, _segments


class _Transfer(_NodesBase):
    """🇺🇸 Sends one staged node's sealed body to storage, single or multipart.

    🇧🇷 Manda o corpo selado de um nó reservado ao armazenamento, único ou multipart.
    """

    def _sealed_segments(
        self, node: StagedNode, upload: _PreparedUpload, file_key: SecretBox
    ) -> tuple[Iterator[bytes], dict[str, str]]:
        """🇺🇸 The file's sealed segments, one at a time, and the SSE-C headers of its object.

        🇧🇷 Os segmentos selados do arquivo, um por vez, e os headers de SSE-C do objeto dele.
        """
        context = node.security_context.value
        stream_key, ad, sse = self._object_keys(file_key, node.node_id, node.version_id, context)
        count = segment_count(upload.plaintext.size)

        def sealed() -> Iterator[bytes]:
            """🇺🇸 Reads and seals on demand. 🇧🇷 Lê e sela sob demanda."""
            with upload.plaintext.open() as handle:
                for index, plaintext in enumerate(_segments(handle, count)):
                    yield encrypt_segment(stream_key, ad, plaintext, index, count)

        return sealed(), sse

    def _put_single(self, node: StagedNode, upload: _PreparedUpload, file_key: SecretBox) -> None:
        """🇺🇸 Seals the whole file and sends it in one signed `PUT`, with the SSE-C headers.

        🇧🇷 Sela o arquivo inteiro e o manda num `PUT` assinado, com os headers de SSE-C.
        """
        if node.upload is None:
            raise ProtocolError(
                f"🇺🇸 single-mode node {node.node_id!r} came without an upload URL. "
                f"🇧🇷 o nó single {node.node_id!r} veio sem URL de upload."
            )
        segments, sse = self._sealed_segments(node, upload, file_key)
        body = b"".join(segments)
        headers = {str(k).lower(): str(v) for k, v in (node.upload.get("headers") or {}).items()}
        declared = headers.get("content-length")
        if len(body) != upload.encrypted_bytes or (declared is not None and int(declared) != len(body)):
            raise ProtocolError(
                f"🇺🇸 sealed {len(body)} bytes for node {node.node_id!r}, signed for {declared}. "
                f"🇧🇷 selados {len(body)} bytes para o nó {node.node_id!r}, assinado para {declared}."
            )
        self._transport.upload_bytes(node.upload["url"], body, {**headers, **sse})

    def _sign_parts(self, node_id: str, part_numbers: builtins.list[int]) -> dict[int, str]:
        """🇺🇸 `POST /nodes/{id}/multipart/parts` for up to 200 part numbers. 🇧🇷 Assina até 200 partes."""
        path = f"{self._base}/{segment(node_id)}/multipart/parts"
        result = self._transport.post(path, json={"part_numbers": part_numbers})
        return {int(part["part_number"]): str(part["url"]) for part in result["parts"]}

    def _open_multipart(self, node: StagedNode, sse: dict[str, str]) -> None:
        """🇺🇸 Opens the upload at storage with the vault's one-off permission, then registers its id.

        🇧🇷 Abre o upload no armazenamento com a permissão avulsa do cofre, depois registra o id dele.
        """
        path = f"{self._base}/{segment(node.node_id)}/multipart"
        permission = node.create
        if permission is None:
            permission = MultipartCreate.model_validate(self._transport.post(f"{path}/credential")["create"])
        upload_id = self._transport.open_multipart(permission, sse)
        self._transport.post(path, json={"upload_id": upload_id})

    def _put_multipart(self, node: StagedNode, upload: _PreparedUpload, file_key: SecretBox) -> DriveNode:
        """🇺🇸 Sends one sealed segment per part, signing URLs in waves, then completes; aborts on failure.

        Parts are signed in waves as the upload advances, so a long upload
        never uses a URL signed long before. On any failure the upload is
        aborted, so the vault releases the reserved bytes at once.

        🇧🇷 Manda um segmento selado por parte, assinando URLs em ondas, depois conclui; aborta em caso de falha.

        As partes são assinadas em ondas conforme o upload avança, então um
        upload longo nunca usa uma URL assinada muito antes. Em qualquer falha
        o upload é abortado, para o cofre liberar os bytes reservados na hora.
        """
        part_count = segment_count(upload.plaintext.size)
        if node.part_size != SEGMENT_CIPHER_BYTES or node.part_count != part_count:
            raise ProtocolError(
                f"🇺🇸 the vault planned {node.part_count} parts of {node.part_size} bytes; the file has {part_count} of "
                f"{SEGMENT_CIPHER_BYTES}. 🇧🇷 o cofre planejou {node.part_count} partes de {node.part_size} bytes; o "
                f"arquivo tem {part_count} de {SEGMENT_CIPHER_BYTES}."
            )
        segments, sse = self._sealed_segments(node, upload, file_key)
        try:
            if node.upload_id is None:
                self._open_multipart(node, sse)
            urls: dict[int, str] = {}
            parts: builtins.list[dict[str, Any]] = []
            for part_number, sealed in enumerate(segments, start=1):
                if part_number not in urls:
                    last = min(part_number + MAX_PARTS_PER_SIGN_REQUEST - 1, part_count)
                    urls = self._sign_parts(node.node_id, list(range(part_number, last + 1)))
                etag = self._transport.upload_bytes(urls[part_number], sealed, sse)
                if not etag:
                    raise ProtocolError(
                        f"🇺🇸 storage returned no ETag for part {part_number}. "
                        f"🇧🇷 o armazenamento não devolveu ETag para a parte {part_number}."
                    )
                parts.append({"part_number": part_number, "etag": etag})
            path = f"{self._base}/{segment(node.node_id)}/multipart/complete"
            return DriveNode.model_validate(self._transport.post(path, json={"parts": parts})["node"])
        except Exception:
            self._abort(node.node_id)
            raise

    def _abort(self, node_id: str) -> None:
        """🇺🇸 Best-effort `POST /nodes/{id}/multipart/abort`; the vault's sweep covers a lost abort.

        🇧🇷 `POST /nodes/{id}/multipart/abort` best-effort; a varredura do cofre cobre um abort perdido.
        """
        try:
            self._transport.post(f"{self._base}/{segment(node_id)}/multipart/abort")
        except Exception:  # noqa: BLE001, S110 — the original failure is the one worth raising
            pass

    def _complete_singles(self, node_ids: builtins.list[str]) -> dict[str, DriveNode]:
        """🇺🇸 `POST /nodes/uploads/complete` in calls of up to 200; anything not confirmed is an error.

        `missing` means the `PUT` never landed; `rejected`, that the object
        had another size and was thrown away.

        🇧🇷 `POST /nodes/uploads/complete` em chamadas de até 200; o que não foi confirmado é erro.

        `missing` significa que o `PUT` não chegou; `rejected`, que o objeto
        tinha outro tamanho e foi descartado.
        """
        ready: dict[str, DriveNode] = {}
        for start in range(0, len(node_ids), MAX_IDS_PER_COMPLETE_CALL):
            chunk = node_ids[start : start + MAX_IDS_PER_COMPLETE_CALL]
            result = self._transport.post(f"{self._base}/uploads/complete", json={"node_ids": chunk})
            lost = [*(result.get("missing") or []), *(result.get("rejected") or [])]
            if lost:
                raise ConflictError(
                    code="UploadIncomplete",
                    message=(
                        f"🇺🇸 storage did not keep the object of node(s) {lost!r} — upload them again. "
                        f"🇧🇷 o armazenamento não ficou com o objeto do(s) nó(s) {lost!r} — suba de novo."
                    ),
                    status=409,
                )
            for raw in result["ready"]:
                node = DriveNode.model_validate(raw)
                ready[node.node_id] = node
        return ready
