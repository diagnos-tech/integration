"""🇺🇸 Shared ground for the file contract tests: fixed keys and nodes, vault-shaped bodies, storage that checks SSE-C.

A file belongs to a group or to a patient (`docs/PROTOCOL.md §9`): what
changes is whose key wraps the file's own, so every body here is built for an
`Owned` — the wrapped key, and the clear fields that go with it.

🇧🇷 Base comum dos testes de contrato de arquivos: chaves e nós fixos, corpos do cofre, storage que confere SSE-C.

Um arquivo é de um grupo ou de um paciente (`docs/PROTOCOL.md §9`): o que muda
é de quem é a chave que embrulha a do arquivo, então todo corpo aqui é montado
para um `Owned` — a chave embrulhada, e os campos em claro que a acompanham.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from _trust import GROUP_KEY, WORKSPACE_ID
from pact import Pact, match

from diagnos.crypto import EntropyMixer
from diagnos.resources._key_chain import KeyChain
from diagnos.resources.drives import Drives
from diagnos.resources.drives._nodes import _writing

from _crypto import Place, b64url, derive, fixed_bytes, seal_json, segment_length, sse_c_headers
from _documents import PATIENT_ID, PATIENT_KEY, keyring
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
    signed_headers,
)
from conftest import make_transport

FILE_KEY = fixed_bytes("node/file-key")
NODE_ID = "node-contract-0000001"
LARGE_ID = "file-contract-0000002"
FOLDER_ID = "fold-contract-0000001"
CONTEXT = b64url(fixed_bytes("node/security-context"))
CREATED_AT = "2026-09-01T12:00:00.000Z"
UPLOAD_URL = "https://storage.diagnosusercontent.com/node-upload?X-Amz-Signature=contract"
DOWNLOAD_URL = "https://storage.diagnosusercontent.com/node-download?X-Amz-Signature=contract"
SESSION_HOLDS_KEY = "the SDK session holds the key of a security group"

FILE_NAME = "IM-0001-0001.dcm"
DICOM_MIME = "application/dicom"
# 🇺🇸 A DICOM preamble is 128 zero bytes then `DICM` — enough to look like one, small enough for one frame.
# 🇧🇷 Um preâmbulo DICOM são 128 bytes zero e `DICM` — o bastante para parecer um, pequeno para caber num frame.
PLAINTEXT = bytes(128) + b"DICM" + b"\x02\x00\x00\x00contract"
SEALED_SIZE = segment_length(len(PLAINTEXT))

_WS = rf"^{EXTERNAL_PREFIX}/workspaces/[^/]+"
_WS_EXPR = f"{EXTERNAL_PREFIX}/workspaces/${{workspace_id}}"
_BASE = f"{EXTERNAL_PREFIX}/workspaces/{WORKSPACE_ID}/nodes"


@dataclass(frozen=True)
class Owned:
    """🇺🇸 A node and whose key wraps its own. 🇧🇷 Um nó e de quem é a chave que embrulha a dele."""

    node_id: str
    by_patient: bool = False

    def wrapped_key(self) -> dict[str, object]:
        """🇺🇸 `FILE_KEY` under the owner's key, as the web app does it. 🇧🇷 `FILE_KEY` sob a chave do dono."""
        owner = PATIENT_ID if self.by_patient else SECURITY_GROUP_ID
        kind: tuple[str, ...] = ("patient", owner, self.node_id, CONTEXT)
        if not self.by_patient:
            kind = ("group", owner, self.node_id, "1", CONTEXT)
        place = Place("file-key-wrap", (WORKSPACE_ID, owner, self.node_id), (WORKSPACE_ID, *kind))
        parent = PATIENT_KEY if self.by_patient else GROUP_KEY
        return seal_json(parent, place, FILE_KEY, label=f"{self.node_id}/{owner}/wrapped-key")

    def metadata(self, name: str = FILE_NAME, mime_type: str = DICOM_MIME) -> dict[str, object]:
        """🇺🇸 Name and type sealed under `FILE_KEY`. 🇧🇷 Nome e tipo selados sob `FILE_KEY`."""
        ids = (WORKSPACE_ID, self.node_id)
        place = Place("file-metadata", ids, (*ids, CONTEXT), 64)
        body = json.dumps({"name": name, "mime_type": mime_type}, separators=(",", ":")).encode()
        return seal_json(FILE_KEY, place, body, label=f"{self.node_id}/metadata")

    def stream(self) -> tuple[bytes, Place]:
        """🇺🇸 The key of the file's bytes, and what binds them. 🇧🇷 A chave dos bytes, e o que os prende."""
        ids = (WORKSPACE_ID, self.node_id, self.node_id)
        place = Place("file-content-stream", ids, (*ids, CONTEXT))
        return place.key(FILE_KEY), place

    def storage_headers(self) -> dict[str, str]:
        """🇺🇸 The SSE-C headers of the file's object. 🇧🇷 Os headers de SSE-C do objeto do arquivo."""
        return sse_c_headers(derive(FILE_KEY, "file-sse-c", WORKSPACE_ID, self.node_id, self.node_id))

    def generation(self) -> dict[str, object]:
        """🇺🇸 Only a group's key has a generation. 🇧🇷 Só a chave de um grupo tem geração."""
        return {} if self.by_patient else {"key_generation": match.int(1)}

    # -- bodies --------------------------------------------------------------

    def entry(self, **fields: object) -> dict[str, object]:
        """🇺🇸 One entry of `POST /nodes/uploads`. 🇧🇷 Uma entrada de `POST /nodes/uploads`."""
        return {
            "node_id": from_state(self.node_id, "node_id"),
            "wrapped_file_key": envelope(self.wrapped_key()),
            "encrypted_metadata": envelope(self.metadata()),
            **self.generation(),
            **fields,
        }

    def staged(self, **fields: object) -> dict[str, object]:
        """🇺🇸 The vault's plan for that entry. 🇧🇷 O plano do cofre para essa entrada."""
        return {
            "node_id": match.str(self.node_id),
            "version_id": match.str(self.node_id),
            "wrapped_file_key": envelope(self.wrapped_key()),
            "security_context": context(CONTEXT),
            **fields,
        }

    def ready(self, size: int = SEALED_SIZE) -> dict[str, object]:
        """🇺🇸 A ready file as the SDK reads it. 🇧🇷 Um arquivo pronto como o SDK o lê."""
        return {
            "node_id": match.str(self.node_id),
            "workspace_id": match.str(WORKSPACE_ID),
            "security_group_id": match.str(SECURITY_GROUP_ID),
            "patient_id": match.str(PATIENT_ID) if self.by_patient else None,
            "kind": literal("file"),
            "wrapped_file_key": envelope(self.wrapped_key()),
            **self.generation(),
            "encrypted_metadata": envelope(self.metadata()),
            "upload": {"status": literal("ready")},
            "storage": {"size_bytes": match.int(size), "security_context": context(CONTEXT)},
            "lifecycle": {"is_deleted": match.bool(False)},
            "created_by": match.str(ACCOUNT_ID),
            "created_at": instant(CREATED_AT),
        }


