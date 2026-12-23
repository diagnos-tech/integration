"""🇺🇸 Files and folders (`docs/PROTOCOL.md §9`): what the SDK asks of `/nodes`, and reads back.

Each test drives the SDK's real `Drives` against the Pact mock: reserve a
file of a group and one of an exam → `PUT` → confirm, open a ready file and
download it, list a folder, create one. What the SDK opens — a file's wrapped
key, its sealed name, its segments, the SSE-C headers storage demands — is
produced here by an independent implementation (`_crypto.py`), and what it
uploads is opened by the same one. Large files are in `test_multipart.py`.

🇧🇷 Arquivos e pastas (`docs/PROTOCOL.md §9`): o que o SDK pede a `/nodes`, e o que lê de volta.

Cada teste conduz os `Drives` de verdade do SDK contra o mock do Pact:
reservar um arquivo de um grupo e um de um exame → `PUT` → confirmar, abrir um
arquivo pronto e baixá-lo, listar uma pasta, criar uma. O que o SDK abre — a
chave embrulhada de um arquivo, o nome selado, os segmentos, os headers de
SSE-C que o armazenamento exige — é produzido aqui por uma implementação
independente (`_crypto.py`), e o que ele sobe é aberto pela mesma. Arquivos
grandes estão em `test_multipart.py`.
"""

from __future__ import annotations

import pytest
from _nodes import (
    CONTEXT,
    DOWNLOAD_URL,
    FILE_NAME,
    FOLDER_ID,
    NODE_ID,
    PLAINTEXT,
    SEALED_SIZE,
    SESSION_HOLDS_KEY,
    UPLOAD_URL,
    Owned,
    Storage,
    declare_reserve,
    drives,
    node_path,
    nodes_path,
    pin_node_id,
    post,
    signed_put,
)
from pact import Pact, match

from _crypto import open_segment, seal_file
from _documents import EXAM_ID, PATIENT_ID, declare_index, exam_index, patient_index
from _wire import (
    HTTPS_URL,
    SECURITY_GROUP_ID,
    context,
    declare_clock,
    from_state,
    literal,
    ok,
    signed_headers,
    workspace_state,
)

FILE = Owned(NODE_ID)
EXAM_FILE = Owned(NODE_ID, by_patient=True)
FOLDER = Owned(FOLDER_ID)


def _confirm(pact: Pact, node: Owned, *, state: str, description: str, **params: object) -> None:
    """🇺🇸 `POST /nodes/uploads/complete` for one node. 🇧🇷 `POST /nodes/uploads/complete` de um nó."""
    post(
        pact,
        nodes_path("/uploads/complete"),
        state=workspace_state(state, security_group_id=SECURITY_GROUP_ID, node_id=NODE_ID, **params),
        description=description,
        body={"node_ids": [from_state(NODE_ID, "node_id")]},
        answer=ok({"ready": match.each_like(node.ready()), "missing": [], "rejected": []}),
    )


# -- upload --------------------------------------------------------------------


