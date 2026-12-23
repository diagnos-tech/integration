"""🇺🇸 Shared ground for the document contract tests: fixed records, vault-shaped bodies, and the SDK wired to Pact.

`test_patients.py` and `test_exams.py` declare the interactions; this
module holds what both need — the fixed keys and records, the index,
stream and reservation bodies the vault answers with, an in-memory object
store, and `Patients`/`Exams` built on a real transport pointed at the Pact
mock. Everything sealed is made by `_crypto.py`, an implementation
independent of the SDK, in the places written out below by hand.

🇧🇷 Base comum dos testes de contrato de documentos: registros fixos, corpos no formato do cofre, e o SDK ligado ao Pact.

`test_patients.py` e `test_exams.py` declaram as interações; este módulo
guarda o que os dois precisam — as chaves e registros fixos, os corpos de
índice, stream e reserva com que o cofre responde, um armazenamento de
objetos em memória, e `Patients`/`Exams` montados sobre um transporte de
verdade apontado para o mock do Pact. Tudo que é selado sai do `_crypto.py`,
uma implementação independente do SDK, nos lugares escritos à mão abaixo.
"""

from __future__ import annotations

from typing import Any

import httpx
from _trust import GROUP_KEY, GROUP_KEY_ID, WORKSPACE_ID
from pact import Pact, match
from pydantic import BaseModel

from diagnos import ExamRecord, ExamSummary, PatientRecord, PatientSummary
from diagnos.crypto import EntropyMixer
from diagnos.crypto.secure import SecretBox
from diagnos.models import ResourceKind
from diagnos.resources._documents import VersionedDocuments
from diagnos.resources._key_chain import KeyChain
from diagnos.resources.exams import Exams
from diagnos.resources.patients import Patients
from diagnos.session.keyring import Keyring
from diagnos.trust.group_keys import GroupKey

from _crypto import Place, b64url, body_length, derive, fixed_bytes, seal_body, seal_json, sse_c_headers
from _wire import (
    ACCOUNT_ID,
    EXTERNAL_PREFIX,
    HTTPS_URL,
    SECURITY_GROUP_ID,
    context,
    envelope,
    from_state,
    instant,
    literal,
    ok,
    path,
    session_keys,
    signed_headers,
    workspace_state,
)
from conftest import make_transport

PATIENT_KEY = fixed_bytes("patient/key")
EXAM_KEY = fixed_bytes("exam/key")
PATIENT_ID = "patient-contract-0001"
EXAM_ID = "exam-contract-0000001"
VERSION_1 = "version-contract-1"
VERSION_2 = "version-contract-2"
RECORD_CONTEXT = b64url(fixed_bytes("document/record-context"))
CONTEXT = b64url(fixed_bytes("document/version-context"))
DRAFT_CONTEXT = b64url(fixed_bytes("document/draft-context"))
CREATED_AT = "2026-09-01T12:00:00.000Z"
DRAFT_AT = "2026-09-01T12:05:00.000Z"
UPLOAD_URL = "https://storage.diagnosusercontent.com/upload?X-Amz-Signature=contract"
DOWNLOAD_URL = "https://storage.diagnosusercontent.com/download?X-Amz-Signature=contract"
DRAFT_URL = "https://storage.diagnosusercontent.com/draft?X-Amz-Signature=contract"

MARIA = PatientRecord(legal_name="Maria da Silva", display_name="Maria", birth_date="1984-03-02")
MARIA_DRAFT = MARIA.model_copy(update={"display_name": "Maria (rascunho)"})
MARIA_SUMMARY = PatientSummary.of(MARIA, ["diabetes"])
SCAN = ExamRecord(title="RM de crânio", modality="MR", exam_date="2026-09-01")
SCAN_SUMMARY = ExamSummary.of(SCAN)

WS_PATTERN = rf"^{EXTERNAL_PREFIX}/workspaces/[^/]+"
WS_EXPR = f"{EXTERNAL_PREFIX}/workspaces/${{workspace_id}}"
BASE = f"{EXTERNAL_PREFIX}/workspaces/{WORKSPACE_ID}"