def signed_put(size: int) -> dict[str, object]:
    """🇺🇸 The one signed `PUT` of a small file. 🇧🇷 O único `PUT` assinado de um arquivo pequeno."""
    return {
        "url": match.regex(UPLOAD_URL, regex=HTTPS_URL),
        "headers": {"content-length": match.regex(str(size), regex=r"^[1-9][0-9]*$")},
    }


def nodes_path(suffix: str = "") -> Any:
    """🇺🇸 `…/nodes{suffix}` under the provider's workspace. 🇧🇷 `…/nodes{suffix}` sob o workspace do provider."""
    return path(f"{_BASE}{suffix}", pattern=rf"{_WS}/nodes{suffix}$", expression=f"{_WS_EXPR}/nodes{suffix}")


def node_path(node_id: str, suffix: str = "") -> Any:
    """🇺🇸 `…/nodes/{node_id}{suffix}`. 🇧🇷 `…/nodes/{node_id}{suffix}`."""
    return path(
        f"{_BASE}/{node_id}{suffix}",
        pattern=rf"{_WS}/nodes/[^/]+{suffix}$",
        expression=f"{_WS_EXPR}/nodes/${{node_id}}{suffix}",
    )


def post(
    pact: Pact,
    route: Any,
    *,
    state: tuple[str, dict[str, object]],
    description: str,
    body: dict[str, Any] | None,
    answer: dict[str, Any],
    status: int = 200,
) -> None:
    """🇺🇸 One signed `POST` under `/nodes` and its answer. 🇧🇷 Um `POST` assinado sob `/nodes` e a resposta dele."""
    interaction = pact.upon_receiving(description).given(*state).with_request("POST", route)
    interaction = interaction.with_headers(signed_headers(body=body is not None))
    if body is not None:
        interaction = interaction.with_body(body, content_type="application/json")
    interaction.will_respond_with(status).with_body(answer, content_type="application/json")


