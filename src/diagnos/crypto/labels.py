"""🇺🇸 Every place an envelope can belong to: the derivation table of PROTOCOL §7, one function per row.

A row fixes three things at once — the derived key's label and ids, the ids
in the associated data, and the padding block — so a caller never types a
label or orders ids by hand. `tests/vectors/envelope/derivations.json`, written
by the vault, pins each row byte for byte.

`context` is always the last id: the `security_context` the vault issued for
that record or object. Ids are checked before they become bytes, because an
empty or malformed one would bind the ciphertext to nothing.

🇧🇷 Todo lugar a que um envelope pode pertencer: a tabela de derivação do PROTOCOL §7, uma função por linha.

Uma linha fixa três coisas de uma vez — o rótulo e os ids da chave derivada, os
ids da AD e o bloco de preenchimento — então quem chama nunca digita um rótulo
nem ordena ids à mão. `tests/vectors/envelope/derivations.json`, escrito pelo
cofre, trava cada linha byte a byte.

`context` é sempre o último id: o `security_context` que o cofre emitiu para
aquele registro ou objeto. Os ids são conferidos antes de virar bytes, porque
um vazio ou malformado prenderia o cifrado a nada.
"""

from __future__ import annotations

import re
from typing import Final

from diagnos.errors import CryptoError

from .envelope import Binding, derive
from .secure import SecretBox

_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,128}")
# 🇺🇸 32 bytes in canonical base64url: the last character carries only 4 bits.
# 🇧🇷 32 bytes em base64url canônico: o último caractere só carrega 4 bits.
_CONTEXT: Final = re.compile(r"[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]")

SUMMARY_PADDING: Final = 256
RECORD_PADDING: Final = 1024
METADATA_PADDING: Final = 64

DRAFT_VERSION: Final = "draft"
"""🇺🇸 The fixed version id of a draft's SSE-C key. 🇧🇷 O id de versão fixo da chave de SSE-C do rascunho."""
REPORT_STREAM: Final = "report"


def _ids(*values: str) -> tuple[str, ...]:
    """🇺🇸 The ids, checked. 🇧🇷 Os ids, conferidos."""
    if not all(_ID.fullmatch(value) for value in values):
        raise CryptoError("binding: malformed id · id malformado")
    return values


def _context(value: str) -> str:
    """🇺🇸 The `security_context`, checked. 🇧🇷 O `security_context`, conferido."""
    if not _CONTEXT.fullmatch(value):
        raise CryptoError("binding: malformed security_context · security_context malformado")
    return value


def _generation(value: int) -> str:
    """🇺🇸 A key generation in decimal; they start at 1. 🇧🇷 Uma geração de chave em decimal; começam em 1."""
    if value < 1:
        raise CryptoError("binding: key generation starts at 1 · a geração começa em 1")
    return str(value)


def group_key_chain(workspace: str, group: str, generation: int, key_id: str) -> Binding:
    """🇺🇸 An older group key under a newer one; `generation`/`key_id` are the OLDER (wrapped) key's.

    🇧🇷 Uma chave de grupo antiga sob uma mais nova; `generation`/`key_id` são os da ANTIGA (a embrulhada).
    """
    ids = (*_ids(workspace, group), _generation(generation))
    return Binding("group-key-chain-wrap", ids, (*ids, *_ids(key_id)))


def patient_key(workspace: str, group: str, patient: str, generation: int, context: str) -> Binding:
    """🇺🇸 A patient's key under the group key. 🇧🇷 A chave de um paciente sob a do grupo."""
    ids = _ids(workspace, group, patient)
    return Binding("patient-key-wrap", ids, (*ids, _generation(generation), _context(context)))


def patient_summary(workspace: str, patient: str, context: str) -> Binding:
    """🇺🇸 A patient's list/search summary. 🇧🇷 O resumo de lista/busca de um paciente."""
    ids = _ids(workspace, patient)
    return Binding("patient-summary", ids, (*ids, _context(context)), SUMMARY_PADDING)


def patient_content(workspace: str, patient: str, stream: str, version: str, context: str) -> Binding:
    """🇺🇸 One committed version of a patient's record. 🇧🇷 Uma versão confirmada da ficha de um paciente."""
    ids = _ids(workspace, patient, stream, version)
    return Binding("patient-record-content", ids, (*ids, _context(context)), RECORD_PADDING)


