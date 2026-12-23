"""🇺🇸 Versioned patients (`docs/PROTOCOL.md §8`): what the SDK asks of `/patients`, and reads back.

Each test drives the SDK's real `Patients` against the Pact mock:
reserve → create → `PUT` → commit, open the latest version, prefer a newer
draft, reserve the next version under a conflict guard, flip a flag without
a new version, list, and back off on a pending version. The objects the SDK
downloads are sealed here by an independent implementation (`_crypto.py`),
in the places the vault's derivation table fixes, and what it uploads is
opened by the same one — so a green run is also proof that the SDK and the
web app read each other.

Object storage (the presigned `PUT`/`GET`) is not the vault's API and not
part of the contract: `make_transport(storage=...)` stubs it in memory.

🇧🇷 Pacientes versionados (`docs/PROTOCOL.md §8`): o que o SDK pede a `/patients`, e o que lê de volta.

Cada teste conduz os `Patients` de verdade do SDK contra o mock do Pact:
reservar → criar → `PUT` → confirmar, abrir a versão corrente, preferir um
rascunho mais novo, reservar a próxima versão sob trava de conflito, trocar
uma flag sem versão nova, listar, e recuar diante de uma versão pendente. Os
objetos que o SDK baixa são selados aqui por uma implementação independente
(`_crypto.py`), nos lugares que a tabela de derivação do cofre fixa, e o que
ele sobe é aberto pela mesma — então uma rodada verde também prova que o SDK
e o app web leem um ao outro.

O armazenamento de objetos (o `PUT`/`GET` pré-assinado) não é a API do cofre
nem parte do contrato: `make_transport(storage=...)` o substitui em memória.
"""

from __future__ import annotations

import pytest
from _trust import WORKSPACE_ID
from pact import Pact, match

from diagnos import ConflictError, PatientSummary

from _crypto import derive, open_body, seal_body, sse_c_headers
from _documents import (
    DOWNLOAD_URL,
    DRAFT_AT,
    DRAFT_CONTEXT,
    DRAFT_PLACE,
    DRAFT_URL,
    MARIA,
    MARIA_DRAFT,
    MARIA_SUMMARY,
    PATIENT_ID,
    PATIENT_KEY,
    RECORD_CONTEXT,
    UPLOAD_URL,
    VERSION_1,
    VERSION_2,
    WRAPPED_PATIENT_KEY,
    Storage,
    committed_state,
    created_context,
    declare_commit,
    declare_index,
    declare_open_patient,
    declare_reserve,
    index_body,
    patient_index,
    patients_for,
    plaintext,
    record_path,
    reservation_body,
    sealed_length,
    sealed_version,
    storage_headers,
    stream_body,
    summary_payload,
    version_place,
    workspace_route,
)
from _wire import (
    ACCOUNT_ID,
    HTTPS_URL,
    SECURITY_GROUP_ID,
    context,
    declare_clock,
    envelope,
    failure,
    from_state,
    instant,
    literal,
    ok,
    signed_headers,
    workspace_state,
)

COMMITTED = "a patient has one committed version"


def test_create_patient_reserves_uploads_and_commits_the_first_version(pact: Pact) -> None:
    """🇺🇸 The context of a new id → its key wrapped for the group, the size, the sealed summary → `PUT` → commit.

    🇧🇷 O contexto de um id novo → a chave embrulhada para o grupo, o tamanho, o resumo selado → `PUT` → commit.
    """
    size = sealed_length(MARIA)
    state = workspace_state(
        "the SDK session holds the key of a security group",
        security_group_id=SECURITY_GROUP_ID,
        patient_id=PATIENT_ID,
        security_context_value=RECORD_CONTEXT,
    )
    declare_clock(pact)
    ids: dict[str, object] = {
        "security_group_id": from_state(SECURITY_GROUP_ID, "security_group_id"),
        "patient_id": from_state(PATIENT_ID, "patient_id"),
    }
    description = "an SDK process reserves the context of a new patient"
    declare_reserve(pact, "patients", state=state, description=description, body=ids)
    (
        pact.upon_receiving("an SDK process creates a patient and reserves its first version")
        .given(*state)
        .with_request("POST", workspace_route("/patients"))
        .with_headers(signed_headers(body=True))
        .with_body(
            {
                **ids,
                "security_context": created_context(),
                "wrapped_patient_key": envelope(WRAPPED_PATIENT_KEY),
                "key_generation": match.int(1),
                "encrypted_summary": envelope(summary_payload("patients", MARIA_SUMMARY)),
                "content_length": match.int(size),
                "stream": literal("data"),
            },
            content_type="application/json",
        )
        .will_respond_with(201)
        .with_body(ok(reservation_body(VERSION_1, size)), content_type="application/json")
    )
    description = "an SDK process commits the first version of a patient"
    declare_commit(pact, "patients", version_id=VERSION_1, description=description, document=patient_index())
    storage = Storage()

    with pact.serve() as server:
        patient = patients_for(str(server.url), storage).create(
            MARIA, security_group=SECURITY_GROUP_ID, tags=["diabetes"]
        )

    (put,) = storage.puts
    assert str(put.url) == UPLOAD_URL
    assert len(put.content) == size
    assert put.headers["if-none-match"] == "*"
    assert put.headers["x-amz-server-side-encryption-customer-algorithm"] == "AES256"
    assert patient.id == PATIENT_ID
    assert patient.version_id == VERSION_1
    assert patient.tags == ["diabetes"]


