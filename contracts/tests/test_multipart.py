"""🇺🇸 Large files (`docs/PROTOCOL.md §9`): one sealed segment per part, in an upload the SDK opens at storage itself.

The vault never sees the SSE-C key, so it cannot open the upload: it hands a
one-off permission (`create`), the SDK signs the `POST …?uploads` with it and
registers the id it got back. Storage is not the vault's API and stays out of
the contract; what is pinned is the permission, the registration, the signed
parts, the closing and the giving up.

🇧🇷 Arquivos grandes (`docs/PROTOCOL.md §9`): um segmento selado por parte, num upload que o próprio SDK abre no storage.

O cofre nunca vê a chave de SSE-C, então não consegue abrir o upload: ele
entrega uma permissão avulsa (`create`), o SDK assina com ela o `POST …?uploads`
e registra o id que recebeu. O armazenamento não é a API do cofre e fica fora
do contrato; o que se trava é a permissão, o registro, as partes assinadas, o
fechamento e a desistência.
"""

from __future__ import annotations

import httpx
import pytest
from _nodes import (
    LARGE_ID,
    SESSION_HOLDS_KEY,
    Owned,
    Storage,
    declare_reserve,
    drives,
    node_path,
    nodes_path,
    pin_node_id,
    post,
)
from pact import Pact, match

from diagnos import VaultError

from _crypto import SEGMENT_BYTES, open_segment, segment_length
from _wire import (
    HTTPS_URL,
    SECURITY_GROUP_ID,
    declare_clock,
    from_state,
    literal,
    ok,
    workspace_state,
)

FILE = Owned(LARGE_ID)
UPLOAD_ID = "upload-contract-0001"
CONTENT = bytes(SEGMENT_BYTES) + b"the last segment"
PART_SIZE = segment_length(SEGMENT_BYTES)
SIZE = PART_SIZE + segment_length(len(CONTENT) - SEGMENT_BYTES)
CREATE_URL = "https://account.r2.cloudflarestorage.com/datalake/object?uploads"


def _state(name: str, **params: object) -> tuple[str, dict[str, object]]:
    """🇺🇸 A state about the large file. 🇧🇷 Um state sobre o arquivo grande."""
    return workspace_state(name, security_group_id=SECURITY_GROUP_ID, node_id=LARGE_ID, **params)


def _permission() -> dict[str, object]:
    """🇺🇸 The one-off permission to open the upload. 🇧🇷 A permissão avulsa para abrir o upload."""
    return {
        "url": match.regex(CREATE_URL, regex=r"^https://.+\?uploads$"),
        "region": match.str("auto"),
        "access_key_id": match.str("access-key-contract"),
        "secret_access_key": match.str("not-a-secret"),
        "session_token": match.str("session-token-contract"),
        "headers": {"content-type": match.str("application/octet-stream")},
    }


def _declare_up_to_the_parts(pact: Pact) -> None:
    """🇺🇸 Reserve, plan, register and sign the two parts. 🇧🇷 Reservar, planejar, registrar e assinar as duas partes."""
    state = _state(SESSION_HOLDS_KEY)
    declare_clock(pact)
    declare_reserve(pact, FILE, state=state, description="an SDK process reserves the context of a large file")
    plan: dict[str, object] = {
        "kind": literal("file"),
        "mode": literal("multipart"),
        "part_size": literal(PART_SIZE),
        "part_count": literal(2),
        "create": _permission(),
    }
    post(
        pact,
        nodes_path("/uploads"),
        state=state,
        description="an SDK process reserves the upload of a large file",
        body={
            "security_group_id": from_state(SECURITY_GROUP_ID, "security_group_id"),
            "files": [FILE.entry(size=match.int(SIZE))],
        },
        answer=ok({"items": [FILE.staged(**plan)]}),
        status=201,
    )
    post(
        pact,
        node_path(LARGE_ID, "/multipart"),
        state=_state("a large file was reserved and its upload created in storage", upload_id=UPLOAD_ID),
        description="an SDK process registers the upload it created in storage",
        body={"upload_id": from_state(UPLOAD_ID, "upload_id")},
        answer={"success": True},
    )
    parts = [
        {
            "part_number": match.int(number),
            "url": match.regex(f"https://storage.diagnosusercontent.com/part-{number}", regex=HTTPS_URL),
        }
        for number in (1, 2)
    ]
    post(
        pact,
        node_path(LARGE_ID, "/multipart/parts"),
        state=_state("a multipart upload is registered"),
        description="an SDK process asks for the URLs of the next parts",
        body={"part_numbers": [1, 2]},
        answer=ok({"parts": parts}),
    )


def test_a_large_file_goes_up_one_segment_per_part(pact: Pact, monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 The SDK opens the upload with the vault's permission, registers it, sends two parts and closes it.

    🇧🇷 O SDK abre o upload com a permissão do cofre, registra-o, manda duas partes e o fecha.
    """
    _declare_up_to_the_parts(pact)
    etags = {"etag": "etag-contract-0001", "last_etag": "etag-contract-0002"}
    post(
        pact,
        node_path(LARGE_ID, "/multipart/complete"),
        state=_state("a multipart upload received all its parts", **etags),
        description="an SDK process closes a multipart upload with the ETag of every part",
        body={
            "parts": [
                {"part_number": number, "etag": from_state(etag, name)}
                for number, (name, etag) in enumerate(etags.items(), start=1)
            ]
        },
        answer=ok({"node": FILE.ready(SIZE)}),
    )
    storage = Storage(FILE, upload_id=UPLOAD_ID)
    pin_node_id(monkeypatch, LARGE_ID)

    with pact.serve() as server:
        node = drives(str(server.url), storage).drive(SECURITY_GROUP_ID).upload(CONTENT, name="video.mp4")

    (opened,) = storage.posts
    assert str(opened.url) == CREATE_URL
    assert opened.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=access-key-contract/")
    key, place = FILE.stream()
    pieces = [open_segment(key, place, put.content, index, 2) for index, put in enumerate(storage.puts)]
    assert b"".join(pieces) == CONTENT
    assert (node.node_id, node.status, node.size) == (LARGE_ID, "ready", SIZE)


def test_giving_up_releases_the_upload(pact: Pact, monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 A part storage refuses → `POST …/multipart/abort`, then the storage error surfaces.

    🇧🇷 Uma parte que o armazenamento recusa → `POST …/multipart/abort`, depois o erro do armazenamento sobe.
    """
    _declare_up_to_the_parts(pact)
    post(
        pact,
        node_path(LARGE_ID, "/multipart/abort"),
        state=_state("a multipart upload is registered"),
        description="an SDK process gives up on a multipart upload",
        body=None,
        answer={"success": True},
    )
    storage = Storage(FILE, upload_id=UPLOAD_ID)
    pin_node_id(monkeypatch, LARGE_ID)

    def refusing(request: httpx.Request) -> httpx.Response:
        """🇺🇸 Storage is down for parts. 🇧🇷 O armazenamento está fora para as partes."""
        return httpx.Response(500) if request.method == "PUT" else storage(request)

    with pact.serve() as server, pytest.raises(VaultError):
        drives(str(server.url), refusing).drive(SECURITY_GROUP_ID).upload(CONTENT, name="video.mp4")