def patient_draft(workspace: str, patient: str, stream: str, context: str) -> Binding:
    """🇺🇸 A patient record's draft. 🇧🇷 O rascunho da ficha de um paciente."""
    ids = _ids(workspace, patient, stream)
    return Binding("patient-record-draft", ids, (*ids, _context(context)), RECORD_PADDING)


def document_key(workspace: str, patient: str, document: str, context: str) -> Binding:
    """🇺🇸 An exam's key under its patient's. 🇧🇷 A chave de um exame sob a do paciente dele."""
    ids = _ids(workspace, patient, document)
    return Binding("document-key-wrap", ids, (*ids, _context(context)))


def media_output_key(workspace: str, document: str, context: str) -> Binding:
    """🇺🇸 The key of an exam's processed media, under the exam's. 🇧🇷 A chave da mídia processada, sob a do exame."""
    ids = _ids(workspace, document)
    return Binding("media-output-key-wrap", ids, (*ids, _context(context)))


def document_summary(workspace: str, patient: str, document: str, context: str) -> Binding:
    """🇺🇸 An exam's list/search summary. 🇧🇷 O resumo de lista/busca de um exame."""
    ids = _ids(workspace, patient, document)
    return Binding("document-summary", (workspace, document), (*ids, _context(context)), SUMMARY_PADDING)


def document_content(workspace: str, document: str, version: str, context: str) -> Binding:
    """🇺🇸 One committed version of an exam's content. 🇧🇷 Uma versão confirmada do conteúdo de um exame."""
    ids = _ids(workspace, document, version)
    return Binding("document-content", ids, (*ids, _context(context)), RECORD_PADDING)


def document_draft(workspace: str, document: str, context: str) -> Binding:
    """🇺🇸 An exam's draft. 🇧🇷 O rascunho de um exame."""
    ids = _ids(workspace, document)
    return Binding("document-draft", ids, (*ids, _context(context)), RECORD_PADDING)


def group_file_key(workspace: str, group: str, node: str, generation: int, context: str) -> Binding:
    """🇺🇸 A group file's key, under the group key. 🇧🇷 A chave de um arquivo do grupo, sob a do grupo."""
    ids = _ids(workspace, group, node)
    fields = (workspace, "group", group, node, _generation(generation), _context(context))
    return Binding("file-key-wrap", ids, fields)


def patient_file_key(workspace: str, patient: str, node: str, context: str) -> Binding:
    """🇺🇸 A patient file's key, under the patient's. 🇧🇷 A chave de um arquivo do paciente, sob a do paciente."""
    ids = _ids(workspace, patient, node)
    return Binding("file-key-wrap", ids, (workspace, "patient", patient, node, _context(context)))


def file_metadata(workspace: str, node: str, context: str) -> Binding:
    """🇺🇸 A file's name and type. 🇧🇷 Nome e tipo de um arquivo."""
    ids = _ids(workspace, node)
    return Binding("file-metadata", ids, (*ids, _context(context)), METADATA_PADDING)


def file_content(workspace: str, node: str, version: str, context: str) -> Binding:
    """🇺🇸 A file's bytes: `key()` is the stream key, `ad()` authenticates the first frame of each segment.

    🇧🇷 Os bytes de um arquivo: `key()` é a chave do stream, `ad()` autentica o primeiro frame de cada segmento.
    """
    ids = _ids(workspace, node, version)
    return Binding("file-content-stream", ids, (*ids, _context(context)))


def record_sse_c(parent: SecretBox, workspace: str, record: str, stream: str, version: str) -> SecretBox:
    """🇺🇸 The storage-side key of a record version; `parent` is the patient's or the exam's key.

    🇧🇷 A chave do lado do armazenamento de uma versão; `parent` é a chave do paciente ou do exame.
    """
    return derive(parent, "record-sse-c", *_ids(workspace, record, stream, version))


def file_sse_c(parent: SecretBox, workspace: str, node: str, version: str) -> SecretBox:
    """🇺🇸 The storage-side key of a file's object. 🇧🇷 A chave do lado do armazenamento do objeto de um arquivo."""
    return derive(parent, "file-sse-c", *_ids(workspace, node, version))
