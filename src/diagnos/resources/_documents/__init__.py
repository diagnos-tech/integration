"""🇺🇸 `VersionedDocuments`: the one engine behind patients and exams (`docs/PROTOCOL.md §8`).

`resources/patients.py` and `resources/exams.py` are thin, resource-specific
faces (they know the record type, the summary and the clear fields); every
byte of protocol — paths, keys, sealing, upload, commit — lives here once,
and follows the web app step for step, because a document is only useful if
both of them can open it:

- **Keys.** One key per record: a patient's wrapped under the group's, an
  exam's under its patient's (`_key_chain.py`). Everything sealed under it is
  bound to its exact place — record, version and the `security_context` the
  vault issues for each (`crypto/labels.py`, `_ciphers.py`).
- **Creating** starts here, not at the vault: the SDK picks the id, asks for
  its context (`POST …/reserve`, which records nothing), and only then wraps
  the key and seals the summary, because both carry the context.
- **Writing** is two-phase: reserve (`POST`, which returns a signed `PUT`
  URL locked to the exact sealed size) → `PUT` the sealed bytes, with the
  SSE-C key → commit. Every version is a complete record, never a delta. The
  sealed summary (`encrypted_summary`) travels with the reservation.
- **Reading** follows the web app's precedence rule: the stream's draft head
  (the editor's autosave) wins when it is newer than the latest version.
- **Archive/delete** are patch-only reservations: no new version, no upload.

This is a package, not a single module, so no file grows past the project's
~250-line convention: `_support.py` holds the constants and small free
functions both directions share; `_base.py` is construction, URL shape and
key handling; `_reading.py` and `_writing.py` are the two halves of the
protocol, as mixins `VersionedDocuments` below stitches together.

🇧🇷 `VersionedDocuments`: o único motor por trás de pacientes e exames (`docs/PROTOCOL.md §8`).

`resources/patients.py` e `resources/exams.py` são faces finas por recurso
(conhecem o tipo do registro, o resumo e os campos em claro); todo byte de
protocolo — paths, chaves, selagem, upload, commit — vive aqui uma vez, e
segue o app web passo a passo, porque um documento só serve se os dois
conseguem abri-lo:

- **Chaves.** Uma chave por registro: a de um paciente embrulhada pela do
  grupo, a de um exame pela do paciente dele (`_key_chain.py`). Tudo que é
  selado sob ela fica preso ao lugar exato — registro, versão e o
  `security_context` que o cofre emite para cada um (`crypto/labels.py`,
  `_ciphers.py`).
- **Criar** começa aqui, não no cofre: o SDK escolhe o id, pede o contexto dele
  (`POST …/reserve`, que não grava nada), e só então embrulha a chave e sela o
  resumo, porque os dois levam o contexto.
- **Gravar** é em duas fases: reservar (`POST`, que devolve uma URL de `PUT`
  assinada travada no tamanho selado exato) → `PUT` dos bytes selados, com a
  chave de SSE-C → commit. Toda versão é um registro completo, nunca um delta.
  O resumo selado (`encrypted_summary`) viaja com a reserva.
- **Ler** segue a regra de precedência do app web: a cabeça de rascunho do
  fluxo (o autosave do editor) vence quando é mais nova que a versão corrente.
- **Arquivar/apagar** são reservas só de patch: sem versão nova, sem upload.

Isto é um pacote, não um módulo único, para nenhum arquivo passar da
convenção de ~250 linhas do projeto: `_support.py` guarda as constantes e
pequenas funções livres que as duas direções compartilham; `_base.py` é
construção, forma de URL e manejo de chaves; `_reading.py` e `_writing.py`
são as duas metades do protocolo, como mixins que `VersionedDocuments`
abaixo costura.
"""

from __future__ import annotations

from ._ciphers import ExamCipher, PatientCipher
from ._reading import _Reading
from ._support import (
    COMMIT_ATTEMPTS,
    COMMIT_BACKOFF_SECONDS,
    DATA_STREAM,
    DEFAULT_PAGE_SIZE,
    STAGE_PENDING_ATTEMPTS,
    STAGE_PENDING_BACKOFF_SECONDS,
    STREAMS_BY_RESOURCE,
    OpenedDocument,
    RecordT,
    SummaryT,
    coerce_record,
)
from ._support import _is_retryable_commit_failure as _is_retryable_commit_failure
from ._writing import _Writing

__all__ = [
    "COMMIT_ATTEMPTS",
    "COMMIT_BACKOFF_SECONDS",
    "DATA_STREAM",
    "DEFAULT_PAGE_SIZE",
    "STAGE_PENDING_ATTEMPTS",
    "STAGE_PENDING_BACKOFF_SECONDS",
    "STREAMS_BY_RESOURCE",
    "ExamCipher",
    "OpenedDocument",
    "PatientCipher",
    "VersionedDocuments",
    "coerce_record",
]


class VersionedDocuments(_Reading[RecordT, SummaryT], _Writing[RecordT, SummaryT]):
    """🇺🇸 One resource (`patients`/`exams`) of one workspace, generic over record and summary types.

    Assembled from `_Reading` and `_Writing` (both built on `_DocumentsBase`
    for construction, URL shape and key handling); nothing is added here —
    this class exists so the two halves have one name and one instance.

    🇧🇷 Um recurso (`patients`/`exams`) de um workspace, genérico nos tipos de registro e resumo.

    Montada a partir de `_Reading` e `_Writing` (ambas construídas sobre
    `_DocumentsBase` para construção, forma de URL e manejo de chaves); nada
    é acrescentado aqui — esta classe existe para as duas metades terem um
    nome e uma instância só.
    """