# -- where each thing is sealed (`docs/PROTOCOL.md §7`) --------------------------

_PATIENT = (WORKSPACE_ID, PATIENT_ID)
PATIENT_KEY_PLACE = Place(
    "patient-key-wrap",
    (WORKSPACE_ID, SECURITY_GROUP_ID, PATIENT_ID),
    (WORKSPACE_ID, SECURITY_GROUP_ID, PATIENT_ID, "1", RECORD_CONTEXT),
)
EXAM_KEY_PLACE = Place(
    "document-key-wrap",
    (WORKSPACE_ID, PATIENT_ID, EXAM_ID),
    (WORKSPACE_ID, PATIENT_ID, EXAM_ID, RECORD_CONTEXT),
)
SUMMARY_PLACES = {
    "patients": Place("patient-summary", _PATIENT, (*_PATIENT, RECORD_CONTEXT), 256),
    "exams": Place(
        "document-summary", (WORKSPACE_ID, EXAM_ID), (WORKSPACE_ID, PATIENT_ID, EXAM_ID, RECORD_CONTEXT), 256
    ),
}
RECORD_KEYS = {"patients": PATIENT_KEY, "exams": EXAM_KEY}
DRAFT_PLACE = Place("patient-record-draft", (*_PATIENT, "data"), (*_PATIENT, "data", DRAFT_CONTEXT), 1024)


def version_place(resource: str, version_id: str) -> Place:
    """🇺🇸 Where a committed version is sealed. 🇧🇷 A que lugar pertence uma versão confirmada."""
    patients = resource == "patients"
    ids = (*_PATIENT, "data", version_id) if patients else (WORKSPACE_ID, EXAM_ID, version_id)
    return Place("patient-record-content" if patients else "document-content", ids, (*ids, CONTEXT), 1024)


def storage_headers(resource: str, version_id: str) -> dict[str, str]:
    """🇺🇸 The SSE-C headers of a version's object. 🇧🇷 Os headers de SSE-C do objeto de uma versão."""
    record, stream = (PATIENT_ID, "data") if resource == "patients" else (EXAM_ID, "report")
    return sse_c_headers(derive(RECORD_KEYS[resource], "record-sse-c", WORKSPACE_ID, record, stream, version_id))


def plaintext(record: BaseModel) -> bytes:
    """🇺🇸 The record as the web app serializes it. 🇧🇷 O registro como o app web o serializa."""
    return record.model_dump_json(exclude_none=True).encode("utf-8")


def sealed_length(record: BaseModel) -> int:
    """🇺🇸 `content_length` the SDK declares: the padded record plus version, nonce and tag.

    🇧🇷 O `content_length` que o SDK declara: o registro com preenchimento mais versão, nonce e tag.
    """
    return body_length(plaintext(record), 1024)


def summary_payload(resource: str, summary: BaseModel) -> dict[str, object]:
    """🇺🇸 A real `encrypted_summary` under the fixed key. 🇧🇷 Um `encrypted_summary` real sob a chave fixa."""
    label = f"{resource}/summary"
    return seal_json(RECORD_KEYS[resource], SUMMARY_PLACES[resource], plaintext(summary), label=label)


# 🇺🇸 The wrapped keys every index carries. 🇧🇷 As chaves embrulhadas que todo índice leva.
WRAPPED_PATIENT_KEY = seal_json(GROUP_KEY, PATIENT_KEY_PLACE, PATIENT_KEY, label="patient/wrapped-key")
WRAPPED_EXAM_KEY = seal_json(PATIENT_KEY, EXAM_KEY_PLACE, EXAM_KEY, label="exam/wrapped-key")


