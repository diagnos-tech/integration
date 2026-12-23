"""🇺🇸 `_Writing`: seals and stages nodes, then drives the single-`PUT`/multipart body up (`docs/PROTOCOL.md §9`).

🇧🇷 `_Writing`: sela e reserva nós, depois conduz o corpo até o armazenamento por `PUT` único/multipart.
"""

from __future__ import annotations

import builtins
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from diagnos.crypto import SecretBox, generate_key, labels, object_size, seal_json
from diagnos.errors import InputError, ProtocolError
from diagnos.models import DriveNode, FileMetadata, StagedNode
from diagnos.resources._key_chain import new_id

from .._source import UploadSource, _PlaintextSource
from .._source import _plaintext_source as _plaintext_source
from ._owner import Owner
from ._support import MAX_FILES_PER_BATCH, UploadInput, _PreparedUpload, exam_file_kind
from ._transfer import _Transfer


@dataclass(frozen=True, slots=True)
class Destination:
    """🇺🇸 Where a batch goes: a group, optionally one of its patients, an exam of that patient, a folder.

    🇧🇷 Para onde vai um lote: um grupo, opcionalmente um paciente dele, um exame desse paciente, uma pasta.
    """

    security_group_id: str
    patient_id: str | None = None
    exam_id: str | None = None
    parent_id: str | None = None

    def body(self) -> dict[str, str]:
        """🇺🇸 The reservation's clear fields, absent ones left out. 🇧🇷 Os campos em claro da reserva."""
        fields = {
            "security_group_id": self.security_group_id,
            "patient_id": self.patient_id,
            "exam_id": self.exam_id,
            "parent_id": self.parent_id,
        }
        return {name: value for name, value in fields.items() if value is not None}