def test_open_patient_decrypts_what_the_web_app_sealed(pact: Pact) -> None:
    """🇺🇸 Index → the patient's key (group key) → the version (id, context) → the record; the summary opens too.

    🇧🇷 Índice → a chave do paciente (chave do grupo) → a versão (id, contexto) → o registro; o resumo abre também.
    """
    declare_clock(pact)
    declare_open_patient(
        pact,
        state=COMMITTED,
        description="an SDK process opens the latest version of a patient",
        document=patient_index(),
    )
    storage = Storage({DOWNLOAD_URL: sealed_version("patients", MARIA)})

    with pact.serve() as server:
        patient = patients_for(str(server.url), storage).get(PATIENT_ID)

    assert patient.record == MARIA
    assert patient.version_id == VERSION_1
    assert patient.from_draft is False
    assert patient.summary == MARIA_SUMMARY


def test_open_patient_prefers_a_newer_draft(pact: Pact) -> None:
    """🇺🇸 A draft newer than the latest version wins, as in the web app: `GET .../draft`, then its object.

    🇧🇷 Um rascunho mais novo que a versão corrente vence, como no app web: `GET .../draft`, depois o objeto.
    """
    draft_body = seal_body(PATIENT_KEY, DRAFT_PLACE, plaintext(MARIA_DRAFT), label="patient/draft")
    draft_key = derive(PATIENT_KEY, "record-sse-c", WORKSPACE_ID, PATIENT_ID, "data", "draft")
    state = "a patient has a draft newer than its latest version"
    declare_clock(pact)
    declare_open_patient(
        pact,
        state=state,
        description="an SDK process opens a patient whose draft is newer than its latest version",
        document=patient_index(
            draft={
                "revision": match.int(1),
                "size_bytes": match.int(len(draft_body)),
                "updated_at": instant(DRAFT_AT),
                "updated_by": match.str(ACCOUNT_ID),
            }
        ),
    )
    (
        pact.upon_receiving("an SDK process resolves the draft head of a patient's data stream")
        .given(*committed_state(state))
        .with_request("GET", record_path("patients", "/streams/data/draft"))
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body(
            ok(
                {
                    "download": {"url": match.regex(DRAFT_URL, regex=HTTPS_URL)},
                    "security_context": context(DRAFT_CONTEXT),
                    "draft_revision": match.int(1),
                }
            ),
            content_type="application/json",
        )
    )
    storage = Storage({DRAFT_URL: (sse_c_headers(draft_key), draft_body)})

    with pact.serve() as server:
        patient = patients_for(str(server.url), storage).get(PATIENT_ID)

    assert patient.record == MARIA_DRAFT
    assert patient.from_draft is True
    assert patient.draft_rev == 1


