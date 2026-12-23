"""🇺🇸 The drive domain (`docs/PROTOCOL.md §9`): one workspace's files and folders, and the upload-staging plan.

🇧🇷 O domínio de drive (`docs/PROTOCOL.md §9`): arquivos e pastas de um workspace, e o plano de reserva de upload.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from ._sealed import Envelope, SecurityContext

DriveNodeStatus = Literal["pending", "ready", "failed"]
DriveNodeKind = Literal["file", "folder"]
DriveUploadMode = Literal["single", "multipart"]
DriveMediaKind = Literal["image", "video", "dicom", "pdf"]


class DriveUpload(BaseModel):
    """🇺🇸 Where a node's upload stands; a folder is `ready` from birth. 🇧🇷 Em que pé está o upload de um nó."""

    model_config = ConfigDict(frozen=True)

    status: DriveNodeStatus
    mode: DriveUploadMode | None = None
    completed_at: str | None = None


class DriveStorage(BaseModel):
    """🇺🇸 The file's object: how big it is, and what it was sealed for. Absent on a folder.

    🇧🇷 O objeto do arquivo: quanto pesa, e para o que foi selado. Ausente em pasta.
    """

    model_config = ConfigDict(frozen=True)

    size_bytes: int | None = None
    declared_size_bytes: int | None = None
    total_size_bytes: int | None = None
    security_context: SecurityContext | None = None
    replacement_id: str | None = None
    """🇺🇸 The object's version, once its content was replaced. 🇧🇷 A versão do objeto, após uma troca de conteúdo."""


class DriveLifecycle(BaseModel):
    """🇺🇸 Whether the node is in the trash. 🇧🇷 Se o nó está na lixeira."""

    model_config = ConfigDict(frozen=True)

    is_deleted: bool = False
    deleted_at: str | None = None


class DriveNode(BaseModel):
    """🇺🇸 One file or folder of a workspace (`docs/PROTOCOL.md §9`) — the vault's index of it, never its content.

    Every node has its own key, wrapped under its owner's: the patient's when
    `patient_id` is set, else its group's at `key_generation`. Name and MIME
    type stay sealed in `encrypted_metadata` until `name_of` opens them on
    demand. A folder has no content; a file's size is what the vault
    measured (`size`), never just what was declared.

    🇧🇷 Um arquivo ou pasta de um workspace (`docs/PROTOCOL.md §9`) — o índice que o cofre tem dele, nunca o conteúdo.

    Todo nó tem a própria chave, embrulhada pela do dono: a do paciente quando
    há `patient_id`, senão a do grupo na `key_generation`. Nome e tipo MIME
    ficam selados em `encrypted_metadata` até `name_of` abri-los sob demanda.
    Uma pasta não tem conteúdo; o tamanho de um arquivo é o que o cofre mediu
    (`size`), nunca só o declarado.
    """

    model_config = ConfigDict(frozen=True)

    node_id: str
    workspace_id: str
    security_group_id: str
    kind: DriveNodeKind = "file"
    patient_id: str | None = None
    exam_id: str | None = None
    parent_id: str | None = None
    media_kind: DriveMediaKind | None = None
    wrapped_file_key: Envelope
    key_generation: int | None = None
    encrypted_metadata: Envelope
    upload: DriveUpload
    storage: DriveStorage | None = None
    media_processing: dict[str, Any] = Field(default_factory=dict)
    lifecycle: DriveLifecycle = Field(default_factory=DriveLifecycle)
    created_by: str
    created_at: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def status(self) -> DriveNodeStatus:
        """🇺🇸 Shorthand for `upload.status`. 🇧🇷 Atalho para `upload.status`."""
        return self.upload.status

    @computed_field  # type: ignore[prop-decorator]
    @property
    def size(self) -> int | None:
        """🇺🇸 The sealed object's size as the vault measured it. 🇧🇷 O tamanho do objeto selado, medido pelo cofre."""
        return self.storage.size_bytes if self.storage is not None else None


class FileMetadata(BaseModel):
    """🇺🇸 The plaintext of `encrypted_metadata`. `mime_type` is empty when the sender did not know it.

    🇧🇷 O texto claro de `encrypted_metadata`. `mime_type` é vazio quando quem enviou não o conhecia.
    """

    model_config = ConfigDict(frozen=True, extra="allow", hide_input_in_errors=True)

    name: str
    mime_type: str = ""
    exam_id: str | None = None


class MultipartCreate(BaseModel):
    """🇺🇸 A short-lived permission to open one multipart upload; the SDK signs that request itself.

    That is how the SSE-C key reaches storage without passing through the vault.

    🇧🇷 Uma permissão curta para abrir um upload multipart; o próprio SDK assina essa requisição.

    É assim que a chave de SSE-C chega ao armazenamento sem passar pelo cofre.
    """

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    url: str
    region: str
    access_key_id: str
    secret_access_key: str = Field(repr=False)
    session_token: str = Field(repr=False)
    headers: dict[str, str] = Field(default_factory=dict)


class StagedNode(BaseModel):
    """🇺🇸 One entry of the `POST /nodes/uploads` answer (`docs/PROTOCOL.md §9`) — a plan, not a finished node.

    Internal to `resources/drives`: it says, per file, whether to take the
    single-`PUT` path (`upload` is set) or the multipart one (`part_size`,
    with `create` to open the upload), and carries the `security_context`
    the file's content is sealed for. `wrapped_file_key` is the key the vault
    recorded: on a repeated reservation, the first one's.

    🇧🇷 Uma entrada da resposta de `POST /nodes/uploads` (`docs/PROTOCOL.md §9`) — um plano, não um nó pronto.

    Interno a `resources/drives`: diz, por arquivo, se segue o caminho de
    `PUT` único (`upload` presente) ou o multipart (`part_size`, com `create`
    para abrir o upload), e carrega o `security_context` para o qual o
    conteúdo é selado. `wrapped_file_key` é a chave que o cofre gravou: numa
    reserva repetida, a da primeira.
    """

    model_config = ConfigDict(frozen=True)

    node_id: str
    version_id: str
    wrapped_file_key: Envelope
    key_generation: int | None = None
    security_context: SecurityContext
    kind: DriveNodeKind = "file"
    mode: DriveUploadMode | None = None
    upload: dict[str, Any] | None = None
    part_size: int | None = None
    part_count: int | None = None
    upload_id: str | None = None
    create: MultipartCreate | None = None
