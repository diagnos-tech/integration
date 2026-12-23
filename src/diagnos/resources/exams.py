"""🇺🇸 `Exams`: the exam-shaped face of `VersionedDocuments` (`docs/PROTOCOL.md §8`).

🇧🇷 `Exams`: a face de exame de `VersionedDocuments` (`docs/PROTOCOL.md §8`).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from diagnos.crypto import EntropyMixer, generate_key, labels, wrap_key
from diagnos.dates import TimePrecision, truncate_timestamp
from diagnos.errors import InputError
from diagnos.models import DocumentIndex, Exam, ExamListItem, ExamRecord, ExamSummary, Page

from ._documents import DEFAULT_PAGE_SIZE, ExamCipher, OpenedDocument, VersionedDocuments, coerce_record
from ._key_chain import KeyChain, new_id
from .patients import require_single_group


class Exams:
    """🇺🇸 `vault.exams` — list, read, create, update, archive/unarchive, delete/restore.

    🇧🇷 `vault.exams` — listar, ler, criar, atualizar, arquivar/desarquivar, apagar/restaurar.
    """

    def __init__(
        self,
        documents: VersionedDocuments[ExamRecord, ExamSummary],
        keys: KeyChain,
        entropy: EntropyMixer,
        *,
        time_precision: TimePrecision | None = None,
    ) -> None:
        """🇺🇸 Wraps a `VersionedDocuments` for `exams`; `time_precision` truncates dates before sealing.

        🇧🇷 Envolve um `VersionedDocuments` de `exams`; `time_precision` trunca datas antes de selar.
        """
        self._documents = documents
        self._keys = keys
        self._entropy = entropy
        self._time_precision = time_precision

    def list(
        self,
        *,
        security_group: str | None = None,
        include_deleted: bool = False,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
    ) -> Page[ExamListItem]:
        """🇺🇸 One page of exams, each with its decrypted summary (title, modality, date).

        🇧🇷 Uma página de exames, cada um com o resumo decifrado (título, modalidade, data).
        """
        return self._documents.list(
            security_group=security_group, include_deleted=include_deleted, limit=limit, cursor=cursor
        )

    def iter_all(
        self,
        *,
        security_group: str | None = None,
        include_deleted: bool = False,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[ExamListItem]:
        """🇺🇸 Every exam, across all pages. 🇧🇷 Todo exame, por todas as páginas."""
        return self._documents.iter_all(security_group=security_group, include_deleted=include_deleted, limit=limit)

    def get(self, exam_id: str, *, version_id: str | None = None, include_draft: bool = True) -> Exam:
        """🇺🇸 Fetches and decrypts one exam: the newest content (draft included), or `version_id`.

        🇧🇷 Busca e decifra um exame: o conteúdo mais novo (rascunho incluído), ou `version_id`.
        """
        return _exam(self._documents.read(exam_id, version_id=version_id, include_draft=include_draft))

    def index(self, exam_id: str) -> DocumentIndex:
        """🇺🇸 The exam's metadata — group, versions, flags, whether it is published — without opening the record.

        🇧🇷 O metadado do exame — grupo, versões, flags, se está publicado — sem abrir o registro.
        """
        return self._documents.get_index(exam_id)

    def create(
        self, record: ExamRecord | Mapping[str, Any], *, patient_id: str, security_group: str | None = None
    ) -> Exam:
        """🇺🇸 Seals `record` under a new key of `patient_id` and creates the exam with its first version.

        An exam always lives in its patient's security group, so
        `security_group` is optional: when given, it must be that one, and a
        different group is an `InputError` before anything is encrypted.
        Everything but the patient link stays sealed, modality included.

        🇧🇷 Sela `record` sob uma chave nova de `patient_id` e cria o exame com a primeira versão.

        Um exame sempre mora no security group do paciente dele, então
        `security_group` é opcional: quando dado, precisa ser esse mesmo, e um
        grupo diferente é um `InputError` antes de qualquer coisa ser cifrada.
        Tudo menos o vínculo com o paciente fica selado, modalidade inclusive.
        """
        exam_record = self._anonymize(coerce_record(ExamRecord, record))
        patient = self._keys.index("patients", patient_id)
        group = patient.security_group_id
        if security_group is not None and require_single_group(security_group) != group:
            raise InputError(
                f"patient {patient_id!r} belongs to security group {group!r}, and its exams live there too, not in "
                f"{security_group!r} · o paciente {patient_id!r} é do security group {group!r}, e os exames dele "
                f"também, não de {security_group!r}"
            )
        patient_key = self._keys.patient_key(patient)

        def new_record() -> tuple[ExamCipher, str, dict[str, Any]]:
            """🇺🇸 A new id, key and media key, wrapped under the patient's. 🇧🇷 Id, chave e chave de mídia novos."""
            exam_id, workspace = new_id(self._entropy), self._keys.workspace_id
            context = self._documents.reserve({"patient_id": patient_id, "exam_id": exam_id})
            key = generate_key(self._entropy)
            place = labels.document_key(workspace, patient_id, exam_id, context.value)
            media_place = labels.media_output_key(workspace, exam_id, context.value)
            fields = {
                "exam_id": exam_id,
                "patient_id": patient_id,
                "security_context": context.model_dump(),
                "wrapped_document_key": wrap_key(patient_key, place, key).to_dict(),
                "wrapped_media_output_key": wrap_key(key, media_place, generate_key(self._entropy)).to_dict(),
            }
            return ExamCipher(workspace, exam_id, patient_id, key), context.value, fields

        opened = self._documents.create(
            exam_record, security_group=group, summary=ExamSummary.of(exam_record), new_record=new_record
        )
        return _exam(opened)

    def update(
        self,
        exam_id: str,
        record: ExamRecord | Mapping[str, Any],
        *,
        expected_latest_version_id: str | None = None,
        revision: bool = False,
    ) -> Exam:
        """🇺🇸 Seals a new complete version of `record` (see `Patients.update` for the conflict guard).

        A published exam is frozen: the vault refuses new content with a
        `ConflictError` whose `code` is `"DocumentPublished"`. Pass
        `revision=True` to open a correction on purpose; the exam goes back
        to draft and must be published again.

        🇧🇷 Sela uma versão nova e completa de `record` (ver `Patients.update` para a trava de conflito).

        Um exame publicado fica congelado: o cofre recusa conteúdo novo com um
        `ConflictError` cujo `code` é `"DocumentPublished"`. Passe
        `revision=True` para abrir uma retificação de propósito; o exame volta
        a rascunho e precisa ser publicado de novo.
        """
        exam_record = self._anonymize(coerce_record(ExamRecord, record))
        opened = self._documents.update(
            exam_id,
            exam_record,
            summary=lambda _current: ExamSummary.of(exam_record),
            fields={"revision": True} if revision else None,
            expected_latest_version_id=expected_latest_version_id,
        )
        return _exam(opened)

    def archive(self, exam_id: str) -> DocumentIndex:
        """🇺🇸 Marks the exam archived (no new version). 🇧🇷 Marca o exame arquivado (sem versão nova)."""
        return self._documents.set_flags(exam_id, is_archived=True)

    def unarchive(self, exam_id: str) -> DocumentIndex:
        """🇺🇸 Clears the archived flag (no new version). 🇧🇷 Tira a flag de arquivado (sem versão nova)."""
        return self._documents.set_flags(exam_id, is_archived=False)

    def delete(self, exam_id: str) -> DocumentIndex:
        """🇺🇸 Moves the exam to the trash — a flag, never a hard delete; `restore` undoes it.

        🇧🇷 Manda o exame para a lixeira — uma flag, nunca um apagar de verdade; `restore` desfaz.
        """
        return self._documents.set_flags(exam_id, is_deleted=True)

    def restore(self, exam_id: str) -> DocumentIndex:
        """🇺🇸 Takes the exam out of the trash. 🇧🇷 Tira o exame da lixeira."""
        return self._documents.set_flags(exam_id, is_deleted=False)

    def _anonymize(self, record: ExamRecord) -> ExamRecord:
        """🇺🇸 Truncates `exam_date` to `time_precision`, as the web app does before sealing.

        🇧🇷 Trunca `exam_date` em `time_precision`, como o app web faz antes de selar.
        """
        if self._time_precision is None or record.exam_date is None:
            return record
        return record.model_copy(update={"exam_date": truncate_timestamp(record.exam_date, self._time_precision)})


def _exam(opened: OpenedDocument[ExamRecord, ExamSummary]) -> Exam:
    """🇺🇸 The public `Exam` for one engine result. 🇧🇷 O `Exam` público de um resultado do motor."""
    return Exam(
        index=opened.index,
        record=opened.record,
        summary=opened.summary,
        version_id=opened.version_id,
        draft_rev=opened.draft_rev,
    )