def index_body(
    resource: str, *, summary: BaseModel, stream: dict[str, object], is_archived: bool = False
) -> dict[str, object]:
    """🇺🇸 `documentIndexResponse` as the SDK reads it: owner, wrapped key, sealed summary, `data` stream, flags.

    🇧🇷 `documentIndexResponse` como o SDK o lê: dono, chave embrulhada, resumo selado, fluxo `data`, flags.
    """
    own: dict[str, object] = (
        {"wrapped_patient_key": envelope(WRAPPED_PATIENT_KEY), "key_generation": match.int(1)}
        if resource == "patients"
        else {"exam_id": match.str(EXAM_ID), "wrapped_document_key": envelope(WRAPPED_EXAM_KEY)}
    )
    return {
        "workspace_id": match.str(WORKSPACE_ID),
        "resource": literal(resource),
        "security_group_id": match.str(SECURITY_GROUP_ID),
        "patient_id": match.str(PATIENT_ID),
        **own,
        "encrypted_summary": envelope(summary_payload(resource, summary)),
        "security_context": context(RECORD_CONTEXT),
        "streams": {"data": stream},
        "lifecycle": {"is_archived": match.bool(is_archived), "is_deleted": match.bool(False)},
        "created_at": instant(CREATED_AT),
        "created_by": match.str(ACCOUNT_ID),
        "updated_at": instant(CREATED_AT),
    }


def patient_index(**stream: Any) -> dict[str, object]:
    """🇺🇸 Maria's index with one committed version. 🇧🇷 O índice da Maria com uma versão confirmada."""
    return index_body("patients", summary=MARIA_SUMMARY, stream=stream_body(size=sealed_length(MARIA), **stream))


def exam_index() -> dict[str, object]:
    """🇺🇸 The scan's index with one committed version. 🇧🇷 O índice do exame com uma versão confirmada."""
    return index_body("exams", summary=SCAN_SUMMARY, stream=stream_body(size=sealed_length(SCAN)))


def stream_body(*, size: int, pending: str | None = None, draft: dict[str, object] | None = None) -> dict[str, object]:
    """🇺🇸 One committed version (`VERSION_1`), optionally a pending id and a draft head.

    🇧🇷 Uma versão confirmada (`VERSION_1`), opcionalmente um id pendente e uma cabeça de rascunho.
    """
    stream: dict[str, object] = {
        "latest_version_id": match.str(VERSION_1),
        "versions": match.each_like(
            {
                "version_id": match.str(VERSION_1),
                "size_bytes": match.int(size),
                "created_at": instant(CREATED_AT),
                "created_by": match.str(ACCOUNT_ID),
            }
        ),
    }
    if pending is not None:
        stream["pending_version_id"] = match.str(pending)
    if draft is not None:
        stream["draft"] = draft
    return stream


def reservation_body(version_id: str, size: int) -> dict[str, object]:
    """🇺🇸 What a reservation answers that the SDK uses: the version id, its context, the `PUT` that never overwrites.

    🇧🇷 O que uma reserva responde e o SDK usa: o id da versão, o contexto dela, o `PUT` que nunca regrava.
    """
    return {
        "version_id": match.str(version_id),
        "security_context": context(CONTEXT),
        "upload": {
            "url": match.regex(UPLOAD_URL, regex=HTTPS_URL),
            "headers": {
                "content-length": match.regex(str(size), regex=r"^[1-9][0-9]*$"),
                "if-none-match": literal("*"),
            },
        },
    }


def keyring() -> Keyring:
    """🇺🇸 The session plus the one group key `test_trust.py` proves. 🇧🇷 A sessão mais a chave de `test_trust.py`."""
    group_key = GroupKey(SECURITY_GROUP_ID, 1, GROUP_KEY_ID, SecretBox.from_bytes(bytearray(GROUP_KEY)))
    return Keyring(session=session_keys(), group_keys={SECURITY_GROUP_ID: group_key})


