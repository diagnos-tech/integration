"""🇺🇸 `_DocumentsBase`: construction, URL shape and key handling shared by the read and write mixins.

`_Reading` (`_reading.py`) and `_Writing` (`_writing.py`) both need the same
record's open key, the same `{base}[/streams/data]` URL shape, and the same
constructor state — this is the one place they live, so `VersionedDocuments`
(`__init__.py`) is just `_Reading` and `_Writing` stitched together.

🇧🇷 `_DocumentsBase`: construção, forma de URL e chaves compartilhadas pelos mixins de leitura e escrita.

`_Reading` (`_reading.py`) e `_Writing` (`_writing.py`) precisam da mesma chave
aberta do registro, da mesma forma de URL `{base}[/streams/data]`, e do mesmo
estado de construtor — este é o único lugar onde eles vivem, então
`VersionedDocuments` (`__init__.py`) é só `_Reading` e `_Writing` costurados
juntos.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Generic

from diagnos.crypto import EntropyMixer
from diagnos.models import DocumentIndex, DocumentListItem, ResourceKind

from .._key_chain import KeyChain, segment, workspace_path
from ._ciphers import ExamCipher, PatientCipher, RecordCipher
from ._support import DATA_STREAM, STREAMS_BY_RESOURCE, RecordT, SummaryT

if TYPE_CHECKING:
    from diagnos.transport.http import VaultTransport


class _DocumentsBase(Generic[RecordT, SummaryT]):
    """🇺🇸 One resource (`patients`/`exams`) of one workspace, generic over record and summary types.

    🇧🇷 Um recurso (`patients`/`exams`) de um workspace, genérico nos tipos de registro e resumo.
    """

    def __init__(
        self,
        transport: VaultTransport,
        keys: KeyChain,
        entropy: EntropyMixer,
        *,
        resource: ResourceKind,
        record_model: type[RecordT],
        summary_model: type[SummaryT],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """🇺🇸 `keys` opens every record's key and unlocks the session on first use.

        🇧🇷 `keys` abre a chave de todo registro e desbloqueia a sessão no primeiro uso.
        """
        self._transport = transport
        self._keys = keys
        self._entropy = entropy
        self._resource = resource
        self._record_model = record_model
        self._summary_model = summary_model
        self._sleep = sleep
        # 🇺🇸 Parametrized once, so each list row validates *and serializes* as the concrete summary type.
        # 🇧🇷 Parametrizado uma vez, para cada linha validar *e serializar* como o tipo concreto do resumo.
        self._item_model: type[DocumentListItem[SummaryT]] = DocumentListItem[summary_model]  # type: ignore[valid-type]
        self._multi_stream = len(STREAMS_BY_RESOURCE[resource]) > 1
        self._base = f"{workspace_path(keys.workspace_id)}/{resource}"

    # -- paths ---------------------------------------------------------------

    def _stream_path(self, document_id: str) -> str:
        """🇺🇸 `{base}/{id}` plus `/streams/data` on a multi-stream resource — where versions and drafts live.

        🇧🇷 `{base}/{id}` mais `/streams/data` num recurso de vários fluxos — onde vivem versões e rascunhos.
        """
        stream = f"/streams/{DATA_STREAM}" if self._multi_stream else ""
        return f"{self._base}/{segment(document_id)}{stream}"

    def _stream_query(self) -> dict[str, str | int | bool]:
        """🇺🇸 `?stream=data` on a multi-stream resource, so `GET {base}/{id}` answers about the data stream.

        🇧🇷 `?stream=data` num recurso de vários fluxos, para `GET {base}/{id}` responder sobre o fluxo de dados.
        """
        return {"stream": DATA_STREAM} if self._multi_stream else {}

    # -- keys ----------------------------------------------------------------

    def _cipher(self, index: DocumentIndex) -> RecordCipher:
        """🇺🇸 The record behind `index`, open. 🇧🇷 O registro por trás de `index`, aberto."""
        workspace, patient = self._keys.workspace_id, index.patient_id
        if self._resource == "patients":
            return PatientCipher(workspace, patient, patient, self._keys.patient_key(index))
        return ExamCipher(workspace, index.document_id, patient, self._keys.exam_key(index))

    def _open_summary(self, index: DocumentIndex, cipher: RecordCipher) -> SummaryT:
        """🇺🇸 Decrypts `encrypted_summary`. 🇧🇷 Decifra o `encrypted_summary`."""
        plaintext = cipher.open_summary(index.security_context.value, index.encrypted_summary)
        return self._summary_model.model_validate_json(plaintext)

    @staticmethod
    def _seal_summary(cipher: RecordCipher, context: str, summary: SummaryT) -> dict[str, object]:
        """🇺🇸 `encrypted_summary` for `summary`, absent fields left out like `JSON.stringify` does.

        🇧🇷 O `encrypted_summary` de `summary`, campos ausentes deixados de fora como o `JSON.stringify` faz.
        """
        return cipher.seal_summary(context, summary.model_dump_json(exclude_none=True).encode("utf-8")).to_dict()

    def get_index(self, document_id: str) -> DocumentIndex:
        """🇺🇸 The index alone: one signed read, nothing decrypted. 🇧🇷 Só o índice: uma leitura, nada decifrado."""
        return self._keys.index(self._resource, document_id)
