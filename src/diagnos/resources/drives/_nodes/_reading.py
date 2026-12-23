"""🇺🇸 `_Reading`: list, fetch, open the sealed name, and stream a file's plaintext back.

🇧🇷 `_Reading`: listar, buscar, abrir o nome selado, e devolver o texto claro de um arquivo em stream.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO

from diagnos.crypto import SecretBox, decrypt_object, labels, open_json
from diagnos.errors import CryptoError, ProtocolError
from diagnos.models import DriveNode, FileMetadata, Page

from ._base import _NodesBase
from ._support import DEFAULT_PAGE_SIZE


class _Reading(_NodesBase):
    """🇺🇸 The read routes of `_Nodes`: list, get, name, download.

    🇧🇷 As rotas de leitura de `_Nodes`: listar, buscar, nomear, baixar.
    """

    def list(
        self,
        *,
        security_group: str | None = None,
        exam_id: str | None = None,
        parent_id: str | None = None,
        include_pending: bool = False,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
    ) -> Page[DriveNode]:
        """🇺🇸 One page of nodes (`GET /nodes`), filtered by group, exam and/or folder.

        🇧🇷 Uma página de nós (`GET /nodes`), filtrada por grupo, exame e/ou pasta.
        """
        # 🇺🇸 Asking for the keyring unlocks lazily; a signed request cannot go out before there is a session.
        # 🇧🇷 Pedir o keyring desbloqueia de forma preguiçosa; uma requisição assinada não sai antes de existir sessão.
        self._keys.keyring()
        query: dict[str, str | int | bool] = {"limit": limit}
        for name, value in (("security_group_id", security_group), ("exam_id", exam_id), ("parent_id", parent_id)):
            if value is not None:
                query[name] = value
        if include_pending:
            query["include_pending"] = "true"
        if cursor is not None:
            query["cursor"] = cursor
        result = self._transport.get(self._base, query=query)
        return Page(
            items=[DriveNode.model_validate(node) for node in result["items"]], next_cursor=result["next_cursor"]
        )

    def iter_all(self, **filters: Any) -> Iterator[DriveNode]:
        """🇺🇸 Walks every page of `list(**filters)`. 🇧🇷 Percorre toda página de `list(**filters)`."""
        cursor: str | None = None
        while True:
            page = self.list(**filters, cursor=cursor)
            yield from page.items
            if page.next_cursor is None:
                return
            cursor = page.next_cursor

    def _record_context(self, node: DriveNode) -> str:
        """🇺🇸 The context the node's key and metadata were sealed for, asked of the vault: listings leave it out.

        🇧🇷 O contexto para o qual a chave e o metadado do nó foram selados, pedido ao cofre: a lista não o traz.
        """
        if node.kind == "folder" or node.status != "ready":
            return self._reserve(node.security_group_id, [node.node_id])[node.node_id].value
        return str(self._fetch(node.node_id)["security_context"]["value"])

    def metadata_of(self, node: DriveNode) -> FileMetadata:
        """🇺🇸 Opens the node's sealed name and MIME type.

        A file's own object carries the same context as its record until the
        patient moves to another group, so that one is tried first and the
        vault is only asked when it does not open.

        🇧🇷 Abre o nome e o tipo MIME selados do nó.

        O objeto de um arquivo leva o mesmo contexto do registro até o paciente
        mudar de grupo, então ele é tentado antes e o cofre só é consultado
        quando não abre.
        """
        owner = self._owner_of(node)
        likely = node.storage.security_context if node.storage is not None else None
        if likely is not None:
            try:
                return self._open_metadata(
                    node, owner.unwrap(node.node_id, likely.value, node.wrapped_file_key), likely.value
                )
            except CryptoError:
                pass
        context = self._record_context(node)
        return self._open_metadata(node, owner.unwrap(node.node_id, context, node.wrapped_file_key), context)

    def _open_metadata(self, node: DriveNode, file_key: SecretBox, context: str) -> FileMetadata:
        """🇺🇸 `encrypted_metadata` under the file's key. 🇧🇷 `encrypted_metadata` sob a chave do arquivo."""
        place = labels.file_metadata(self._workspace_id, node.node_id, context)
        return FileMetadata.model_validate_json(open_json(file_key, place, node.encrypted_metadata))

    def name_of(self, node: DriveNode) -> str:
        """🇺🇸 Opens the node's sealed name. 🇧🇷 Abre o nome selado do nó."""
        return self.metadata_of(node).name

    def iter_download(self, node_id: str) -> Iterator[bytes]:
        """🇺🇸 Downloads and decrypts one file lazily, a plaintext frame at a time.

        Nothing larger than one frame is held in memory, and the first bytes
        reach the caller before the last ones leave storage. Every frame is
        authenticated before any of it is returned; an object cut short,
        reordered or belonging to another file raises `CryptoError`.

        🇧🇷 Baixa e decifra um arquivo preguiçosamente, um frame de texto claro por vez.

        Nada maior que um frame fica em memória, e os primeiros bytes chegam
        a quem chama antes de os últimos saírem do armazenamento. Todo frame é
        autenticado antes de qualquer parte dele ser devolvida; um objeto
        cortado, fora de ordem ou de outro arquivo lança `CryptoError`.
        """
        result = self._fetch(node_id)
        node = DriveNode.model_validate(result["node"])
        storage = node.storage
        if storage is None or storage.size_bytes is None or storage.security_context is None:
            raise ProtocolError(
                f"🇺🇸 the vault described no content for file {node_id!r}. "
                f"🇧🇷 o cofre não descreveu o conteúdo do arquivo {node_id!r}."
            )
        record_context = str(result["security_context"]["value"])
        file_key = self._owner_of(node).unwrap(node.node_id, record_context, node.wrapped_file_key)
        version = storage.replacement_id or node.node_id
        stream_key, ad, sse = self._object_keys(file_key, node.node_id, version, storage.security_context.value)
        download = result["download"]
        headers = {str(k): str(v) for k, v in (download.get("headers") or {}).items()}
        cipher_stream = self._transport.download_stream(download["url"], headers={**headers, **sse})
        yield from decrypt_object(stream_key, ad, cipher_stream, storage.size_bytes)

    def download(self, node_id: str, destination: str | os.PathLike[str] | BinaryIO | None = None) -> bytes | None:
        """🇺🇸 The whole plaintext when `destination` is `None`; else written to it chunk by chunk.

        🇧🇷 O texto claro inteiro quando `destination` é `None`; senão escrito nele pedaço a pedaço.
        """
        chunks = self.iter_download(node_id)
        if destination is None:
            return b"".join(chunks)
        if isinstance(destination, (str, os.PathLike)):
            with Path(destination).open("wb") as handle:
                for chunk in chunks:
                    handle.write(chunk)
            return None
        for chunk in chunks:
            destination.write(chunk)
        return None
