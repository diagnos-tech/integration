"""🇺🇸 `RecordCipher`: one open record — its key, and where each thing sealed under it belongs.

`_Reading` and `_Writing` are the same for a patient and an exam; what
differs is only which binding of `crypto/labels.py` each thing uses. That is
all the two classes below say.

🇧🇷 `RecordCipher`: um registro aberto — a chave dele, e a que lugar pertence cada coisa selada sob ela.

`_Reading` e `_Writing` são os mesmos para um paciente e um exame; o que muda é
só que binding de `crypto/labels.py` cada coisa usa. É tudo o que as duas
classes abaixo dizem.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from diagnos.crypto import (
    AeadEnvelope,
    Binding,
    SecretBox,
    labels,
    open_body,
    open_json,
    seal_body,
    seal_json,
    sse_c_headers,
)

from ._support import DATA_STREAM


@dataclass(frozen=True, slots=True)
class RecordCipher(ABC):
    """🇺🇸 Seals and opens everything of one record. 🇧🇷 Sela e abre tudo de um registro."""

    workspace_id: str
    record_id: str
    patient_id: str
    key: SecretBox

    @abstractmethod
    def _summary(self, context: str) -> Binding:
        """🇺🇸 Where the summary belongs. 🇧🇷 A que lugar pertence o resumo."""

    @abstractmethod
    def _content(self, version_id: str, context: str) -> Binding:
        """🇺🇸 Where a committed version belongs. 🇧🇷 A que lugar pertence uma versão confirmada."""

    @abstractmethod
    def _draft(self, context: str) -> Binding:
        """🇺🇸 Where the draft belongs. 🇧🇷 A que lugar pertence o rascunho."""

    @abstractmethod
    def _storage_stream(self) -> str:
        """🇺🇸 The stream's name in the SSE-C key. 🇧🇷 O nome do fluxo na chave de SSE-C."""

    def seal_summary(self, context: str, plaintext: bytes) -> AeadEnvelope:
        """🇺🇸 `encrypted_summary`, under the RECORD's context. 🇧🇷 `encrypted_summary`, sob o contexto do REGISTRO."""
        return seal_json(self.key, self._summary(context), plaintext)

    def open_summary(self, context: str, envelope: AeadEnvelope) -> bytes:
        """🇺🇸 The inverse of `seal_summary`. 🇧🇷 O inverso de `seal_summary`."""
        return open_json(self.key, self._summary(context), envelope)

    def seal_version(self, version_id: str, context: str, plaintext: bytes) -> bytes:
        """🇺🇸 A version's object body, under the VERSION's context. 🇧🇷 O corpo de uma versão, sob o contexto DELA."""
        return seal_body(self.key, self._content(version_id, context), plaintext)

    def open_version(self, version_id: str, context: str, sealed: bytes) -> bytes:
        """🇺🇸 The inverse of `seal_version`. 🇧🇷 O inverso de `seal_version`."""
        return open_body(self.key, self._content(version_id, context), sealed)

    def open_draft(self, context: str, sealed: bytes) -> bytes:
        """🇺🇸 The web editor's autosave, under its own context. 🇧🇷 O autosave do editor web, sob o próprio contexto."""
        return open_body(self.key, self._draft(context), sealed)

    def storage_headers(self, version_id: str) -> dict[str, str]:
        """🇺🇸 The SSE-C headers of one object (a version id, or `labels.DRAFT_VERSION`). 🇧🇷 Os headers de SSE-C."""
        key = labels.record_sse_c(self.key, self.workspace_id, self.record_id, self._storage_stream(), version_id)
        return sse_c_headers(key)


class PatientCipher(RecordCipher):
    """🇺🇸 A patient's record. 🇧🇷 A ficha de um paciente."""

    __slots__ = ()

    def _summary(self, context: str) -> Binding:
        """🇺🇸 `patient-summary`. 🇧🇷 `patient-summary`."""
        return labels.patient_summary(self.workspace_id, self.record_id, context)

    def _content(self, version_id: str, context: str) -> Binding:
        """🇺🇸 `patient-record-content`. 🇧🇷 `patient-record-content`."""
        return labels.patient_content(self.workspace_id, self.record_id, DATA_STREAM, version_id, context)

    def _draft(self, context: str) -> Binding:
        """🇺🇸 `patient-record-draft`. 🇧🇷 `patient-record-draft`."""
        return labels.patient_draft(self.workspace_id, self.record_id, DATA_STREAM, context)

    def _storage_stream(self) -> str:
        """🇺🇸 The patient's stream itself. 🇧🇷 O próprio fluxo do paciente."""
        return DATA_STREAM


class ExamCipher(RecordCipher):
    """🇺🇸 An exam's content. 🇧🇷 O conteúdo de um exame."""

    __slots__ = ()

    def _summary(self, context: str) -> Binding:
        """🇺🇸 `document-summary`. 🇧🇷 `document-summary`."""
        return labels.document_summary(self.workspace_id, self.patient_id, self.record_id, context)

    def _content(self, version_id: str, context: str) -> Binding:
        """🇺🇸 `document-content`. 🇧🇷 `document-content`."""
        return labels.document_content(self.workspace_id, self.record_id, version_id, context)

    def _draft(self, context: str) -> Binding:
        """🇺🇸 `document-draft`. 🇧🇷 `document-draft`."""
        return labels.document_draft(self.workspace_id, self.record_id, context)

    def _storage_stream(self) -> str:
        """🇺🇸 An exam's only stream has a fixed name here. 🇧🇷 O único fluxo de um exame tem nome fixo aqui."""
        return labels.REPORT_STREAM
