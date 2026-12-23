"""🇺🇸 `_Writing`: the two-phase write path — seal, reserve, `PUT`, commit — plus the patch-only flag flip.

🇧🇷 `_Writing`: o caminho de gravação em duas fases — selar, reservar, `PUT`, confirmar — e a troca de flag só-patch.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import httpx

from diagnos.crypto import labels, sealed_body_size
from diagnos.errors import ConflictError, ProtocolError, VaultError
from diagnos.models import DocumentIndex, SecurityContext

from .._key_chain import segment
from ._base import _DocumentsBase
from ._ciphers import RecordCipher
from ._support import (
    COMMIT_ATTEMPTS,
    COMMIT_BACKOFF_SECONDS,
    DATA_STREAM,
    STAGE_PENDING_ATTEMPTS,
    STAGE_PENDING_BACKOFF_SECONDS,
    OpenedDocument,
    RecordT,
    SummaryT,
    _is_retryable_commit_failure,
)

NewRecord = Callable[[], tuple[RecordCipher, str, dict[str, Any]]]
"""🇺🇸 A fresh record: its cipher, its context and the fields its creation carries. 🇧🇷 Um registro novo."""


class _Writing(_DocumentsBase[RecordT, SummaryT]):
    """🇺🇸 The create/update/flag routes of `VersionedDocuments`.

    🇧🇷 As rotas de criar/atualizar/trocar flag de `VersionedDocuments`.
    """

    # -- writing -------------------------------------------------------------

    @staticmethod
    def _serialize(record: RecordT) -> bytes:
        """🇺🇸 The record as JSON, absent fields left out (`exclude_none`), as the web app writes it.

        🇧🇷 O registro como JSON, campos ausentes deixados de fora (`exclude_none`), como o app web grava.
        """
        return record.model_dump_json(exclude_none=True).encode("utf-8")

    def _upload(self, staged: Mapping[str, Any], cipher: RecordCipher, plaintext: bytes) -> None:
        """🇺🇸 Seals `plaintext` for the reserved version and `PUT`s it to the signed URL.

        The headers are what the vault fixed in the signature
        (`content-length`, `if-none-match: *` — a version is only ever
        created, never overwritten) plus the SSE-C key, which only the SDK
        knows.

        🇧🇷 Sela `plaintext` para a versão reservada e faz `PUT` na URL assinada.

        Os headers são o que o cofre fixou na assinatura (`content-length`,
        `if-none-match: *` — uma versão só é criada, nunca regravada) mais a
        chave de SSE-C, que só o SDK conhece.
        """
        version_id = str(staged["version_id"])
        sealed = cipher.seal_version(version_id, staged["security_context"]["value"], plaintext)
        headers = {str(name).lower(): str(value) for name, value in (staged["upload"].get("headers") or {}).items()}
        declared = headers.get("content-length")
        if declared is not None and int(declared) != len(sealed):
            raise ProtocolError(
                f"🇺🇸 the vault signed {declared} bytes but the sealed version has {len(sealed)}. "
                f"🇧🇷 o cofre assinou {declared} bytes mas a versão selada tem {len(sealed)}."
            )
        self._transport.upload_bytes(staged["upload"]["url"], sealed, {**headers, **cipher.storage_headers(version_id)})

    def _stage(self, document_id: str, body: Mapping[str, Any]) -> dict[str, Any]:
        """🇺🇸 `POST {stream}/versions`, retrying briefly while another writer holds the pending slot.

        🇧🇷 `POST {fluxo}/versions`, retentando por pouco tempo enquanto outro escritor segura o slot pendente.
        """
        path = f"{self._stream_path(document_id)}/versions"
        for attempt in range(1, STAGE_PENDING_ATTEMPTS + 1):
            try:
                result: dict[str, Any] = self._transport.post(path, json=dict(body))
                return result
            except ConflictError as exc:
                if exc.code != "DocumentVersionPending" or attempt == STAGE_PENDING_ATTEMPTS:
                    raise
                self._sleep(STAGE_PENDING_BACKOFF_SECONDS * attempt)
        raise AssertionError("unreachable · inalcançável")  # pragma: no cover

    def _commit(self, document_id: str, version_id: str) -> DocumentIndex:
        """🇺🇸 `POST {stream}/versions/{version_id}/commit`, retried with backoff — a replay is idempotent.

        🇧🇷 `POST {fluxo}/versions/{version_id}/commit`, retentado com backoff — reenviar é idempotente.
        """
        path = f"{self._stream_path(document_id)}/versions/{segment(version_id)}/commit"
        for attempt in range(1, COMMIT_ATTEMPTS + 1):
            try:
                result = self._transport.post(path)
                return DocumentIndex.model_validate(result["document"])
            except (httpx.TransportError, VaultError) as exc:
                if not _is_retryable_commit_failure(exc) or attempt == COMMIT_ATTEMPTS:
                    raise
                self._sleep(COMMIT_BACKOFF_SECONDS * 2 ** (attempt - 1))
        raise AssertionError("unreachable · inalcançável")  # pragma: no cover

    def reserve(self, ids: Mapping[str, str]) -> SecurityContext:
        """🇺🇸 `POST {base}/reserve`: the context of a record that does not exist yet; it records nothing.

        🇧🇷 `POST {base}/reserve`: o contexto de um registro que ainda não existe; não grava nada.
        """
        result = self._transport.post(f"{self._base}/reserve", json=dict(ids))
        return SecurityContext.model_validate(result["security_context"])

    def create(
        self,
        record: RecordT,
        *,
        security_group: str,
        summary: SummaryT,
        new_record: NewRecord,
    ) -> OpenedDocument[RecordT, SummaryT]:
        """🇺🇸 A fresh record under `security_group`: reserve → `PUT` → commit the first version.

        `new_record` is the resource's own part: pick an id, reserve its
        context, make and wrap the key. It runs again, once, when the vault
        says the group's key rotated meanwhile (`StaleGroupGeneration`).

        🇧🇷 Um registro novo sob `security_group`: reservar → `PUT` → confirmar a primeira versão.

        `new_record` é a parte do próprio recurso: escolher um id, reservar o
        contexto dele, criar e embrulhar a chave. Ele roda de novo, uma vez,
        quando o cofre diz que a chave do grupo girou no meio-tempo
        (`StaleGroupGeneration`).
        """
        plaintext = self._serialize(record)

        def reserve() -> tuple[RecordCipher, Any]:
            """🇺🇸 One attempt at the reservation. 🇧🇷 Uma tentativa de reserva."""
            cipher, context, fields = new_record()
            body = {
                "security_group_id": security_group,
                **fields,
                "encrypted_summary": self._seal_summary(cipher, context, summary),
                "content_length": sealed_body_size(len(plaintext), labels.RECORD_PADDING),
                "stream": DATA_STREAM,
            }
            return cipher, self._transport.post(self._base, json=body)

        cipher, staged = self._keys.with_fresh_generation(reserve)
        self._upload(staged, cipher, plaintext)
        index = self._commit(cipher.record_id, str(staged["version_id"]))
        return OpenedDocument(index, record, summary, version_id=str(staged["version_id"]))

    def update(
        self,
        document_id: str,
        record: RecordT,
        *,
        summary: Callable[[SummaryT], SummaryT],
        fields: Mapping[str, Any] | None = None,
        expected_latest_version_id: str | None = None,
    ) -> OpenedDocument[RecordT, SummaryT]:
        """🇺🇸 A new complete version of `record`, sealed under the record's existing key.

        `summary` maps the current summary to the new one, so a resource can
        carry forward what is not part of the record (a patient's `tags`).
        `expected_latest_version_id` makes the vault refuse the write — a
        `ConflictError` with `code` `"DocumentVersionMismatch"` — if someone
        else committed a version since you read it.

        🇧🇷 Uma versão nova e completa de `record`, selada sob a chave existente do registro.

        `summary` transforma o resumo atual no novo, para um recurso carregar
        adiante o que não é parte do registro (as `tags` de um paciente).
        `expected_latest_version_id` faz o cofre recusar a gravação — um
        `ConflictError` com `code` `"DocumentVersionMismatch"` — se outra
        pessoa confirmou uma versão depois da sua leitura.
        """
        index = self.get_index(document_id)
        cipher = self._cipher(index)
        new_summary = summary(self._open_summary(index, cipher))
        plaintext = self._serialize(record)
        body: dict[str, Any] = {
            "content_length": sealed_body_size(len(plaintext), labels.RECORD_PADDING),
            "encrypted_summary": self._seal_summary(cipher, index.security_context.value, new_summary),
            **(fields or {}),
        }
        if expected_latest_version_id is not None:
            body["expected_latest_version_id"] = expected_latest_version_id
        staged = self._stage(document_id, body)
        if staged.get("staged") is not True:
            raise ProtocolError(
                "🇺🇸 the vault answered a version reservation as patch-only. "
                "🇧🇷 o cofre respondeu uma reserva de versão como só-patch."
            )
        self._upload(staged, cipher, plaintext)
        committed = self._commit(document_id, str(staged["version_id"]))
        return OpenedDocument(committed, record, new_summary, version_id=str(staged["version_id"]))

    def set_flags(
        self, document_id: str, *, is_archived: bool | None = None, is_deleted: bool | None = None
    ) -> DocumentIndex:
        """🇺🇸 Flips `is_archived`/`is_deleted` in place — a patch-only reservation: no version, no upload.

        🇧🇷 Troca `is_archived`/`is_deleted` no lugar — uma reserva só de patch: sem versão, sem upload.
        """
        self._keys.keyring()  # 🇺🇸 lazy unlock before signing (see `list`) 🇧🇷 unlock preguiçoso antes de assinar
        body = {
            name: value
            for name, value in (("is_archived", is_archived), ("is_deleted", is_deleted))
            if value is not None
        }
        result = self._transport.post(f"{self._stream_path(document_id)}/versions", json=body)
        return DocumentIndex.model_validate(result["document"])