class Storage:
    """🇺🇸 In-memory R2: serves `(headers, body)` by URL to whoever presents those headers, and records every `PUT`.

    🇧🇷 R2 em memória: serve `(headers, corpo)` por URL a quem apresenta esses headers, e registra todo `PUT`.
    """

    def __init__(self, objects: dict[str, tuple[dict[str, str], bytes]] | None = None) -> None:
        """🇺🇸 `objects` maps a download URL to its SSE-C headers and body. 🇧🇷 `objects` mapeia uma URL ao objeto."""
        self.objects = dict(objects or {})
        self.puts: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """🇺🇸 The `httpx.MockTransport` handler. 🇧🇷 O handler do `httpx.MockTransport`."""
        if request.method == "PUT":
            self.puts.append(request)
            return httpx.Response(200)
        if str(request.url) not in self.objects:
            return httpx.Response(404)
        headers, body = self.objects[str(request.url)]
        same_key = all(request.headers.get(name) == value for name, value in headers.items())
        return httpx.Response(200, content=body) if same_key else httpx.Response(400)


def sealed_version(resource: str, record: BaseModel) -> tuple[dict[str, str], bytes]:
    """🇺🇸 `VERSION_1`'s object, sealed by the oracle. 🇧🇷 O objeto de `VERSION_1`, selado pelo oráculo."""
    place = version_place(resource, VERSION_1)
    body = seal_body(RECORD_KEYS[resource], place, plaintext(record), label=f"{resource}/v1")
    return storage_headers(resource, VERSION_1), body


def _engine(
    url: str, resource: ResourceKind, record: type[Any], summary: type[Any], storage: Storage
) -> tuple[VersionedDocuments[Any, Any], KeyChain, EntropyMixer]:
    """🇺🇸 The SDK's real engine over the mock server, with the contract keyring. 🇧🇷 O motor real do SDK sobre o mock."""
    transport, ring, entropy = make_transport(url, storage=storage), keyring(), EntropyMixer()
    keys = KeyChain(transport, lambda: ring, workspace_id=WORKSPACE_ID)
    documents: VersionedDocuments[Any, Any] = VersionedDocuments(
        transport,
        keys,
        entropy,
        resource=resource,
        record_model=record,
        summary_model=summary,
        sleep=lambda seconds: None,
    )
    return documents, keys, entropy


def patients_for(url: str, storage: Storage) -> Patients:
    """🇺🇸 `vault.patients` over the mock server. 🇧🇷 `vault.patients` sobre o mock."""
    return Patients(*_engine(url, "patients", PatientRecord, PatientSummary, storage))


def exams_for(url: str, storage: Storage) -> Exams:
    """🇺🇸 `vault.exams` over the mock server. 🇧🇷 `vault.exams` sobre o mock."""
    return Exams(*_engine(url, "exams", ExamRecord, ExamSummary, storage))


# -- interactions --------------------------------------------------------------


def workspace_route(suffix: str) -> Any:
    """🇺🇸 `/workspaces/{ws}{suffix}` with no other id in it. 🇧🇷 `/workspaces/{ws}{suffix}` sem outro id."""
    return path(f"{BASE}{suffix}", pattern=rf"{WS_PATTERN}{suffix}$", expression=f"{WS_EXPR}{suffix}")


def record_path(resource: str, suffix: str = "", *, param: str = "document_id") -> Any:
    """🇺🇸 `/{resource}/{id}{suffix}`; `param` is the provider-state value that holds the id.

    🇧🇷 `/{resource}/{id}{suffix}`; `param` é o valor do provider state que tem o id.
    """
    record = PATIENT_ID if resource == "patients" else EXAM_ID
    return path(
        f"{BASE}/{resource}/{record}{suffix}",
        pattern=rf"{WS_PATTERN}/{resource}/[^/]+{suffix}$",
        expression=f"{WS_EXPR}/{resource}/${{{param}}}{suffix}",
    )


def declare_index(
    pact: Pact,
    resource: str,
    *,
    state: tuple[str, dict[str, object]],
    description: str,
    document: dict[str, object],
    param: str = "document_id",
) -> None:
    """🇺🇸 `GET /{resource}/{id}/index`: the index alone, no signed URL. 🇧🇷 `GET …/index`: só o índice, sem URL."""
    (
        pact.upon_receiving(description)
        .given(*state)
        .with_request("GET", record_path(resource, "/index", param=param))
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body(ok({"document": document}), content_type="application/json")
    )


