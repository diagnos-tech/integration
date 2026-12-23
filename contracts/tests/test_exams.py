"""🇺🇸 Versioned exams (`docs/PROTOCOL.md §8`): no stream segment, sealed under the patient's key, the report opened.

Same composition as `test_patients.py` (shared ground in `_documents.py`);
an exam differs in its routes and in whose key wraps its own: opening or
creating one reads the patient's index first, for the key and the group.

🇧🇷 Exames versionados (`docs/PROTOCOL.md §8`): sem segmento de stream, selados sob a chave do paciente, o laudo aberto.

A mesma composição de `test_patients.py` (base comum em `_documents.py`); um
exame muda nas rotas e em de quem é a chave que embrulha a dele: abrir ou criar
um lê antes o índice do paciente, pela chave e pelo grupo.
"""

from __future__ import annotations

from _trust import WORKSPACE_ID
from pact import Pact, match

from _crypto import Place, fixed_bytes, seal_json
from _documents import (
    DOWNLOAD_URL,
    EXAM_ID,
    EXAM_KEY,
    PATIENT_ID,
    RECORD_CONTEXT,
    SCAN,
    SCAN_SUMMARY,
    VERSION_1,
    WRAPPED_EXAM_KEY,
    Storage,
    committed_state,
    created_context,
    declare_commit,
    declare_index,
    declare_reserve,
    exam_index,
    exams_for,
    open_answer,
    patient_index,
    record_path,
    reservation_body,
    sealed_length,
    sealed_version,
    summary_payload,
    workspace_route,
)
from _wire import (
    SECURITY_GROUP_ID,
    declare_clock,
    envelope,
    from_state,
    literal,
    ok,
    signed_headers,
    workspace_state,
)

COMMITTED = "an exam has one committed version"


def test_create_exam_goes_to_its_patients_group_under_the_patients_key(pact: Pact) -> None:
    """🇺🇸 The patient's index → the context of a new id → the exam's keys, no `/streams/…` → `PUT` → commit.

    🇧🇷 O índice do paciente → o contexto de um id novo → as chaves do exame, sem `/streams/…` → `PUT` → commit.
    """
    size = sealed_length(SCAN)
    media_ids = (WORKSPACE_ID, EXAM_ID)
    media_place = Place("media-output-key-wrap", media_ids, (*media_ids, RECORD_CONTEXT))
    media_key = seal_json(EXAM_KEY, media_place, fixed_bytes("exam/media-key"), label="exam/wrapped-media-key")
    state = workspace_state(
        "a patient can receive a new exam",
        patient_id=PATIENT_ID,
        exam_id=EXAM_ID,
        security_group_id=SECURITY_GROUP_ID,
        security_context_value=RECORD_CONTEXT,
    )
    declare_clock(pact)
    declare_index(
        pact,
        "patients",
        state=state,
        description="an SDK process reads the patient of a new exam",
        document=patient_index(),
        param="patient_id",
    )
    ids: dict[str, object] = {
        "patient_id": from_state(PATIENT_ID, "patient_id"),
        "exam_id": from_state(EXAM_ID, "exam_id"),
    }
    description = "an SDK process reserves the context of a new exam"
    declare_reserve(pact, "exams", state=state, description=description, body=ids)
    (
        pact.upon_receiving("an SDK process creates an exam and reserves its first version")
        .given(*state)
        .with_request("POST", workspace_route("/exams"))
        .with_headers(signed_headers(body=True))
        .with_body(
            {
                **ids,
                "security_group_id": from_state(SECURITY_GROUP_ID, "security_group_id"),
                "security_context": created_context(),
                "wrapped_document_key": envelope(WRAPPED_EXAM_KEY),
                "wrapped_media_output_key": envelope(media_key),
                "encrypted_summary": envelope(summary_payload("exams", SCAN_SUMMARY)),
                "content_length": match.int(size),
                "stream": literal("data"),
            },
            content_type="application/json",
        )
        .will_respond_with(201)
        .with_body(ok(reservation_body(VERSION_1, size)), content_type="application/json")
    )
    description = "an SDK process commits the first version of an exam"
    declare_commit(pact, "exams", version_id=VERSION_1, description=description, document=exam_index())
    storage = Storage()

    with pact.serve() as server:
        exam = exams_for(str(server.url), storage).create(SCAN, patient_id=PATIENT_ID)

    assert (exam.id, exam.patient_id, exam.security_group_id) == (EXAM_ID, PATIENT_ID, SECURITY_GROUP_ID)
    assert len(storage.puts[0].content) == size


def test_open_exam_decrypts_the_report(pact: Pact) -> None:
    """🇺🇸 `GET .../exams/{id}` without a stream query; the report opens under group → patient → exam.

    🇧🇷 `GET .../exams/{id}` sem query de fluxo; o laudo abre sob grupo → paciente → exame.
    """
    state = committed_state(COMMITTED, exam=True)
    declare_clock(pact)
    (
        pact.upon_receiving("an SDK process opens the latest version of an exam")
        .given(*state)
        .with_request("GET", record_path("exams"))
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body(open_answer(exam_index()), content_type="application/json")
    )
    declare_index(
        pact,
        "patients",
        state=state,
        description="an SDK process reads the patient of an exam it opens",
        document=patient_index(),
        param="patient_id",
    )
    storage = Storage({DOWNLOAD_URL: sealed_version("exams", SCAN)})

    with pact.serve() as server:
        exam = exams_for(str(server.url), storage).get(EXAM_ID)

    assert exam.record == SCAN
    assert exam.summary == SCAN_SUMMARY
    assert exam.patient_id == PATIENT_ID


def test_list_exams_reads_each_patient_once(pact: Pact) -> None:
    """🇺🇸 One page of exams; the patient's index opens every summary of theirs.

    🇧🇷 Uma página de exames; o índice do paciente abre todo resumo dele.
    """
    state = committed_state(COMMITTED, exam=True)
    declare_clock(pact)
    (
        pact.upon_receiving("an SDK process lists the exams of a workspace")
        .given(*state)
        .with_request("GET", workspace_route("/exams"))
        .with_query_parameter("limit", "50")
        .with_headers(signed_headers(query=True))
        .will_respond_with(200)
        .with_body(ok({"items": match.each_like(exam_index()), "next_cursor": None}), content_type="application/json")
    )
    declare_index(
        pact,
        "patients",
        state=state,
        description="an SDK process reads the patient of the exams it lists",
        document=patient_index(),
        param="patient_id",
    )

    with pact.serve() as server:
        rows = list(exams_for(str(server.url), Storage()).iter_all())

    assert [(row.id, row.summary) for row in rows] == [(EXAM_ID, SCAN_SUMMARY)]
