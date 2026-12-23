"""🇺🇸 `_NodesBase`: the construction state, and the keys both `_Reading` and `_Writing` need.

🇧🇷 `_NodesBase`: o estado de construção, e as chaves de que `_Reading` e `_Writing` precisam.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from diagnos.crypto import EntropyMixer, SecretBox, labels, sse_c_headers
from diagnos.models import DriveNode, SecurityContext
from diagnos.resources._key_chain import KeyChain, segment, workspace_path

from ._owner import Owner

if TYPE_CHECKING:
    from diagnos.transport.http import VaultTransport


class _NodesBase:
    """🇺🇸 Shared constructor and key handling for the `/nodes` routes of one workspace.

    🇧🇷 Construtor e manejo de chaves compartilhados das rotas `/nodes` de um workspace.
    """

    def __init__(self, transport: VaultTransport, keys: KeyChain, entropy: EntropyMixer) -> None:
        """🇺🇸 `keys` opens patients' keys and unlocks the session on first use.

        🇧🇷 `keys` abre as chaves de pacientes e desbloqueia a sessão no primeiro uso.
        """
        self._transport = transport
        self._keys = keys
        self._entropy = entropy
        self._workspace_id = keys.workspace_id
        self._base = f"{workspace_path(keys.workspace_id)}/nodes"

    def _fetch(self, node_id: str) -> dict[str, Any]:
        """🇺🇸 `GET /nodes/{id}`: the node, its context and a signed `GET`. Folders and unfinished uploads are `404`.

        🇧🇷 `GET /nodes/{id}`: o nó, o contexto dele e um `GET` assinado. Pastas e uploads inacabados são `404`.
        """
        self._keys.keyring()  # 🇺🇸 lazy unlock before signing 🇧🇷 unlock preguiçoso antes de assinar
        result: dict[str, Any] = self._transport.get(f"{self._base}/{segment(node_id)}")
        return result

    def get(self, node_id: str) -> DriveNode:
        """🇺🇸 One ready file's index; folders and unfinished uploads answer `404`.

        🇧🇷 O índice de um arquivo pronto; pastas e uploads inacabados respondem `404`.
        """
        return DriveNode.model_validate(self._fetch(node_id)["node"])

    def _reserve(self, security_group: str, node_ids: list[str]) -> dict[str, SecurityContext]:
        """🇺🇸 `POST /nodes/reserve`: the context of each node, which only the vault can compute; records nothing.

        🇧🇷 `POST /nodes/reserve`: o contexto de cada nó, que só o cofre sabe calcular; não grava nada.
        """
        body = {"security_group_id": security_group, "node_ids": node_ids}
        result = self._transport.post(f"{self._base}/reserve", json=body)
        return {str(i["node_id"]): SecurityContext.model_validate(i["security_context"]) for i in result["items"]}

    def _owner_of(self, node: DriveNode) -> Owner:
        """🇺🇸 The owner that wrapped an existing node's key. 🇧🇷 O dono que embrulhou a chave de um nó existente."""
        group = node.security_group_id
        if node.patient_id is not None:
            key = self._keys.patient_key_of(node.patient_id)
            return Owner(self._workspace_id, group, key, patient_id=node.patient_id)
        generation = node.key_generation or 0
        key = self._keys.keyring().group_key_at(group, generation)
        return Owner(self._workspace_id, group, key, generation=generation)

    def _object_keys(
        self, file_key: SecretBox, node_id: str, version_id: str, context: str
    ) -> tuple[SecretBox, bytes, dict[str, str]]:
        """🇺🇸 The stream key, its associated data and the SSE-C headers of one object.

        🇧🇷 A chave do stream, a AD dele e os headers de SSE-C de um objeto.
        """
        place = labels.file_content(self._workspace_id, node_id, version_id, context)
        sse = sse_c_headers(labels.file_sse_c(file_key, self._workspace_id, node_id, version_id))
        return place.key(file_key), place.ad(), sse
