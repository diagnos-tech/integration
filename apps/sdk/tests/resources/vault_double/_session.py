"""🇺🇸 Wiring a `FakeVault` to a real `VaultTransport`: the `harness` fixture every test starts from.

Also the session keys and `Keyring` behind it. `Keyring`s here are built by hand with known group
keys — the whole point of `resources/` is that it never invents keys of its own.

🇧🇷 Conectando um `FakeVault` a um `VaultTransport` de verdade: a fixture `harness` de onde todo teste parte.

Também as chaves de sessão e o `Keyring` por trás dela. Os `Keyring`s daqui são montados à mão com
chaves de grupo conhecidas — o ponto inteiro de `resources/` é nunca inventar chave própria.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import TypeVar

import httpx
import pytest
from _tokens import parsed
from pydantic import BaseModel

from diagnos._client_identity import resolve_identity
from diagnos.crypto import EntropyMixer, sse_c_headers
from diagnos.crypto.secure import SecretBox
from diagnos.dates import TimePrecision
from diagnos.models import ExamRecord, ExamSummary, PatientRecord, PatientSummary, ResourceKind
from diagnos.resources._documents import VersionedDocuments
from diagnos.resources._key_chain import KeyChain
from diagnos.resources.drives import Drives
from diagnos.resources.exams import Exams
from diagnos.resources.patients import Patients
from diagnos.session.keyring import Keyring, SessionKeys
from diagnos.transport.config import Settings
from diagnos.transport.http import VaultTransport
from diagnos.trust.group_keys import GroupKey

from ._core import FakeVault
from ._wire import VAULT_URL, WORKSPACE_ID

RecordT = TypeVar("RecordT", bound=BaseModel)
SummaryT = TypeVar("SummaryT", bound=BaseModel)


def _fresh_session_keys() -> SessionKeys:
    """🇺🇸 A session valid far into the future — none of these tests exercise expiry.

    Each key is born as its own `SecretBox` (`from_bytes` on a fresh
    `bytearray`, not a `bytes` literal) so the box holds the only copy — no
    caller can zero the underlying buffer out from under a later `as_secret`.

    🇧🇷 Uma sessão válida bem no futuro — nenhum destes testes exercita expiração.

    Cada chave nasce em seu próprio `SecretBox` (`from_bytes` sobre um
    `bytearray` novo, não um literal `bytes`) para a caixa guardar a única
    cópia — nenhum chamador consegue zerar o buffer por baixo de um
    `as_secret` posterior.
    """
    return SessionKeys(
        session_id="sess_1",
        sign_key=SecretBox.from_bytes(bytearray(secrets.token_bytes(32))),
        enc_key=SecretBox.from_bytes(bytearray(secrets.token_bytes(32))),
        expires_at=9_999_999_999,
    )


def make_keyring(group_keys: dict[str, bytes]) -> Keyring:
    """🇺🇸 A `Keyring` holding exactly the group keys a test supplies, at generation 1 — no trust log, no network.

    Each key becomes its own `SecretBox`, born from a copy of the input bytes
    (`bytearray(raw)`) so the caller's own `bytes` — often reused across
    assertions in the same test — is never the buffer that gets zeroed.

    🇧🇷 Um `Keyring` com exatamente as chaves de grupo que um teste fornece, na geração 1 — sem log, sem rede.

    Cada chave vira seu próprio `SecretBox`, nascido de uma cópia dos bytes de
    entrada (`bytearray(raw)`) para o `bytes` do chamador — muitas vezes
    reusado em outras asserções do mesmo teste — nunca ser o buffer zerado.
    """
    held = {
        name: GroupKey(name, 1, f"key_{name}_1", SecretBox.from_bytes(bytearray(raw)))
        for name, raw in group_keys.items()
    }
    return Keyring(session=_fresh_session_keys(), group_keys=held)


@dataclass
class Harness:
    """🇺🇸 Everything a `resources/` test needs: the fake backend, a live `VaultTransport`, entropy, keyring.

    🇧🇷 Tudo que um teste de `resources/` precisa: o backend falso, um `VaultTransport` vivo, entropia, keyring.
    """

    vault: FakeVault
    transport: VaultTransport
    entropy: EntropyMixer
    keyring: Keyring
    settings: Settings
    sleeps: list[float] = field(default_factory=list)

    def keyring_provider(self) -> Keyring:
        """🇺🇸 The callable shape `KeyChain` expects for `keyring_provider`.

        🇧🇷 A forma de callable que `KeyChain` espera para `keyring_provider`.
        """
        return self.keyring

    @property
    def keys(self) -> KeyChain:
        """🇺🇸 The chain that opens patients' and exams' keys. 🇧🇷 A cadeia que abre as chaves de pacientes e exames."""
        return KeyChain(self.transport, self.keyring_provider, workspace_id=WORKSPACE_ID)

    @staticmethod
    def sse_header(key: SecretBox) -> str:
        """🇺🇸 The SSE-C key header for `key`, as storage sees it. 🇧🇷 O header da chave de SSE-C, como o R2 o vê."""
        return sse_c_headers(key)["x-amz-server-side-encryption-customer-key"]

    def patients(self, time_precision: TimePrecision | None = None) -> Patients:
        """🇺🇸 `vault.patients` over this harness. 🇧🇷 `vault.patients` sobre este harness."""
        documents = make_documents(self, resource="patients", record_model=PatientRecord, summary_model=PatientSummary)
        return Patients(documents, self.keys, self.entropy, time_precision=time_precision)

    def exams(self, time_precision: TimePrecision | None = None) -> Exams:
        """🇺🇸 `vault.exams` over this harness. 🇧🇷 `vault.exams` sobre este harness."""
        documents = make_documents(self, resource="exams", record_model=ExamRecord, summary_model=ExamSummary)
        return Exams(documents, self.keys, self.entropy, time_precision=time_precision)

    def drives(self) -> Drives:
        """🇺🇸 `vault.drives` over this harness. 🇧🇷 `vault.drives` sobre este harness."""
        return Drives(self.transport, self.keys, self.entropy)


def _default_group_keys() -> dict[str, bytes]:
    """🇺🇸 Two named security groups with fresh, independent keys.

    A plain function, not a fixture: `harness` is the only fixture a test
    file needs to import (the bare-import convention — see the module
    docstring), and it calls this on its own rather than depending on a
    `group_keys` fixture that a test module importing only `harness` would
    never register.

    🇧🇷 Dois security groups nomeados com chaves novas e independentes.

    Uma função simples, não uma fixture: `harness` é a única fixture que um
    arquivo de teste precisa importar (convenção de import direto — ver a
    docstring do módulo), e ela chama isto por conta própria em vez de
    depender de uma fixture `group_keys` que um módulo de teste importando
    só `harness` nunca registraria.
    """
    return {"sg1": secrets.token_bytes(32), "sg2": secrets.token_bytes(32)}


@pytest.fixture
def harness() -> Harness:
    """🇺🇸 A ready-to-use `Harness`. 🇧🇷 Um `Harness` pronto para uso."""
    return _build_harness(_default_group_keys())


def _build_harness(group_keys: dict[str, bytes]) -> Harness:
    """🇺🇸 Wires a fresh `FakeVault` to a real `VaultTransport` over `httpx.MockTransport`.

    🇧🇷 Conecta um `FakeVault` novo a um `VaultTransport` de verdade sobre `httpx.MockTransport`.
    """
    vault = FakeVault()
    keyring = make_keyring(group_keys)
    settings = Settings(token=parsed(WORKSPACE_ID), vault_url=VAULT_URL)
    api_client = httpx.Client(transport=httpx.MockTransport(vault.handle_api), base_url=VAULT_URL)
    storage_client = httpx.Client(transport=httpx.MockTransport(vault.handle_storage))
    entropy = EntropyMixer()
    transport = VaultTransport(
        settings,
        resolve_identity(settings),
        session_keys=lambda: keyring.session,
        client=api_client,
        storage_client=storage_client,
        sleep=lambda _seconds: None,
    )
    return Harness(vault=vault, transport=transport, entropy=entropy, keyring=keyring, settings=settings)


def make_documents(
    harness: Harness, *, resource: ResourceKind, record_model: type[RecordT], summary_model: type[SummaryT]
) -> VersionedDocuments[RecordT, SummaryT]:
    """🇺🇸 A `VersionedDocuments` wired to `harness`, with a no-op `sleep` so retries cost no wall time.

    🇧🇷 Um `VersionedDocuments` conectado a `harness`, com `sleep` que não faz nada para retentativas não custarem tempo.
    """
    return VersionedDocuments(
        harness.transport,
        harness.keys,
        harness.entropy,
        resource=resource,
        record_model=record_model,
        summary_model=summary_model,
        sleep=harness.sleeps.append,
    )
