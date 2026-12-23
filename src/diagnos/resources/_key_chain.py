"""🇺🇸 From a record's index to its open key: group → patient → exam (`docs/PROTOCOL.md §7`).

A patient's key is wrapped under the group's, at the generation the index
names; an exam's under its patient's. Opening an exam therefore proves which
patient it belongs to: `patient_id` is clear text the vault could change, but
the exam's key only opens under the right patient's.

🇧🇷 Do índice de um registro à chave aberta dele: grupo → paciente → exame (`docs/PROTOCOL.md §7`).

A chave de um paciente vem embrulhada pela do grupo, na geração que o índice
nomeia; a de um exame, pela do paciente dele. Abrir um exame prova, então, de
que paciente ele é: `patient_id` é texto claro que o cofre poderia mudar, mas a
chave do exame só abre sob a do paciente certo.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, TypeVar
from urllib.parse import quote

from diagnos.crypto import EntropyMixer, SecretBox, b64url_encode, labels, unwrap_key
from diagnos.errors import ConflictError, ProtocolError
from diagnos.models import DocumentIndex
from diagnos.session.keyring import Keyring

if TYPE_CHECKING:
    from diagnos.transport.http import VaultTransport

T = TypeVar("T")
# 🇺🇸 128 random bits: 22 characters. 🇧🇷 128 bits aleatórios: 22 caracteres.
ID_BYTES = 16


def workspace_path(workspace_id: str) -> str:
    """🇺🇸 The root of every route of a workspace. 🇧🇷 A raiz de toda rota de um workspace."""
    return f"/api/external/v1/workspaces/{workspace_id}"


def new_id(entropy: EntropyMixer) -> str:
    """🇺🇸 An id for a record or file, picked here: it is sealed into everything before the vault hears of it.

    🇧🇷 Um id para um registro ou arquivo, escolhido aqui: ele é selado em tudo antes de o cofre saber dele.
    """
    return b64url_encode(entropy.random(ID_BYTES))


def segment(value: str) -> str:
    """🇺🇸 An id as one path segment: a `/` in it cannot reach another route. 🇧🇷 Um id como um segmento de path."""
    return quote(value, safe="")


class KeyChain:
    """🇺🇸 Opens patients' and exams' keys; shared by `patients`, `exams` and `drives`.

    🇧🇷 Abre as chaves de pacientes e exames; compartilhado por `patients`, `exams` e `drives`.
    """

    def __init__(
        self, transport: VaultTransport, keyring_provider: Callable[[], Keyring], *, workspace_id: str
    ) -> None:
        """🇺🇸 `keyring_provider` unlocks on first use. 🇧🇷 `keyring_provider` desbloqueia no primeiro uso."""
        self._transport = transport
        self._keyring_provider = keyring_provider
        self.workspace_id = workspace_id

    def keyring(self) -> Keyring:
        """🇺🇸 The live keyring, unlocking on first use. 🇧🇷 O chaveiro vivo, desbloqueando no primeiro uso."""
        return self._keyring_provider()

    def index(self, resource: str, record_id: str) -> DocumentIndex:
        """🇺🇸 `GET {resource}/{id}/index`: the index alone, no signed URL. 🇧🇷 Só o índice, sem URL assinada."""
        self.keyring()  # 🇺🇸 lazy unlock before signing 🇧🇷 unlock preguiçoso antes de assinar
        result = self._transport.get(f"{workspace_path(self.workspace_id)}/{resource}/{segment(record_id)}/index")
        return DocumentIndex.model_validate(result["document"])

    def patient_key(self, index: DocumentIndex) -> SecretBox:
        """🇺🇸 A patient's key, from the patient's own index. 🇧🇷 A chave de um paciente, pelo índice dele."""
        keyring = self.keyring()
        held = keyring.patient_key(index.patient_id)
        if held is not None:
            return held
        if index.wrapped_patient_key is None or index.key_generation is None:
            raise ProtocolError(
                f"🇺🇸 the index of patient {index.patient_id!r} carries no wrapped key. "
                f"🇧🇷 o índice do paciente {index.patient_id!r} não traz chave embrulhada."
            )
        group, generation = index.security_group_id, index.key_generation
        place = labels.patient_key(self.workspace_id, group, index.patient_id, generation, index.security_context.value)
        key = unwrap_key(keyring.group_key_at(group, generation), place, index.wrapped_patient_key)
        keyring.keep_patient_key(index.patient_id, group, key)
        return key

    def patient_key_of(self, patient_id: str) -> SecretBox:
        """🇺🇸 The same, reading the patient's index only when this session has not opened it yet.

        🇧🇷 O mesmo, lendo o índice do paciente só quando esta sessão ainda não a abriu.
        """
        held = self.keyring().patient_key(patient_id)
        return held if held is not None else self.patient_key(self.index("patients", patient_id))

    def with_fresh_generation(self, attempt: Callable[[], T]) -> T:
        """🇺🇸 Runs `attempt`; if the vault says the group's key rotated meanwhile, refreshes the keys and runs it again.

        🇧🇷 Roda `attempt`; se o cofre diz que a chave do grupo girou no meio-tempo, atualiza as chaves e roda de novo.
        """
        try:
            return attempt()
        except ConflictError as exc:
            if exc.code != "StaleGroupGeneration":
                raise
        self.keyring().refresh()
        return attempt()

    def exam_key(self, index: DocumentIndex) -> SecretBox:
        """🇺🇸 An exam's key, under its patient's. 🇧🇷 A chave de um exame, sob a do paciente dele."""
        if index.exam_id is None or index.wrapped_document_key is None:
            raise ProtocolError("🇺🇸 not an exam index. 🇧🇷 não é o índice de um exame.")
        place = labels.document_key(self.workspace_id, index.patient_id, index.exam_id, index.security_context.value)
        return unwrap_key(self.patient_key_of(index.patient_id), place, index.wrapped_document_key)
