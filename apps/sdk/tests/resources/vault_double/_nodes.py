"""🇺🇸 The drives half of the double: nodes (files and folders), single and multipart upload.

`§13`'s `content_length` limit does not apply to this double — a huge `_DEFAULT_SINGLE_THRESHOLD` just
means "everything is 'single' unless a test lowers it", mirroring `services/uploads`' own
single-vs-multipart cutoff.

🇧🇷 A metade de drives do duplo: nós (arquivos e pastas), upload único e multipart.

O limite de `content_length` de `§13` não vale para este duplo — um `_DEFAULT_SINGLE_THRESHOLD` enorme
só significa "tudo é 'single' a menos que um teste o abaixe", espelhando o corte single-vs-multipart de
`services/uploads`.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

import httpx

from ._wire import ACTOR, WORKSPACE_ID, _envelope_success, _VaultRefusal

if TYPE_CHECKING:
    from ._core import FakeVault, _RouteHandler

_DEFAULT_SINGLE_THRESHOLD = 1_000_000


class _NodesMixin:
    """🇺🇸 `FakeVault`'s drive half: node reservation, single and multipart upload, listing.

    🇧🇷 A metade de drive do `FakeVault`: reserva de nó, upload único e multipart, listagem.
    """

    def _node_view(self, node_id: str) -> dict[str, Any]:
        """🇺🇸 `NodeResponse`: the stored node, as JSON. 🇧🇷 `NodeResponse`: o nó guardado, como JSON."""
        return json.loads(json.dumps(self._nodes[node_id]))

    def _node(self, node_id: str) -> dict[str, Any]:
        """🇺🇸 The stored node, or `DriveNodeNotFound`. 🇧🇷 O nó guardado, ou `DriveNodeNotFound`."""
        node = self._nodes.get(node_id)
        if node is None:
            raise _VaultRefusal("DriveNodeNotFound", node_id)
        return node

    def node_url(self, node_id: str) -> str:
        """🇺🇸 Where a node's object lives. 🇧🇷 Onde mora o objeto de um nó."""
        return self._object_url(f"workspaces/{WORKSPACE_ID}/nodes/{node_id}")

    def reserve_nodes(self, body: dict[str, Any]) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/reserve`: each node's context, nothing stored. 🇧🇷 O contexto de cada nó, nada gravado."""
        items = [
            {"node_id": node_id, "security_context": self.security_context("nodes", node_id, node_id)}
            for node_id in body["node_ids"]
        ]
        return {"items": items}

    def stage_nodes(self, body: dict[str, Any]) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/uploads` — validates like `StageUploadsRequest`, idempotent per `node_id`.

        🇧🇷 `POST /nodes/uploads` — valida como `StageUploadsRequest`, idempotente por `node_id`.
        """
        group = body.get("security_group_id")
        files = body.get("files") or []
        if not isinstance(group, str) or not group or not 1 <= len(files) <= 100:
            raise _VaultRefusal("ValidationError", "security_group_id and 1..100 files are required", status=400)
        if set(body) - {"security_group_id", "patient_id", "exam_id", "parent_id", "files"}:
            raise _VaultRefusal("ValidationError", f"unknown fields {sorted(body)}", status=400)
        parent_id = body.get("parent_id")
        if parent_id is not None:
            parent = self._nodes.get(parent_id)
            owner = (group, body.get("patient_id"))
            is_folder = parent is not None and parent["kind"] == "folder"
            if not is_folder or (parent["security_group_id"], parent["patient_id"]) != owner:
                raise _VaultRefusal("DriveInvalidParent", str(parent_id), status=400)
        self.stage_calls += 1
        for entry in files:
            self._check_entry(entry, body)
        for entry in files:
            if entry["node_id"] not in self._nodes:
                self._nodes[entry["node_id"]] = self._new_node(entry, body)
        return {"items": [self._staged_item(entry["node_id"]) for entry in files]}

    def _check_entry(self, entry: dict[str, Any], body: dict[str, Any]) -> None:
        """🇺🇸 One entry's rules: generation only on a group's file, `file_kind` only (and always) on an exam's.

        🇧🇷 As regras de uma entrada: geração só em arquivo de grupo, `file_kind` só (e sempre) em arquivo de exame.
        """
        kind = entry.get("kind", "file")
        expected = {"node_id", "wrapped_file_key", "encrypted_metadata"} | ({"size"} if kind == "file" else set())
        if body.get("patient_id") is None:
            expected |= {"key_generation"}
        if body.get("exam_id") is not None:
            expected |= {"file_kind"}
            if (entry.get("file_kind") == "dicom") != (entry.get("media_kind") == "dicom"):
                raise _VaultRefusal("DriveFileKindInvalid", "media_kind_mismatch", status=400)
        if set(entry) - {"kind", "media_kind"} != expected:
            raise _VaultRefusal("ValidationError", f"bad entry {sorted(entry)}", status=400)
        if "key_generation" in entry:
            self.require_generation(body["security_group_id"], entry["key_generation"])  # type: ignore[attr-defined]

    def _new_node(self, entry: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """🇺🇸 A freshly reserved node (a folder is ready at once). 🇧🇷 Um nó recém-reservado (pasta já pronta)."""
        node_id, kind = entry["node_id"], entry.get("kind", "file")
        node: dict[str, Any] = {
            "node_id": node_id,
            "workspace_id": WORKSPACE_ID,
            "security_group_id": body["security_group_id"],
            "patient_id": body.get("patient_id"),
            "exam_id": body.get("exam_id"),
            "parent_id": body.get("parent_id"),
            "kind": kind,
            "media_kind": entry.get("media_kind"),
            "wrapped_file_key": entry["wrapped_file_key"],
            "key_generation": entry.get("key_generation"),
            "encrypted_metadata": entry["encrypted_metadata"],
            "upload": {"status": "ready" if kind == "folder" else "pending"},
            "media_processing": {"variants": []},
            "lifecycle": {"is_deleted": False},
            "created_by": ACTOR,
            "created_at": self.now(),
        }
        if kind == "file":
            node["upload"]["mode"] = "single" if entry["size"] <= self.single_threshold else "multipart"
            node["storage"] = {
                "object_key": f"workspaces/{WORKSPACE_ID}/nodes/{node_id}",
                "security_context": self.security_context("nodes", node_id, node_id),
                "declared_size_bytes": entry["size"],
            }
            if node["upload"]["mode"] == "multipart":
                self._multipart[node_id] = {"upload_id": None}
        return node

    def _part_count(self, node_id: str) -> int:
        """🇺🇸 Parts of the declared size. 🇧🇷 Partes do tamanho declarado."""
        return -(-self._nodes[node_id]["storage"]["declared_size_bytes"] // self.part_size)

    def _staged_item(self, node_id: str) -> dict[str, Any]:
        """🇺🇸 One `StagedNodeResponse`. 🇧🇷 Um `StagedNodeResponse`."""
        node = self._nodes[node_id]
        item: dict[str, Any] = {
            "node_id": node_id,
            "version_id": node_id,
            "wrapped_file_key": node["wrapped_file_key"],
            "key_generation": node["key_generation"],
            "security_context": self.security_context("nodes", node_id, node_id),
            "kind": node["kind"],
        }
        if node["kind"] == "folder":
            return item
        item["mode"] = node["upload"]["mode"]
        if item["mode"] == "single":
            item["upload"] = self._signed_upload(self.node_url(node_id), node["storage"]["declared_size_bytes"])
        else:
            item["part_size"], item["part_count"] = self.part_size, self._part_count(node_id)
            if self.inline_permission:
                item["create"] = self.multipart_permission(node_id)["create"]
        return item

    def multipart_permission(self, node_id: str) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/{id}/multipart/credential`: a temporary credential for one `CreateMultipartUpload`.

        🇧🇷 `POST /nodes/{id}/multipart/credential`: uma credencial temporária para um `CreateMultipartUpload`.
        """
        create = {
            "url": f"{self.node_url(node_id)}?uploads",
            "region": "auto",
            "access_key_id": "AKID",
            "secret_access_key": "not-a-secret",
            "session_token": "session",
            "headers": {"content-type": "application/octet-stream"},
            "client_headers": [],
            "expires_at": 9_999_999_999,
        }
        return {"create": create}

    def complete_single(self, node_ids: list[str]) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/uploads/complete` — `ready` for every object that landed, `missing` for the rest.

        🇧🇷 `POST /nodes/uploads/complete` — `ready` para todo objeto que chegou, `missing` para o resto.
        """
        ready, missing, rejected = [], [], []
        for node_id in node_ids:
            node = self._node(node_id)
            stored = self._objects.get(self.node_url(node_id))
            if stored is None:
                missing.append(node_id)
                continue
            if node_id in self.reject_next:
                rejected.append(node_id)
                continue
            self._finish(node, len(stored))
            ready.append(self._node_view(node_id))
        return {"ready": ready, "missing": missing, "rejected": rejected}

    def _finish(self, node: dict[str, Any], size: int) -> None:
        """🇺🇸 The object is in the bucket: the node is ready. 🇧🇷 O objeto está no bucket: o nó fica pronto."""
        node["upload"].update(status="ready", completed_at=self.now())
        node["storage"].update(size_bytes=size, total_size_bytes=size)

    def register_multipart(self, node_id: str, upload_id: str) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/{id}/multipart` — records the upload the SDK opened at storage.

        🇧🇷 `POST /nodes/{id}/multipart` — registra o upload que o SDK abriu no armazenamento.
        """
        self._multipart[node_id]["upload_id"] = upload_id
        count = self._part_count(node_id)
        return {"upload_id": upload_id, "part_size": self.part_size, "part_count": count, "parts": []}

    def sign_parts(self, node_id: str, part_numbers: list[int]) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/{id}/multipart/parts` — at most 200 URLs per call.

        🇧🇷 `POST /nodes/{id}/multipart/parts` — no máximo 200 URLs por chamada.
        """
        self._node(node_id)
        if not 1 <= len(part_numbers) <= 200 or self._multipart[node_id]["upload_id"] is None:
            raise _VaultRefusal("ValidationError", "1..200 part numbers on an open upload", status=400)
        self.signed_part_batches.append(list(part_numbers))
        parts = [
            {"part_number": n, "url": self._part_url(node_id, n), "expires_at": 9_999_999_999} for n in part_numbers
        ]
        return {"parts": parts}

    @staticmethod
    def _part_url(node_id: str, number: int) -> str:
        """🇺🇸 A part's presigned URL. 🇧🇷 A URL pré-assinada de uma parte."""
        return f"https://storage.diagnosusercontent.com/parts/{node_id}/{number}"

    def complete_multipart(self, node_id: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/{id}/multipart/complete` — assembles the parts in order; the node becomes ready.

        🇧🇷 `POST /nodes/{id}/multipart/complete` — monta as partes em ordem; o nó fica pronto.
        """
        node = self._node(node_id)
        ordered = sorted(parts, key=lambda part: part["part_number"])
        urls = [self._part_url(node_id, part["part_number"]) for part in ordered]
        keys = {self._sse_keys.get(url) for url in urls}
        if len(keys) != 1:
            raise _VaultRefusal("ValidationError", "every part must carry the same SSE-C key", status=400)
        assembled = b"".join(self._objects[url] for url in urls)
        self._objects[self.node_url(node_id)] = assembled
        self._sse_keys[self.node_url(node_id)] = keys.pop()
        self._finish(node, len(assembled))
        return {"node": self._node_view(node_id)}

    def abort_multipart(self, node_id: str) -> dict[str, Any]:
        """🇺🇸 `POST /nodes/{id}/multipart/abort` — the node becomes `failed`. 🇧🇷 O nó vira `failed`."""
        self._node(node_id)["upload"]["status"] = "failed"
        self.aborted.append(node_id)
        return {"aborted": True}

    def list_nodes(self, query: dict[str, str]) -> dict[str, Any]:
        """🇺🇸 `GET /nodes` — ready nodes (unless `include_pending`), filtered and paginated.

        🇧🇷 `GET /nodes` — nós prontos (salvo `include_pending`), filtrados e paginados.
        """
        include_pending = query.get("include_pending") == "true"
        ids = sorted(
            node_id
            for node_id, node in self._nodes.items()
            if include_pending or node["upload"]["status"] == "ready"
            if all(query.get(name) in (None, node.get(name)) for name in ("security_group_id", "exam_id", "parent_id"))
        )
        limit = int(query.get("limit", 50))
        cursor = query.get("cursor")
        start = ids.index(cursor) + 1 if cursor else 0
        page = ids[start : start + limit]
        next_cursor = page[-1] if start + limit < len(ids) else None
        return {"items": [self._node_view(node_id) for node_id in page], "next_cursor": next_cursor}

    def get_node(self, node_id: str) -> dict[str, Any]:
        """🇺🇸 `GET /nodes/{id}` — a ready file only (pending and folders are `404`), with its download.

        🇧🇷 `GET /nodes/{id}` — só arquivo pronto (pendente e pasta são `404`), com o download.
        """
        node = self._node(node_id)
        if node["upload"]["status"] != "ready" or node["kind"] != "file":
            raise _VaultRefusal("DriveNodeNotFound", node_id)
        return {
            "node": self._node_view(node_id),
            "security_context": self.security_context("nodes", node_id, node_id),
            "download": self._signed_download(self.node_url(node_id)),
        }


def _stage_nodes_route(
    vault: FakeVault, _groups: dict[str, str], _query: dict[str, str], body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/uploads`. 🇧🇷 `POST /nodes/uploads`."""
    return _envelope_success(vault.stage_nodes(body), status=201)


def _complete_single_route(
    vault: FakeVault, _groups: dict[str, str], _query: dict[str, str], body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/uploads/complete`. 🇧🇷 `POST /nodes/uploads/complete`."""
    return _envelope_success(vault.complete_single(body["node_ids"]))


def _reserve_nodes_route(
    vault: FakeVault, _groups: dict[str, str], _query: dict[str, str], body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/reserve`. 🇧🇷 `POST /nodes/reserve`."""
    return _envelope_success(vault.reserve_nodes(body))


def _multipart_permission_route(
    vault: FakeVault, groups: dict[str, str], _query: dict[str, str], _body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/{id}/multipart/credential`. 🇧🇷 `POST /nodes/{id}/multipart/credential`."""
    return _envelope_success(vault.multipart_permission(groups["node_id"]))


def _register_multipart_route(
    vault: FakeVault, groups: dict[str, str], _query: dict[str, str], body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/{id}/multipart`. 🇧🇷 `POST /nodes/{id}/multipart`."""
    return _envelope_success(vault.register_multipart(groups["node_id"], body["upload_id"]))


def _sign_parts_route(
    vault: FakeVault, groups: dict[str, str], _query: dict[str, str], body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/{id}/multipart/parts`. 🇧🇷 `POST /nodes/{id}/multipart/parts`."""
    return _envelope_success(vault.sign_parts(groups["node_id"], body["part_numbers"]))


def _complete_multipart_route(
    vault: FakeVault, groups: dict[str, str], _query: dict[str, str], body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/{id}/multipart/complete`. 🇧🇷 `POST /nodes/{id}/multipart/complete`."""
    return _envelope_success(vault.complete_multipart(groups["node_id"], body["parts"]))


def _abort_multipart_route(
    vault: FakeVault, groups: dict[str, str], _query: dict[str, str], _body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `POST /nodes/{id}/multipart/abort`. 🇧🇷 `POST /nodes/{id}/multipart/abort`."""
    return _envelope_success(vault.abort_multipart(groups["node_id"]))


def _list_nodes_route(
    vault: FakeVault, _groups: dict[str, str], query: dict[str, str], _body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `GET /nodes`. 🇧🇷 `GET /nodes`."""
    return _envelope_success(vault.list_nodes(query))


def _get_node_route(
    vault: FakeVault, groups: dict[str, str], _query: dict[str, str], _body: dict[str, Any]
) -> httpx.Response:
    """🇺🇸 `GET /nodes/{id}`. 🇧🇷 `GET /nodes/{id}`."""
    return _envelope_success(vault.get_node(groups["node_id"]))


_NODES = rf"^/api/external/v1/workspaces/{WORKSPACE_ID}/nodes"
# 🇺🇸 Ordered most-specific-first: a literal segment (`complete`, `versions`)
# must be tried before the catch-all `{node_id}`/`{document_id}` pattern it
# would otherwise also match.
# 🇧🇷 Ordenado do mais específico primeiro: um segmento literal (`complete`,
# `versions`) precisa ser tentado antes do padrão coringa `{node_id}`/`{document_id}`
# que também bateria nele.
NODE_ROUTES: list[tuple[re.Pattern[str], str, _RouteHandler]] = [
    (re.compile(rf"{_NODES}/reserve$"), "POST", _reserve_nodes_route),
    (re.compile(rf"{_NODES}/uploads$"), "POST", _stage_nodes_route),
    (re.compile(rf"{_NODES}/uploads/complete$"), "POST", _complete_single_route),
    (re.compile(rf"{_NODES}/(?P<node_id>[^/]+)/multipart$"), "POST", _register_multipart_route),
    (re.compile(rf"{_NODES}/(?P<node_id>[^/]+)/multipart/credential$"), "POST", _multipart_permission_route),
    (re.compile(rf"{_NODES}/(?P<node_id>[^/]+)/multipart/parts$"), "POST", _sign_parts_route),
    (re.compile(rf"{_NODES}/(?P<node_id>[^/]+)/multipart/complete$"), "POST", _complete_multipart_route),
    (re.compile(rf"{_NODES}/(?P<node_id>[^/]+)/multipart/abort$"), "POST", _abort_multipart_route),
    (re.compile(rf"{_NODES}$"), "GET", _list_nodes_route),
    (re.compile(rf"{_NODES}/(?P<node_id>[^/]+)$"), "GET", _get_node_route),
]
