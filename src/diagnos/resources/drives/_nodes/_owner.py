"""🇺🇸 `Owner`: whose key wraps a file's — a patient's, or the group's when the file is no patient's.

🇧🇷 `Owner`: de quem é a chave que embrulha a de um arquivo — do paciente, ou do grupo quando ele não é de paciente.
"""

from __future__ import annotations

from dataclasses import dataclass

from diagnos.crypto import AeadEnvelope, Binding, SecretBox, labels, unwrap_key, wrap_key


@dataclass(frozen=True, slots=True)
class Owner:
    """🇺🇸 The key a node's own key lives under, and where. Only a group's has a `generation`: a patient's never rotates.

    🇧🇷 A chave sob a qual vive a chave de um nó, e onde. Só a de grupo tem `generation`: a do paciente não gira.
    """

    workspace_id: str
    security_group_id: str
    key: SecretBox
    patient_id: str | None = None
    generation: int | None = None

    def _place(self, node_id: str, context: str) -> Binding:
        """🇺🇸 Where the wrapped key belongs. 🇧🇷 A que lugar a chave embrulhada pertence."""
        if self.patient_id is not None:
            return labels.patient_file_key(self.workspace_id, self.patient_id, node_id, context)
        return labels.group_file_key(self.workspace_id, self.security_group_id, node_id, self.generation or 0, context)

    def wrap(self, node_id: str, context: str, key: SecretBox) -> AeadEnvelope:
        """🇺🇸 `wrapped_file_key` for a node. 🇧🇷 A `wrapped_file_key` de um nó."""
        return wrap_key(self.key, self._place(node_id, context), key)

    def unwrap(self, node_id: str, context: str, wrapped: AeadEnvelope) -> SecretBox:
        """🇺🇸 The inverse of `wrap`. 🇧🇷 O inverso de `wrap`."""
        return unwrap_key(self.key, self._place(node_id, context), wrapped)