class _Writing(_Transfer):
    """🇺🇸 The write routes of `_Nodes`: folders and batched uploads. 🇧🇷 As rotas de escrita: pastas e lotes."""

    def _destination(
        self, security_group: str, patient_id: str | None, exam_id: str | None, parent_id: str | None
    ) -> Destination:
        """🇺🇸 Checks the batch against the exam or patient it names: both live in one group, and an exam in one patient.

        🇧🇷 Confere o lote com o exame ou paciente que ele nomeia: os dois são de um grupo, e um exame é de um paciente.
        """
        named = (exam_id and self._keys.index("exams", exam_id)) or (
            patient_id and self._keys.index("patients", patient_id)
        )
        if not named:
            return Destination(security_group, parent_id=parent_id)
        if named.security_group_id != security_group:
            raise InputError(
                f"{named.document_id!r} belongs to security group {named.security_group_id!r}, not "
                f"{security_group!r} · {named.document_id!r} é do security group {named.security_group_id!r}, não de "
                f"{security_group!r}"
            )
        if patient_id is not None and patient_id != named.patient_id:
            raise InputError(
                f"exam {exam_id!r} belongs to patient {named.patient_id!r}, not {patient_id!r} · o exame {exam_id!r} "
                f"é do paciente {named.patient_id!r}, não de {patient_id!r}"
            )
        return Destination(security_group, named.patient_id, exam_id, parent_id)

    def _owner(self, destination: Destination) -> Owner:
        """🇺🇸 The key new nodes are born under. 🇧🇷 A chave sob a qual nós novos nascem."""
        group = destination.security_group_id
        if destination.patient_id is not None:
            key = self._keys.patient_key_of(destination.patient_id)
            return Owner(self._workspace_id, group, key, patient_id=destination.patient_id)
        current = self._keys.keyring().group_key(group)
        return Owner(self._workspace_id, group, current.key, generation=current.generation)

    def _seal_node(
        self, owner: Owner, node_id: str, context: str, metadata: FileMetadata
    ) -> tuple[SecretBox, dict[str, Any]]:
        """🇺🇸 A fresh file key plus the wrapped key and sealed metadata every stage entry carries.

        🇧🇷 Uma chave de arquivo nova mais a chave embrulhada e o metadado selado que toda entrada de reserva leva.
        """
        file_key = generate_key(self._entropy)
        place = labels.file_metadata(self._workspace_id, node_id, context)
        plaintext = metadata.model_dump_json(exclude_none=True).encode("utf-8")
        entry: dict[str, Any] = {
            "node_id": node_id,
            "wrapped_file_key": owner.wrap(node_id, context, file_key).to_dict(),
            "encrypted_metadata": seal_json(file_key, place, plaintext).to_dict(),
        }
        if owner.generation is not None:
            entry["key_generation"] = owner.generation
        return file_key, entry

    def _stage(self, destination: Destination, files: builtins.list[dict[str, Any]]) -> dict[str, StagedNode]:
        """🇺🇸 `POST /nodes/uploads` — one reservation for the whole batch (idempotent per `node_id`).

        🇧🇷 `POST /nodes/uploads` — uma reserva para o lote inteiro (idempotente por `node_id`).
        """
        result = self._transport.post(f"{self._base}/uploads", json={**destination.body(), "files": files})
        staged = [StagedNode.model_validate(item) for item in result["items"]]
        return {node.node_id: node for node in staged}

    def create_folder(
        self, name: str, *, security_group: str, patient_id: str | None = None, parent_id: str | None = None
    ) -> str:
        """🇺🇸 Creates a folder (ready at once — it has no content) and returns its node id.

        🇧🇷 Cria uma pasta (pronta na hora — ela não tem conteúdo) e devolve o id do nó.
        """
        destination = self._destination(security_group, patient_id, None, parent_id)

        def stage() -> str:
            """🇺🇸 One attempt at the reservation. 🇧🇷 Uma tentativa de reserva."""
            owner, node_id = self._owner(destination), new_id(self._entropy)
            context = self._reserve(security_group, [node_id])[node_id].value
            _key, entry = self._seal_node(owner, node_id, context, FileMetadata(name=name))
            return self._stage(destination, [{"kind": "folder", **entry}])[node_id].node_id

        return self._keys.with_fresh_generation(stage)

    def upload_many(
        self,
        sources: Iterable[UploadInput],
        *,
        security_group: str,
        patient_id: str | None = None,
        exam_id: str | None = None,
        parent_id: str | None = None,
    ) -> builtins.list[DriveNode]:
        """🇺🇸 Uploads every source, in reservations of up to 100, and returns the ready nodes in input order.

        🇧🇷 Sobe toda fonte, em reservas de até 100, e devolve os nós prontos na ordem de entrada.
        """
        items = [item if isinstance(item, UploadSource) else UploadSource(item) for item in sources]
        if not items:
            return []
        destination = self._destination(security_group, patient_id, exam_id, parent_id)
        nodes: builtins.list[DriveNode] = []
        for start in range(0, len(items), MAX_FILES_PER_BATCH):
            nodes.extend(self._upload_batch(items[start : start + MAX_FILES_PER_BATCH], destination))
        return nodes

    def _prepare(
        self,
        owner: Owner,
        node_id: str,
        context: str,
        item: UploadSource,
        plaintext: _PlaintextSource,
        exam_id: str | None,
    ) -> _PreparedUpload:
        """🇺🇸 Names the file and seals what the reservation needs.

        On an exam the vault asks for the attachment kind. A DICOM file must
        also declare `media_kind` (the vault takes it no other way); images,
        videos and PDFs go as private attachments, which nothing processes.

        🇧🇷 Nomeia o arquivo e sela o que a reserva precisa.

        Num exame o cofre pede o tipo do anexo. Um arquivo DICOM também precisa
        declarar `media_kind` (o cofre não o aceita de outro jeito); imagens,
        vídeos e PDFs vão como anexo privado, que nada processa.
        """
        name = item.resolved_name()
        mime_type = item.resolved_mime_type(name)
        kinds: dict[str, str] = {}
        if exam_id is not None:
            kinds["file_kind"] = exam_file_kind(mime_type, name)
            if kinds["file_kind"] == "dicom":
                kinds["media_kind"] = "dicom"
        metadata = FileMetadata(
            name=name, mime_type=mime_type or "", exam_id=exam_id if "media_kind" in kinds else None
        )
        file_key, entry = self._seal_node(owner, node_id, context, metadata)
        entry = {**entry, **kinds, "size": object_size(plaintext.size)}
        return _PreparedUpload(node_id=node_id, plaintext=plaintext, file_key=file_key, stage_entry=entry)

    def _upload_batch(self, batch: builtins.list[UploadSource], destination: Destination) -> builtins.list[DriveNode]:
        """🇺🇸 Stage → upload each file → confirm the single `PUT`s together.

        🇧🇷 Reservar → subir cada arquivo → confirmar os `PUT`s únicos juntos.
        """
        plaintexts = [_plaintext_source(item.source) for item in batch]

        def stage() -> tuple[Owner, builtins.list[_PreparedUpload], dict[str, StagedNode]]:
            """🇺🇸 One attempt at the reservation. 🇧🇷 Uma tentativa de reserva."""
            owner = self._owner(destination)
            node_ids = [new_id(self._entropy) for _ in batch]
            contexts = self._reserve(destination.security_group_id, node_ids)
            prepared = [
                self._prepare(owner, node_id, contexts[node_id].value, item, plaintext, destination.exam_id)
                for node_id, item, plaintext in zip(node_ids, batch, plaintexts, strict=True)
            ]
            return owner, prepared, self._stage(destination, [upload.stage_entry for upload in prepared])

        try:
            owner, prepared, staged = self._keys.with_fresh_generation(stage)
            finished: dict[str, DriveNode] = {}
            singles: builtins.list[str] = []
            for upload in prepared:
                node = staged.get(upload.node_id)
                if node is None or node.kind != "file":
                    raise ProtocolError(
                        f"🇺🇸 the reservation did not return a file node for {upload.node_id!r}. "
                        f"🇧🇷 a reserva não devolveu um nó de arquivo para {upload.node_id!r}."
                    )
                # 🇺🇸 The key the vault recorded, not the one just made: it is the one readers will unwrap.
                # 🇧🇷 A chave que o cofre gravou, não a que acabou de nascer: é ela que quem lê vai abrir.
                file_key = owner.unwrap(node.node_id, node.security_context.value, node.wrapped_file_key)
                if node.mode == "single":
                    self._put_single(node, upload, file_key)
                    singles.append(node.node_id)
                elif node.mode == "multipart":
                    finished[node.node_id] = self._put_multipart(node, upload, file_key)
                else:
                    raise ProtocolError(
                        f"🇺🇸 unknown upload mode {node.mode!r}. 🇧🇷 modo de upload desconhecido {node.mode!r}."
                    )
            finished.update(self._complete_singles(singles))
            # 🇺🇸 A confirmed node the vault did not echo back is fetched, never assumed.
            # 🇧🇷 Um nó confirmado que o cofre não ecoou é buscado, nunca presumido.
            return [finished.get(upload.node_id) or self.get(upload.node_id) for upload in prepared]
        finally:
            for plaintext in plaintexts:
                plaintext.cleanup()