def test_update_patient_reserves_the_next_version_under_the_conflict_guard(pact: Pact) -> None:
    """🇺🇸 Read the index → reserve with `expected_latest_version_id` and a new summary → `PUT` → commit.

    🇧🇷 Ler o índice → reservar com `expected_latest_version_id` e resumo novo → `PUT` → commit.
    """
    renamed = MARIA.model_copy(update={"display_name": "Maria S."})
    size = sealed_length(renamed)
    declare_clock(pact)
    declare_index(
        pact,
        "patients",
        state=committed_state(COMMITTED),
        description="an SDK process reads the index of a patient",
        document=patient_index(),
    )
    summary = summary_payload("patients", PatientSummary.of(renamed, ["diabetes"]))
    (
        pact.upon_receiving("an SDK process reserves the next version of a patient's data stream")
        .given(*committed_state(COMMITTED))
        .with_request("POST", record_path("patients", "/streams/data/versions"))
        .with_headers(signed_headers(body=True))
        .with_body(
            {
                "content_length": match.int(size),
                "encrypted_summary": envelope(summary),
                "expected_latest_version_id": from_state(VERSION_1, "version_id"),
            },
            content_type="application/json",
        )
        .will_respond_with(201)
        .with_body(ok({"staged": literal(True), **reservation_body(VERSION_2, size)}), content_type="application/json")
    )
    description = "an SDK process commits the next version of a patient"
    declare_commit(pact, "patients", version_id=VERSION_2, description=description, document=patient_index())
    storage = Storage()

    with pact.serve() as server:
        patient = patients_for(str(server.url), storage).update(
            PATIENT_ID, renamed, expected_latest_version_id=VERSION_1
        )

    (put,) = storage.puts
    assert len(put.content) == size
    assert all(put.headers[name] == value for name, value in storage_headers("patients", VERSION_2).items())
    assert open_body(PATIENT_KEY, version_place("patients", VERSION_2), put.content) == plaintext(renamed)
    assert patient.version_id == VERSION_2
    assert patient.tags == ["diabetes"]


def test_archive_patient_is_a_patch_only_reservation(pact: Pact) -> None:
    """🇺🇸 Only the flag travels: no `content_length`, no upload, no commit.

    🇧🇷 Só a flag viaja: sem `content_length`, sem upload, sem commit.
    """
    stream = stream_body(size=sealed_length(MARIA))
    archived = index_body("patients", summary=MARIA_SUMMARY, stream=stream, is_archived=True)
    declare_clock(pact)
    (
        pact.upon_receiving("an SDK process archives a patient without a new version")
        .given(*committed_state(COMMITTED))
        .with_request("POST", record_path("patients", "/streams/data/versions"))
        .with_headers(signed_headers(body=True))
        .with_body({"is_archived": literal(True)}, content_type="application/json")
        .will_respond_with(200)
        .with_body(ok({"document": archived}), content_type="application/json")
    )
    storage = Storage()

    with pact.serve() as server:
        index = patients_for(str(server.url), storage).archive(PATIENT_ID)

    assert index.is_archived is True
    assert storage.puts == []


def test_list_patients_opens_each_summary_without_downloading(pact: Pact) -> None:
    """🇺🇸 One page; each row's `encrypted_summary` opens under its patient's key; `next_cursor: null` ends the walk.

    🇧🇷 Uma página; o `encrypted_summary` de cada linha abre sob a chave do paciente; `next_cursor: null` encerra.
    """
    declare_clock(pact)
    (
        pact.upon_receiving("an SDK process lists the patients of a workspace")
        .given(*committed_state(COMMITTED))
        .with_request("GET", workspace_route("/patients"))
        .with_query_parameter("limit", "50")
        .with_headers(signed_headers(query=True))
        .will_respond_with(200)
        .with_body(
            ok({"items": match.each_like(patient_index()), "next_cursor": None}), content_type="application/json"
        )
    )

    with pact.serve() as server:
        rows = list(patients_for(str(server.url), Storage()).iter_all())

    assert [row.id for row in rows] == [PATIENT_ID]
    assert rows[0].summary == MARIA_SUMMARY


def test_reserving_while_another_version_is_pending_backs_off_then_raises(pact: Pact) -> None:
    """🇺🇸 `409 DocumentVersionPending` is retried briefly, like the web app, then surfaced as `ConflictError`.

    🇧🇷 `409 DocumentVersionPending` é retentado por pouco tempo, como no app web, depois vira `ConflictError`.
    """
    state = committed_state("a patient has a committed version and another one pending")
    declare_clock(pact)
    declare_index(
        pact,
        "patients",
        state=state,
        description="an SDK process reads the index of a patient that has a version pending",
        document=patient_index(pending=VERSION_2),
    )
    (
        pact.upon_receiving("an SDK process tries to reserve a version while another is pending")
        .given(*state)
        .with_request("POST", record_path("patients", "/streams/data/versions"))
        .with_headers(signed_headers(body=True))
        .with_body(
            {
                "content_length": match.int(sealed_length(MARIA)),
                "encrypted_summary": envelope(summary_payload("patients", MARIA_SUMMARY)),
            },
            content_type="application/json",
        )
        .will_respond_with(409)
        .with_body(failure("DocumentVersionPending"), content_type="application/json")
    )

    with pact.serve() as server, pytest.raises(ConflictError) as raised:
        patients_for(str(server.url), Storage()).update(PATIENT_ID, MARIA)

    assert raised.value.code == "DocumentVersionPending"