def declare_reserve(pact: Pact, node: Owned, *, state: tuple[str, dict[str, object]], description: str) -> None:
    """🇺🇸 `POST /nodes/reserve`: the context of a node that does not exist yet.

    🇧🇷 `POST /nodes/reserve`: o contexto de um nó que ainda não existe.
    """
    body = {
        "security_group_id": from_state(SECURITY_GROUP_ID, "security_group_id"),
        "node_ids": [from_state(node.node_id, "node_id")],
    }
    item = {"node_id": match.str(node.node_id), "security_context": context(CONTEXT)}
    post(pact, nodes_path("/reserve"), state=state, description=description, body=body, answer=ok({"items": [item]}))


def drives(url: str, storage: Callable[[httpx.Request], httpx.Response]) -> Drives:
    """🇺🇸 `vault.drives` over the mock server. 🇧🇷 `vault.drives` sobre o mock."""
    transport, ring = make_transport(url, storage=storage), keyring()
    return Drives(transport, KeyChain(transport, lambda: ring, workspace_id=WORKSPACE_ID), EntropyMixer())


def pin_node_id(monkeypatch: pytest.MonkeyPatch, node_id: str) -> None:
    """🇺🇸 Fixes the id the SDK picks next, so the mock's canned answer is about it.

    The vault answers about the ids it was sent; a mock cannot echo them.

    🇧🇷 Fixa o próximo id que o SDK escolhe, para a resposta pronta do mock ser sobre ele.

    O cofre responde sobre os ids que recebeu; um mock não os ecoa.
    """
    monkeypatch.setattr(_writing, "new_id", lambda entropy: node_id)


class Storage:
    """🇺🇸 In-memory R2 that enforces SSE-C: every call must carry the file's own storage key.

    🇧🇷 R2 em memória que exige SSE-C: toda chamada precisa levar a chave de armazenamento do próprio arquivo.
    """

    def __init__(self, node: Owned, *, body: bytes | None = None, upload_id: str = "") -> None:
        """🇺🇸 `body` is served on `GET`; `upload_id` answers the multipart `POST`. 🇧🇷 `body` é servido no `GET`."""
        self.expected = node.storage_headers()
        self.body = body
        self.upload_id = upload_id
        self.puts: list[httpx.Request] = []
        self.posts: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """🇺🇸 The `httpx.MockTransport` handler. 🇧🇷 O handler do `httpx.MockTransport`."""
        sent = {name: request.headers.get(name) for name in self.expected}
        assert sent == self.expected, "SSE-C headers differ from the web app's · headers de SSE-C diferem do app web"
        if request.method == "POST":
            self.posts.append(request)
            return httpx.Response(200, text=f"<R><UploadId>{self.upload_id}</UploadId></R>")
        if request.method == "PUT":
            self.puts.append(request)
            return httpx.Response(200, headers={"etag": f"etag-contract-{len(self.puts):04d}"})
        assert str(request.url) == DOWNLOAD_URL
        return httpx.Response(200, content=self.body)