def test_upload_reserves_puts_and_confirms_a_groups_file(pact: Pact, monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 The context of a new id → sealed name, wrapped key, exact size → signed `PUT` with SSE-C → confirm.

    🇧🇷 O contexto de um id novo → nome selado, chave embrulhada, tamanho exato → `PUT` com SSE-C → confirmar.
    """
    state = workspace_state(SESSION_HOLDS_KEY, security_group_id=SECURITY_GROUP_ID, node_id=NODE_ID)
    declare_clock(pact)
    declare_reserve(pact, FILE, state=state, description="an SDK process reserves the context of a new file")
    plan = FILE.staged(kind=literal("file"), mode=literal("single"), upload=signed_put(SEALED_SIZE))
    post(
        pact,
        nodes_path("/uploads"),
        state=state,
        description="an SDK process reserves the upload of one file",
        body={
            "security_group_id": from_state(SECURITY_GROUP_ID, "security_group_id"),
            "files": [FILE.entry(size=match.int(SEALED_SIZE))],
        },
        answer=ok({"items": [plan]}),
        status=201,
    )
    description = "an SDK process confirms the file it uploaded"
    _confirm(pact, FILE, state="a file was uploaded and awaits confirmation", description=description)
    storage = Storage(FILE)
    pin_node_id(monkeypatch, NODE_ID)

    with pact.serve() as server:
        node = drives(str(server.url), storage).drive(SECURITY_GROUP_ID).upload(PLAINTEXT, name=FILE_NAME)

    (put,) = storage.puts
    assert str(put.url) == UPLOAD_URL
    assert put.headers["content-length"] == str(SEALED_SIZE)
    assert open_segment(*FILE.stream(), put.content) == PLAINTEXT
    assert (node.node_id, node.status, node.patient_id) == (NODE_ID, "ready", None)


def test_a_file_of_an_exam_lives_under_its_patients_key(pact: Pact, monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 The exam's index names the patient, the patient's gives the key; the reservation says what the file is.

    🇧🇷 O índice do exame nomeia o paciente, o do paciente dá a chave; a reserva diz o que o arquivo é.
    """
    state = workspace_state(
        "an exam can receive a file",
        exam_id=EXAM_ID,
        patient_id=PATIENT_ID,
        security_group_id=SECURITY_GROUP_ID,
        node_id=NODE_ID,
    )
    declare_clock(pact)
    description = "an SDK process reads which patient an exam belongs to"
    declare_index(pact, "exams", state=state, description=description, document=exam_index(), param="exam_id")
    description = "an SDK process reads the patient whose key wraps a file"
    declare_index(pact, "patients", state=state, description=description, document=patient_index(), param="patient_id")
    declare_reserve(
        pact, EXAM_FILE, state=state, description="an SDK process reserves the context of a file of an exam"
    )
    plan = EXAM_FILE.staged(kind=literal("file"), mode=literal("single"), upload=signed_put(SEALED_SIZE))
    kinds = {"file_kind": literal("dicom"), "media_kind": literal("dicom")}
    post(
        pact,
        nodes_path("/uploads"),
        state=state,
        description="an SDK process reserves the upload of a file of an exam",
        body={
            "security_group_id": from_state(SECURITY_GROUP_ID, "security_group_id"),
            "patient_id": from_state(PATIENT_ID, "patient_id"),
            "exam_id": from_state(EXAM_ID, "exam_id"),
            "files": [EXAM_FILE.entry(size=match.int(SEALED_SIZE), **kinds)],
        },
        answer=ok({"items": [plan]}),
        status=201,
    )
    _confirm(
        pact,
        EXAM_FILE,
        state="a file of an exam was uploaded and awaits confirmation",
        description="an SDK process confirms the file of an exam it uploaded",
        patient_id=PATIENT_ID,
    )
    storage = Storage(EXAM_FILE)
    pin_node_id(monkeypatch, NODE_ID)

    with pact.serve() as server:
        drive = drives(str(server.url), storage).drive(SECURITY_GROUP_ID)
        node = drive.upload(PLAINTEXT, name=FILE_NAME, exam_id=EXAM_ID)

    assert open_segment(*EXAM_FILE.stream(), storage.puts[0].content) == PLAINTEXT
    assert (node.node_id, node.patient_id, node.key_generation) == (NODE_ID, PATIENT_ID, None)


def test_create_folder_reserves_a_folder_node(pact: Pact, monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 A folder is an entry of `kind: folder`, no size: ready at once, nothing to upload.

    🇧🇷 Uma pasta é uma entrada `kind: folder`, sem tamanho: pronta na hora, nada a subir.
    """
    state = workspace_state(SESSION_HOLDS_KEY, security_group_id=SECURITY_GROUP_ID, node_id=FOLDER_ID)
    declare_clock(pact)
    declare_reserve(pact, FOLDER, state=state, description="an SDK process reserves the context of a new folder")
    post(
        pact,
        nodes_path("/uploads"),
        state=state,
        description="an SDK process creates a folder",
        body={
            "security_group_id": from_state(SECURITY_GROUP_ID, "security_group_id"),
            "files": [FOLDER.entry(kind=literal("folder"))],
        },
        answer=ok({"items": [FOLDER.staged(kind=literal("folder"))]}),
        status=201,
    )
    pin_node_id(monkeypatch, FOLDER_ID)

    with pact.serve() as server:
        folder_id = drives(str(server.url), Storage(FOLDER)).drive(SECURITY_GROUP_ID).create_folder("Tomografias")

    assert folder_id == FOLDER_ID


# -- reading -------------------------------------------------------------------


def _folder_state() -> tuple[str, dict[str, object]]:
    """🇺🇸 One folder with one ready file. 🇧🇷 Uma pasta com um arquivo pronto."""
    return workspace_state(
        "a folder holds one ready file", security_group_id=SECURITY_GROUP_ID, parent_id=FOLDER_ID, node_id=NODE_ID
    )


def test_download_opens_what_the_web_app_sealed(pact: Pact) -> None:
    """🇺🇸 The node → its key (group key) → stream key and storage key → the bytes.

    🇧🇷 O nó → a chave dele (chave do grupo) → chave do stream e do armazenamento → os bytes.
    """
    declare_clock(pact)
    (
        pact.upon_receiving("an SDK process reads a ready file and its download URL")
        .given(*_folder_state())
        .with_request("GET", node_path(NODE_ID))
        .with_headers(signed_headers())
        .will_respond_with(200)
        .with_body(
            ok(
                {
                    "node": FILE.ready(),
                    "security_context": context(CONTEXT),
                    "download": {"url": match.regex(DOWNLOAD_URL, regex=HTTPS_URL)},
                }
            ),
            content_type="application/json",
        )
    )
    storage = Storage(FILE, body=seal_file(*FILE.stream(), PLAINTEXT))

    with pact.serve() as server:
        content = drives(str(server.url), storage).download(NODE_ID)

    assert content == PLAINTEXT


def test_list_a_folder_decrypts_each_name(pact: Pact) -> None:
    """🇺🇸 `GET /nodes?security_group_id=…&parent_id=…&limit=50` → one page; every name opens with the group key.

    Scoped to one folder, as a file browser lists: a group's root may hold
    folders and files other interactions left there, and every row must
    match the one shape this interaction pins.

    🇧🇷 `GET /nodes?security_group_id=…&parent_id=…&limit=50` → uma página; todo nome abre com a chave do grupo.

    Restrito a uma pasta, como um navegador de arquivos lista: a raiz de um
    grupo pode ter pastas e arquivos que outras interações deixaram, e toda
    linha precisa bater com a única forma que esta interação trava.
    """
    declare_clock(pact)
    (
        pact.upon_receiving("an SDK process lists the files of a folder")
        .given(*_folder_state())
        .with_request("GET", nodes_path())
        .with_query_parameter("security_group_id", from_state(SECURITY_GROUP_ID, "security_group_id"))
        .with_query_parameter("parent_id", from_state(FOLDER_ID, "parent_id"))
        .with_query_parameter("limit", "50")
        .with_headers(signed_headers(query=True))
        .will_respond_with(200)
        .with_body(ok({"items": match.each_like(FILE.ready()), "next_cursor": None}), content_type="application/json")
    )

    with pact.serve() as server:
        vault_drives = drives(str(server.url), Storage(FILE))
        page = vault_drives.list(security_group=SECURITY_GROUP_ID, parent_id=FOLDER_ID)
        names = [vault_drives.name_of(node) for node in page.items]

    assert names == [FILE_NAME]
    assert page.next_cursor is None
