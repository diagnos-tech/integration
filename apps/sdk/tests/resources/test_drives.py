"""🇺🇸 `Drives`/`Drive` against the `/nodes` double: keys, single and multipart upload, SSE-C, folders, download.

Every assertion about bytes re-derives the keys independently (the node's
wrapped key, the stream key, the SSE-C sister) and opens what the double
stored — the same way the web app or the vault's processor would.

🇧🇷 `Drives`/`Drive` contra o duplo de `/nodes`: chaves, upload único e multipart, SSE-C, pastas, download.

Toda asserção sobre bytes rederiva as chaves de forma independente (a chave
embrulhada do nó, a do stream, a irmã de SSE-C) e abre o que o duplo
guardou — do mesmo jeito que o app web ou o processador do cofre fariam.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest

from diagnos.crypto import SecretBox, decrypt_object, labels, object_size, open_json, sse_c_headers, unwrap_key
from diagnos.crypto.segments import SEGMENT_BYTES
from diagnos.errors import ConflictError, CryptoError, InputError, NotFoundError, ProtocolError, VaultError
from diagnos.models import DriveNode
from diagnos.resources.drives import Drive, Drives, UploadSource
from diagnos.resources.drives._nodes import _transfer

from vault_double import WORKSPACE_ID, Harness, harness  # noqa: F401 — `harness` is a fixture

_NODES = f"/api/external/v1/workspaces/{WORKSPACE_ID}/nodes"


def _drives(h: Harness) -> Drives:
    """🇺🇸 `vault.drives` wired to `h`. 🇧🇷 `vault.drives` conectado a `h`."""
    return h.drives()


def _drive(h: Harness, group: str = "sg1") -> Drive:
    """🇺🇸 One group's drive. 🇧🇷 O drive de um grupo."""
    return _drives(h).drive(group)


def _file_key(h: Harness, node: DriveNode) -> SecretBox:
    """🇺🇸 A group node's key, unwrapped without the SDK's drive code. 🇧🇷 A chave do nó, aberta sem o código de drive."""
    group = node.security_group_id
    assert node.key_generation is not None
    place = labels.group_file_key(WORKSPACE_ID, group, node.node_id, node.key_generation, _context(h, node.node_id))
    return unwrap_key(h.keyring.group_key(group).key, place, node.wrapped_file_key)


def _exam(h: Harness, group: str = "sg1") -> tuple[str, str]:
    """🇺🇸 A fresh patient and an exam of theirs. 🇧🇷 Um paciente novo e um exame dele."""
    patient = h.patients().create({"legal_name": "Jane Doe", "display_name": "Jane"}, security_group=group)
    return patient.id, h.exams().create({"title": "CT"}, patient_id=patient.id).id


def _context(h: Harness, node_id: str) -> str:
    """🇺🇸 The `security_context` the double hands out for a node. 🇧🇷 O `security_context` que o duplo entrega."""
    return h.vault.security_context("nodes", node_id, node_id)["value"]


def _stage_bodies(h: Harness) -> list[dict[str, object]]:
    """🇺🇸 Every `POST /nodes/uploads` body, in order. 🇧🇷 Todo corpo de `POST /nodes/uploads`, em ordem."""
    return [
        json.loads(request.content)
        for request in h.vault.api_requests
        if request.method == "POST" and request.url.path == f"{_NODES}/uploads"
    ]


# -- single upload -----------------------------------------------------------