def declare_reserve(
    pact: Pact,
    resource: str,
    *,
    state: tuple[str, dict[str, object]],
    description: str,
    body: dict[str, object],
) -> None:
    """🇺🇸 `POST /{resource}/reserve`: the context of a record that does not exist yet.

    🇧🇷 `POST /{resource}/reserve`: o contexto de um registro que ainda não existe.
    """
    (
        pact.upon_receiving(description)
        .given(*state)
        .with_request("POST", workspace_route(f"/{resource}/reserve"))
        .with_headers(signed_headers(body=True))
        .with_body(body, content_type="application/json")
        .will_respond_with(200)
        .with_body(ok({"security_context": context(RECORD_CONTEXT)}), content_type="application/json")
    )


def created_context() -> dict[str, object]:
    """🇺🇸 The context a creation echoes back; the vault recomputes and refuses another. 🇧🇷 O contexto ecoado."""
    return {"value": from_state(RECORD_CONTEXT, "security_context_value"), "kid": literal("v1")}


def committed_state(name: str, *, exam: bool = False) -> tuple[str, dict[str, object]]:
    """🇺🇸 A state about one record with a version. 🇧🇷 Um state sobre um registro com uma versão."""
    extra = {"document_id": EXAM_ID, "patient_id": PATIENT_ID} if exam else {"document_id": PATIENT_ID}
    return workspace_state(name, version_id=VERSION_1, security_group_id=SECURITY_GROUP_ID, **extra)


def open_answer(document: dict[str, object]) -> dict[str, Any]:
    """🇺🇸 The index plus the latest version, its context and its signed `GET`. 🇧🇷 O índice mais a versão corrente."""
    return ok(
        {
            "document": document,
            "version": {"version_id": match.str(VERSION_1)},
            "security_context": context(CONTEXT),
            "download": {"url": match.regex(DOWNLOAD_URL, regex=HTTPS_URL)},
        }
    )


def declare_open_patient(pact: Pact, *, state: str, description: str, document: dict[str, object]) -> None:
    """🇺🇸 `GET .../patients/{id}?stream=data` under `state`, answering the index plus the latest version.

    🇧🇷 `GET .../patients/{id}?stream=data` sob `state`, respondendo o índice mais a versão corrente.
    """
    (
        pact.upon_receiving(description)
        .given(*committed_state(state))
        .with_request("GET", record_path("patients"))
        .with_query_parameter("stream", "data")
        .with_headers(signed_headers(query=True))
        .will_respond_with(200)
        .with_body(open_answer(document), content_type="application/json")
    )


def declare_commit(
    pact: Pact, resource: str, *, version_id: str, description: str, document: dict[str, object]
) -> None:
    """🇺🇸 `POST .../versions/{version_id}/commit` — with `/streams/data` on patients only.

    🇧🇷 `POST .../versions/{version_id}/commit` — com `/streams/data` só em pacientes.
    """
    patients = resource == "patients"
    record, segment = (PATIENT_ID, "/streams/data") if patients else (EXAM_ID, "")
    state = f"{'a patient' if patients else 'an exam'} has an uploaded version waiting to be committed"
    name, params = workspace_state(
        state, document_id=record, version_id=version_id, security_group_id=SECURITY_GROUP_ID
    )
    request_path = path(
        f"{BASE}/{resource}/{record}{segment}/versions/{version_id}/commit",
        pattern=rf"{WS_PATTERN}/{resource}/[^/]+{segment}/versions/[^/]+/commit$",
        expression=f"{WS_EXPR}/{resource}/${{document_id}}{segment}/versions/${{version_id}}/commit",
    )
    (
        pact.upon_receiving(description)
        .given(name, params)
        .with_request("POST", request_path)
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body(ok({"document": document}), content_type="application/json")
    )
