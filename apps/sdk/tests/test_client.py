"""🇺🇸 `Diagnos`: settings resolution, identity properties, lazy unlock, and lock/close/context manager.

`transport`/`session` are the escape hatches `client.py`'s own docstring
names — a `_FakeSession` stands in for `SessionManager` (recording
`unlock()`/`lock()` the way `session/test_manager.py` fakes `enroll()`), so
these tests exercise `Diagnos` itself: what it reads straight off the
token, what it defers until a keyring is actually needed, and what
`lock()`/`close()`/the context manager each do and do not touch. What
`Diagnos` builds when a caller does *not* pass `transport`/`session` at all
lives in `test_client_wiring.py`, a separate file per this package's own
~400-line convention.

🇧🇷 `Diagnos`: resolução de settings, propriedades de identidade, unlock
preguiçoso, e lock/close/gerenciador de contexto.

`transport`/`session` são as válvulas de escape que a própria docstring de
`client.py` nomeia — um `_FakeSession` substitui `SessionManager`
(registrando `unlock()`/`lock()` do jeito que `session/test_manager.py`
substitui `enroll()`), então estes testes exercitam o próprio `Diagnos`: o
que ele lê direto do token, o que ele adia até um keyring ser de fato
necessário, e o que `lock()`/`close()`/o gerenciador de contexto tocam ou
não. O que `Diagnos` constrói quando quem chama *não* passa
`transport`/`session` mora em `test_client_wiring.py`, um arquivo separado
seguindo a própria convenção do pacote de ~400 linhas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from _tokens import parsed

from diagnos.client import Diagnos
from diagnos.crypto.secure import SecretBox
from diagnos.errors import SessionExpiredError
from diagnos.models import ExamRecord, ExamSummary, PatientRecord, PatientSummary
from diagnos.resources.drives import Drives
from diagnos.resources.exams import Exams
from diagnos.resources.patients import Patients
from diagnos.session.keyring import Keyring, SessionKeys
from diagnos.transport.config import Settings
from diagnos.trust.group_keys import GroupKey


def _settings(**overrides: Any) -> Settings:
    """🇺🇸 `Settings` with a valid token for `ws_1`, everything else overridable.

    🇧🇷 `Settings` com um token válido para `ws_1`, o resto sobrescrevível.
    """
    return Settings(token=parsed("ws_1"), **overrides)


class _FakeTransport:
    """🇺🇸 Records whether `close()` ran; nothing here ever needs to send a request.

    🇧🇷 Registra se `close()` rodou; nada aqui precisa mandar uma requisição.
    """

    def __init__(self) -> None:
        """🇺🇸 Starts open. 🇧🇷 Começa aberto."""
        self.closed = False

    def close(self) -> None:
        """🇺🇸 Marks itself closed. 🇧🇷 Marca-se como fechado."""
        self.closed = True


def _fresh_keyring(*, group_ids: tuple[str, ...] = ("sg1",)) -> Keyring:
    """🇺🇸 A `Keyring` valid far into the future, holding one key per `group_ids`.

    🇧🇷 Um `Keyring` válido bem no futuro, com uma chave por `group_ids`.
    """
    session = SessionKeys(
        session_id="sess_1",
        sign_key=SecretBox.from_bytes(bytearray(b"\x01" * 32)),
        enc_key=SecretBox.from_bytes(bytearray(b"\x02" * 32)),
        expires_at=9_999_999_999,
    )
    return Keyring(
        session=session,
        group_keys={name: GroupKey(name, 1, f"key_{name}", SecretBox.random(32)) for name in group_ids},
    )


@dataclass
class _FakeSession:
    """🇺🇸 A `SessionManager` stand-in: mirrors its `keyring`/`unlock`/`lock`/`session_keys` shape exactly.

    🇧🇷 Um substituto de `SessionManager`: espelha exatamente a forma de `keyring`/`unlock`/`lock`/`session_keys`.
    """

    _keyring: Keyring | None = field(default=None)
    unlock_calls: int = 0
    lock_calls: int = 0

    @property
    def keyring(self) -> Keyring:
        """🇺🇸 Same contract as `SessionManager.keyring`: raises without a live session.

        🇧🇷 Mesmo contrato de `SessionManager.keyring`: lança sem sessão viva.
        """
        if self._keyring is None:
            raise SessionExpiredError("no live session")
        return self._keyring

    def unlock(self) -> Keyring:
        """🇺🇸 Counts the call; builds a fresh keyring only the first time. 🇧🇷 Conta a chamada; só cria na 1ª vez."""
        self.unlock_calls += 1
        if self._keyring is None:
            self._keyring = _fresh_keyring()
        return self._keyring

    def lock(self) -> None:
        """🇺🇸 Counts the call and drops the keyring. 🇧🇷 Conta a chamada e descarta o keyring."""
        self.lock_calls += 1
        self._keyring = None

    def session_keys(self) -> SessionKeys | None:
        """🇺🇸 The mirror of `SessionManager.session_keys`: `None`, never a raise. 🇧🇷 O espelho de `session_keys`."""
        return self._keyring.session if self._keyring is not None else None


# -- identity properties -------------------------------------------------------


def test_identity_properties_read_from_the_token_without_unlocking() -> None:
    """🇺🇸 `workspace_id`/`key_id`/`identity`/`token_source` never touch the session.

    🇧🇷 `workspace_id`/`key_id`/`identity`/`token_source` nunca tocam a sessão.
    """
    settings, session = _settings(), _FakeSession()
    vault = Diagnos(settings=settings, transport=_FakeTransport(), session=session)
    assert settings.token is not None
    assert (vault.workspace_id, vault.key_id) == ("ws_1", settings.token.key_id)
    assert (vault.identity, vault.token_source) == (settings.token.identity, "test")
    assert session.unlock_calls == 0


def test_security_groups_is_empty_before_unlock_and_populated_after() -> None:
    """🇺🇸 `[]` while the session has no live keyring; the group ids once it does.

    🇧🇷 `[]` enquanto a sessão não tem keyring vivo; os ids de grupo assim que tem.
    """
    session = _FakeSession()
    vault = Diagnos(settings=_settings(), transport=_FakeTransport(), session=session)
    assert vault.security_groups == []

    session.unlock()

    assert vault.security_groups == ["sg1"]


# -- lazy keyring access -------------------------------------------------------


def test_the_first_use_of_the_keys_unlocks_the_session() -> None:
    """🇺🇸 The key chain asks the session, which unlocks (`unlock()` itself costs nothing when one is live).

    🇧🇷 A cadeia de chaves pede à sessão, que desbloqueia (o próprio `unlock()` não custa nada com uma viva).
    """
    session = _FakeSession()
    vault = Diagnos(settings=_settings(), transport=_FakeTransport(), session=session)
    assert session.unlock_calls == 0

    keyring = vault._keys.keyring()  # noqa: SLF001 — the lazy-unlock path under test

    assert session.unlock_calls == 1
    assert vault._keys.keyring() is keyring is session.keyring  # noqa: SLF001


# -- lazily built resources -----------------------------------------------------


def test_patients_exams_drives_are_built_once_and_cached() -> None:
    """🇺🇸 Each of `patients`/`exams`/`drives` is the exact same object on every access.

    🇧🇷 Cada um de `patients`/`exams`/`drives` é o mesmo objeto exato em todo acesso.
    """
    vault = Diagnos(settings=_settings(), transport=_FakeTransport(), session=_FakeSession())

    assert isinstance(vault.patients, Patients)
    assert vault.patients is vault.patients
    assert isinstance(vault.exams, Exams)
    assert vault.exams is vault.exams
    assert isinstance(vault.drives, Drives)
    assert vault.drives is vault.drives


def test_patients_and_exams_wire_the_right_resource_models_and_time_precision() -> None:
    """🇺🇸 `patients`/`exams` carry their own resource name, record/summary models, and the settings' precision.

    🇧🇷 `patients`/`exams` carregam o próprio nome de recurso, modelos de registro/resumo, e a precisão de settings.
    """
    vault = Diagnos(settings=_settings(time_precision="day"), transport=_FakeTransport(), session=_FakeSession())

    patients_engine = vault.patients._documents  # noqa: SLF001 — asserting the private wiring itself
    assert patients_engine._resource == "patients"  # noqa: SLF001
    assert patients_engine._record_model is PatientRecord  # noqa: SLF001
    assert patients_engine._summary_model is PatientSummary  # noqa: SLF001
    assert vault.patients._time_precision == "day"  # noqa: SLF001

    exams_engine = vault.exams._documents  # noqa: SLF001
    assert exams_engine._resource == "exams"  # noqa: SLF001
    assert exams_engine._record_model is ExamRecord  # noqa: SLF001
    assert exams_engine._summary_model is ExamSummary  # noqa: SLF001
    assert vault.exams._time_precision == "day"  # noqa: SLF001


def test_drives_is_wired_to_the_same_workspace() -> None:
    """🇺🇸 `vault.drives` targets the workspace's own `/nodes` base path.

    🇧🇷 `vault.drives` mira o próprio path base `/nodes` do workspace.
    """
    vault = Diagnos(settings=_settings(), transport=_FakeTransport(), session=_FakeSession())
    assert vault.drives._nodes._base == "/api/external/v1/workspaces/ws_1/nodes"  # noqa: SLF001


# -- unlock / lock / close / context manager -----------------------------------


def test_unlock_and_lock_delegate_to_the_session() -> None:
    """🇺🇸 `vault.unlock()`/`vault.lock()` are thin delegations to the session.

    🇧🇷 `vault.unlock()`/`vault.lock()` são delegações diretas à sessão.
    """
    session = _FakeSession()
    vault = Diagnos(settings=_settings(), transport=_FakeTransport(), session=session)

    keyring = vault.unlock()
    assert session.unlock_calls == 1
    assert keyring is session.keyring

    vault.lock()
    assert session.lock_calls == 1


def test_close_closes_the_transport_and_never_locks() -> None:
    """🇺🇸 `close()` closes the transport; it must not end the session.

    🇧🇷 `close()` fecha o transporte; não pode encerrar a sessão.
    """
    transport = _FakeTransport()
    session = _FakeSession()
    vault = Diagnos(settings=_settings(), transport=transport, session=session)

    vault.close()

    assert transport.closed is True
    assert session.lock_calls == 0


def test_context_manager_unlocks_on_enter_and_closes_without_locking_on_exit() -> None:
    """🇺🇸 `with Diagnos(...)` unlocks on entry and closes — but does not lock — on exit.

    🇧🇷 `with Diagnos(...)` desbloqueia na entrada e fecha — mas não trava — na saída.
    """
    transport = _FakeTransport()
    session = _FakeSession()

    with Diagnos(settings=_settings(), transport=transport, session=session) as vault:
        assert session.unlock_calls == 1
        assert vault.security_groups == ["sg1"]

    assert transport.closed is True
    assert session.lock_calls == 0