def test_single_upload_seals_a_per_node_key_the_web_app_can_open(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 Own key wrapped for the group, name and type under it, body in segments under the stream key.

    🇧🇷 Chave própria embrulhada para o grupo, nome e tipo sob ela, corpo em segmentos sob a chave do stream.
    """
    plaintext = b"DICM" * 100

    node = _drive(harness).upload(plaintext, name="IM-0001.dcm")

    assert (node.status, node.kind) == ("ready", "file")
    assert node.size == object_size(len(plaintext))
    key, context = _file_key(harness, node), _context(harness, node.node_id)
    sealed_name = open_json(key, labels.file_metadata(WORKSPACE_ID, node.node_id, context), node.encrypted_metadata)
    assert json.loads(sealed_name) == {"name": "IM-0001.dcm", "mime_type": "application/dicom"}
    stored = harness.vault._objects[harness.vault.node_url(node.node_id)]  # noqa: SLF001
    place = labels.file_content(WORKSPACE_ID, node.node_id, node.node_id, context)
    assert b"".join(decrypt_object(place.key(key), place.ad(), [stored], len(stored))) == plaintext


def test_single_put_carries_the_signed_size_and_the_sse_c_sister_key(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 `upload.headers` verbatim plus the SSE-C trio derived from the node's own key.

    🇧🇷 `upload.headers` como vieram mais o trio de SSE-C derivado da chave do próprio nó.
    """
    node = _drive(harness).upload(b"x" * 10, name="a.txt")

    put = harness.vault.put_requests[-1]
    expected = sse_c_headers(labels.file_sse_c(_file_key(harness, node), WORKSPACE_ID, node.node_id, node.node_id))
    assert put.headers["content-length"] == str(len(put.content))
    for name, value in expected.items():
        assert put.headers[name] == value


def test_an_exams_file_names_its_kind_and_lives_under_the_patients_key(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 The exam's patient goes along, `file_kind` says what it is, and no group generation is sent.

    🇧🇷 O paciente do exame vai junto, `file_kind` diz o que é, e nenhuma geração de grupo é mandada.
    """
    patient_id, exam_id = _exam(harness)
    drive = _drive(harness)
    pdf = drive.upload(b"abc", name="note.pdf", exam_id=exam_id)
    scan = drive.upload(b"DICM", name="IM-1.dcm", exam_id=exam_id)

    (body, dicom_body) = _stage_bodies(harness)
    (entry,) = body["files"]  # type: ignore[misc]
    (dicom_entry,) = dicom_body["files"]  # type: ignore[misc]
    assert (body["security_group_id"], body["patient_id"], body["exam_id"]) == ("sg1", patient_id, exam_id)
    assert set(entry) == {"node_id", "wrapped_file_key", "encrypted_metadata", "size", "file_kind"}
    assert entry["file_kind"] == "pdf"
    assert (dicom_entry["file_kind"], dicom_entry["media_kind"]) == ("dicom", "dicom")
    assert drive.download(pdf.node_id) == b"abc"
    assert drive.metadata_of(scan).exam_id == exam_id


def test_an_exam_refuses_a_file_it_cannot_hold(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 A type an exam does not take is refused here, before the vault hears of it.

    🇧🇷 Um tipo que um exame não aceita é recusado aqui, antes de o cofre saber dele.
    """
    _patient_id, exam_id = _exam(harness)

    with pytest.raises(InputError, match=r"notes\.txt"):
        _drive(harness).upload(b"abc", name="notes.txt", exam_id=exam_id)
    assert _stage_bodies(harness) == []


def test_a_file_must_match_the_group_and_patient_it_names(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 A patient of another group, or an exam of another patient, is an `InputError`.

    🇧🇷 Um paciente de outro grupo, ou um exame de outro paciente, é um `InputError`.
    """
    patient_id, _exam_id = _exam(harness)
    _other_patient, other_exam = _exam(harness)

    with pytest.raises(InputError, match="sg2"):
        _drive(harness, "sg2").upload(b"a", name="a.pdf", patient_id=patient_id)
    with pytest.raises(InputError, match=other_exam):
        _drive(harness).upload(b"a", name="a.pdf", patient_id=patient_id, exam_id=other_exam)


def test_a_patients_files_and_folders_share_the_patients_key(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 `patient_id` on both sides: a folder of the patient holds a file of the patient.

    🇧🇷 `patient_id` dos dois lados: uma pasta do paciente guarda um arquivo do paciente.
    """
    patient_id, _exam_id = _exam(harness)
    drive = _drive(harness)
    folder_id = drive.create_folder("Laudos", patient_id=patient_id)

    node = drive.upload(b"x", name="x.txt", patient_id=patient_id, parent_id=folder_id)

    assert (node.patient_id, node.key_generation) == (patient_id, None)
    assert drive.download(node.node_id) == b"x"
    with pytest.raises(VaultError):
        drive.upload(b"x", name="x.txt", parent_id=folder_id)


def test_download_round_trips_with_sse_c_on_the_get(harness: Harness, tmp_path: Path) -> None:  # noqa: F811
    """🇺🇸 `download` to bytes, to a path and to a file object; the `GET` presents the same SSE-C key.

    🇧🇷 `download` para bytes, para um path e para um arquivo; o `GET` apresenta a mesma chave de SSE-C.
    """
    drive = _drive(harness)
    node = drive.upload(b"conteudo do exame", name="report.pdf")
    target = tmp_path / "out.pdf"
    buffer = io.BytesIO()

    assert drive.download(node.node_id) == b"conteudo do exame"
    assert drive.download(node.node_id, target) is None
    assert drive.download(node.node_id, buffer) is None
    assert target.read_bytes() == buffer.getvalue() == b"conteudo do exame"
    assert harness.vault.get_requests[-1].headers["x-amz-server-side-encryption-customer-algorithm"] == "AES256"
    assert drive.name_of(drive.get(node.node_id)) == "report.pdf"


def test_upload_accepts_paths_and_streams_and_names_them(harness: Harness, tmp_path: Path) -> None:  # noqa: F811
    """🇺🇸 A path is named after its file; an open file after its `name`; anonymous bytes need `name=`.

    🇧🇷 Um path é nomeado pelo arquivo; um arquivo aberto pelo `name`; bytes anônimos precisam de `name=`.
    """
    path = tmp_path / "scan.png"
    path.write_bytes(b"\x89PNG....")
    drive = _drive(harness)

    with path.open("rb") as handle:
        nodes = drive.upload_many([path, UploadSource(handle), UploadSource(io.BytesIO(b"raw"), name="raw.zzz")])

    assert [drive.name_of(node) for node in nodes] == ["scan.png", "scan.png", "raw.zzz"]
    assert [drive.metadata_of(node).mime_type for node in nodes] == ["image/png", "image/png", ""]
    with pytest.raises(ValueError, match="name="):
        drive.upload(b"no name")


def test_upload_many_reserves_one_hundred_at_a_time_and_confirms_together(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 150 files → two reservations (100 + 50); results come back in input order.

    🇧🇷 150 arquivos → duas reservas (100 + 50); os resultados voltam na ordem de entrada.
    """
    drive = _drive(harness)
    sources = [UploadSource(f"file {i}".encode(), name=f"f{i:03d}.txt") for i in range(150)]

    nodes = drive.upload_many(sources)

    assert [len(body["files"]) for body in _stage_bodies(harness)] == [100, 50]  # type: ignore[arg-type]
    assert [drive.name_of(node) for node in nodes] == [f"f{i:03d}.txt" for i in range(150)]
    assert all(node.status == "ready" for node in nodes)


def test_a_put_that_never_landed_is_reported(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """🇺🇸 `missing` on confirmation raises `UploadIncomplete`. 🇧🇷 `missing` na confirmação lança `UploadIncomplete`."""
    real = harness.vault.handle_storage

    def drop(request: httpx.Request) -> httpx.Response:
        """🇺🇸 Answers a `PUT` with an `ETag` but never actually stores the bytes.

        🇧🇷 Responde um `PUT` com `ETag` mas nunca guarda os bytes de fato.
        """
        if request.method == "PUT":
            return httpx.Response(200, headers={"ETag": '"x"'})
        return real(request)

    monkeypatch.setattr(harness.vault, "handle_storage", drop)
    harness.transport._storage_client = httpx.Client(transport=httpx.MockTransport(harness.vault.handle_storage))  # noqa: SLF001

    with pytest.raises(ConflictError) as raised:
        _drive(harness).upload(b"lost", name="lost.txt")
    assert raised.value.code == "UploadIncomplete"


def test_a_signed_size_that_does_not_match_is_refused_before_the_put(
    harness: Harness,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🇺🇸 A reservation signed for another size is a `ProtocolError`, with nothing sent to storage.

    🇧🇷 Uma reserva assinada para outro tamanho é `ProtocolError`, sem nada mandado ao armazenamento.
    """
    real = harness.vault._signed_upload  # noqa: SLF001
    monkeypatch.setattr(harness.vault, "_signed_upload", lambda url, size, fixed=None: real(url, size + 1, fixed))

    with pytest.raises(ProtocolError):
        _drive(harness).upload(b"abc", name="a.txt")
    assert harness.vault.put_requests == []


# -- multipart -----------------------------------------------------------------


def _multipart_only(h: Harness) -> None:
    """🇺🇸 Makes every file multipart, whatever its size. 🇧🇷 Torna todo arquivo multipart, seja qual for o tamanho."""
    h.vault.single_threshold = 0


def test_multipart_sends_one_sealed_segment_per_part_and_the_body_opens(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 The SDK opens the upload at storage, registers it, and sends each segment with the SSE-C trio.

    🇧🇷 O SDK abre o upload no armazenamento, registra-o, e manda cada segmento com o trio de SSE-C.
    """
    _multipart_only(harness)
    plaintext = bytes(range(256)) * (SEGMENT_BYTES // 256) + b"tail"

    node = _drive(harness).upload(plaintext, name="video.mp4")

    assert node.status == "ready"
    assert node.size == object_size(len(plaintext))
    (opened,) = harness.vault.multipart_requests
    part_puts = [r for r in harness.vault.put_requests if "/parts/" in str(r.url)]
    assert len(part_puts) == 2
    trio = [name for name in opened.headers if name.startswith("x-amz-server-side-encryption-customer-")]
    assert len(trio) == 3
    assert all(put.headers[name] == opened.headers[name] for put in part_puts for name in trio)
    assert "not-a-secret" not in str(opened.headers)
    assert _drive(harness).download(node.node_id) == plaintext


def test_multipart_signs_parts_in_waves(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """🇺🇸 URLs are signed as the upload advances (here two at a time), never all at the start.

    🇧🇷 As URLs são assinadas conforme o upload avança (aqui duas por vez), nunca todas no começo.
    """
    _multipart_only(harness)
    monkeypatch.setattr(_transfer, "MAX_PARTS_PER_SIGN_REQUEST", 2)

    _drive(harness).upload(bytes(2 * SEGMENT_BYTES + 1), name="big.bin")

    assert harness.vault.signed_part_batches == [[1, 2], [3]]


def test_multipart_asks_for_the_permission_when_the_batch_did_not_bring_it(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 Without the inline permission, the SDK asks its own route. 🇧🇷 Sem a permissão na reserva, pede na rota."""
    _multipart_only(harness)
    harness.vault.inline_permission = False

    node = _drive(harness).upload(b"q" * 300, name="q.bin")

    paths = [f"{r.method} {r.url.path}" for r in harness.vault.api_requests]
    assert f"POST {_NODES}/{node.node_id}/multipart/credential" in paths
    assert node.status == "ready"


def test_a_plan_with_other_part_sizes_is_refused_before_any_byte(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 Parts must be whole segments. 🇧🇷 As partes precisam ser segmentos inteiros."""
    _multipart_only(harness)
    harness.vault.part_size = 64

    with pytest.raises(ProtocolError):
        _drive(harness).upload(b"q" * 300, name="q.bin")
    assert harness.vault.put_requests == harness.vault.multipart_requests == []


def test_a_failed_multipart_is_aborted(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 A part that fails aborts the upload, so the vault releases the reserved bytes, then re-raises.

    🇧🇷 Uma parte que falha aborta o upload, para o cofre liberar os bytes reservados, e relança.
    """
    _multipart_only(harness)
    real = harness.vault.handle_storage

    def fail_second_part(request: httpx.Request) -> httpx.Response:
        """🇺🇸 Fails only the second part's `PUT`, so the upload must abort mid-flight.

        🇧🇷 Falha só o `PUT` da segunda parte, então o upload precisa abortar em pleno voo.
        """
        return httpx.Response(500) if str(request.url).endswith("/2") else real(request)

    harness.transport._storage_client = httpx.Client(transport=httpx.MockTransport(fail_second_part))  # noqa: SLF001

    with pytest.raises(VaultError):
        _drive(harness).upload(bytes(SEGMENT_BYTES + 1), name="w.bin")
    assert len(harness.vault.aborted) == 1


def test_a_part_without_an_etag_is_a_protocol_error(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 Storage must return an `ETag` per part. 🇧🇷 O armazenamento precisa devolver um `ETag` por parte."""
    _multipart_only(harness)
    real = harness.vault.handle_storage
    harness.transport._storage_client = httpx.Client(  # noqa: SLF001
        transport=httpx.MockTransport(lambda r: httpx.Response(200) if r.method == "PUT" else real(r))
    )

    with pytest.raises(ProtocolError):
        _drive(harness).upload(b"e" * 300, name="e.bin")


# -- folders, listing, reading -----------------------------------------------


def test_folders_hold_files_and_filter_the_listing(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 A folder is a ready node with a sealed name; `parent_id` places files in it and filters the list.

    🇧🇷 Uma pasta é um nó pronto com nome selado; `parent_id` põe arquivos nela e filtra a lista.
    """
    drive = _drive(harness)
    folder_id = drive.create_folder("Série 1")
    inner = drive.upload(b"1", name="IM-1.dcm", parent_id=folder_id)
    drive.upload(b"2", name="outside.txt")

    in_folder = drive.list(parent_id=folder_id)
    folder = next(node for node in drive.iter_all() if node.node_id == folder_id)

    assert [node.node_id for node in in_folder] == [inner.node_id]
    assert (folder.kind, folder.status) == ("folder", "ready")
    assert drive.name_of(folder) == "Série 1"
    with pytest.raises(NotFoundError):
        drive.get(folder_id)
    assert _drive(harness).create_folder("sub", parent_id=folder_id)


def test_workspace_listing_crosses_groups_and_filters(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 `vault.drives.list` sees every group; `security_group`/`exam_id`/`include_pending` narrow it.

    🇧🇷 `vault.drives.list` vê todo grupo; `security_group`/`exam_id`/`include_pending` o estreitam.
    """
    drives = _drives(harness)
    _patient_id, exam_id = _exam(harness)
    a = drives.drive("sg1").upload(b"a", name="a.pdf", exam_id=exam_id)
    b = drives.drive("sg2").upload(b"b", name="b.txt")

    everything = [node.node_id for node in drives.iter_all(limit=1)]
    only_sg2 = [node.node_id for node in drives.list(security_group="sg2")]
    of_exam = [node.node_id for node in drives.drive("sg1").iter_all(exam_id=exam_id)]

    assert everything == sorted([a.node_id, b.node_id])
    assert only_sg2 == [b.node_id]
    assert of_exam == [a.node_id]
    assert drives.get(a.node_id).node_id == a.node_id
    assert drives.name_of(b) == "b.txt"
    assert drives.download(b.node_id) == b"b"
    assert b"".join(drives.iter_download(a.node_id)) == b"a"
    query = harness.vault.api_requests[-1].url.params
    assert "include_pending" not in query
    drives.list(include_pending=True)
    assert harness.vault.api_requests[-1].url.params["include_pending"] == "true"


def test_a_node_without_its_group_key_fails_closed(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 No group key, no file key; a name moved from another node is a `CryptoError`.

    🇧🇷 Sem chave do grupo, sem chave do arquivo; um nome trazido de outro nó é `CryptoError`.
    """
    drive = _drive(harness)
    node = drive.upload(b"secret", name="s.txt")
    other = drive.upload(b"other", name="o.txt")
    swapped = node.model_copy(update={"encrypted_metadata": other.encrypted_metadata})

    with pytest.raises(CryptoError):
        drive.name_of(swapped)
    del harness.keyring.group_keys["sg1"]
    with pytest.raises(Exception, match="sg1"):
        drive.download(node.node_id)
    assert drive.security_group_id == "sg1"


def test_an_object_the_vault_threw_away_is_reported(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 `rejected` is as lost as `missing`. 🇧🇷 `rejected` é tão perdido quanto `missing`."""
    real = harness.vault.complete_single

    def reject_all(node_ids: list[str]) -> dict[str, object]:
        """🇺🇸 The vault found another size and discarded it. 🇧🇷 O cofre achou outro tamanho e descartou."""
        harness.vault.reject_next.update(node_ids)
        return real(node_ids)

    harness.vault.complete_single = reject_all  # type: ignore[method-assign]
    with pytest.raises(ConflictError) as raised:
        _drive(harness).upload(b"lost", name="lost.txt")
    assert raised.value.code == "UploadIncomplete"
