"""🇺🇸 `SessionManager` over a real transport: open, renew in place, reopen without a person, and full teardown.

The vault behind it (`_token_vault.Bench`) seals real sessions and signs a
real trust log, so nothing here is a mock of the crypto; what these tests
look at is the orchestration.

🇧🇷 `SessionManager` sobre um transporte de verdade: abrir, renovar no lugar, reabrir sem pessoa, e desmonte completo.

O cofre por trás (`_token_vault.Bench`) sela sessões de verdade e assina um
log de confiança de verdade, então nada aqui é mock da criptografia; o que
estes testes olham é a orquestração.
"""

from __future__ import annotations

import httpx
import pytest
from _token_vault import Bench, failure

from diagnos.errors import AuthenticationError, DiagnosPermissionError, SessionExpiredError
from diagnos.session.manager import SessionManager
from diagnos.transport.config import Settings


def _calls(bench: Bench, name: str) -> int:
    """🇺🇸 How many calls the vault got on `name`. 🇧🇷 Quantas chamadas o cofre recebeu em `name`."""
    return sum(name in call for call in bench.vault.calls)


def test_unlock_opens_once_and_hands_back_the_live_keyring() -> None:
    """🇺🇸 A second `unlock()` with a live session costs nothing. 🇧🇷 Um segundo, com sessão viva, não custa nada."""
    bench = Bench()
    keyring = bench.unlock()
    calls = list(bench.vault.calls)

    assert bench.unlock() is keyring is bench.manager.keyring
    assert bench.vault.calls == calls
    assert bench.vault.opened == 1


def test_an_expired_session_is_renewed_in_place() -> None:
    """🇺🇸 Past the 60 s margin there is no usable session; `unlock()` renews the same `Keyring` and wipes the old keys.

    🇧🇷 Passada a margem de 60 s não há sessão aproveitável; `unlock()` renova o mesmo `Keyring` e apaga as antigas.
    """
    now = {"t": 0.0}
    bench = Bench(now=lambda: now["t"])
    bench.vault.expires_at = 1_000
    keyring = bench.unlock()
    old = keyring.session
    assert bench.manager.session_keys() is old

    now["t"] = 999.0
    assert bench.manager.session_keys() is None
    with pytest.raises(SessionExpiredError):
        _ = bench.manager.keyring

    bench.vault.expires_at = 5_000
    assert bench.unlock() is keyring
    assert old.sign_key.is_wiped
    assert keyring.session.session_id == "ses_2"


def test_lock_tells_the_vault_and_wipes_everything_but_the_token() -> None:
    """🇺🇸 The session route's `/lock`, then no key left; the token stays, so `unlock()` works again.

    🇧🇷 O `/lock` da rota de sessão, depois nenhuma chave sobra; o token fica, então `unlock()` volta a funcionar.
    """
    bench = Bench()
    keyring = bench.unlock()
    boxes = [keyring.session.sign_key, keyring.session.enc_key, *(k.key for k in keyring.group_keys.values())]

    bench.manager.lock()

    assert bench.vault.locked == 1
    assert all(box.is_wiped for box in boxes)
    assert bench.manager.session_keys() is None
    with pytest.raises(SessionExpiredError):
        _ = bench.manager.keyring
    assert bench.world.token.is_wiped is False
    assert bench.unlock().session.session_id == "ses_2"


def test_lock_ends_the_session_locally_even_when_the_vault_is_down() -> None:
    """🇺🇸 A failing `/lock` never keeps a key alive. 🇧🇷 Um `/lock` que falha nunca mantém uma chave viva."""
    bench = Bench()
    keyring = bench.unlock()

    def down(_request: httpx.Request) -> httpx.Response:
        """🇺🇸 No network. 🇧🇷 Sem rede."""
        raise httpx.ConnectError("network is down")

    bench.tamper = down
    bench.manager.lock()

    assert keyring.session.sign_key.is_wiped
    assert bench.manager.session_keys() is None


def test_lock_before_any_unlock_asks_nothing_of_the_vault() -> None:
    """🇺🇸 No session, nothing to end. 🇧🇷 Sem sessão, nada a encerrar."""
    bench = Bench()
    bench.manager.lock()
    assert bench.vault.calls == []
    with pytest.raises(SessionExpiredError):
        _ = bench.manager.keyring


def test_a_failed_unlock_leaves_nothing_behind() -> None:
    """🇺🇸 The session opened but the trust log was refused: no half-open manager. 🇧🇷 Nada de gerente meio aberto."""
    bench = Bench()
    bench.tamper = lambda r: failure("Forbidden", 403) if r.url.path.endswith("/member-keys") else None
    with pytest.raises(DiagnosPermissionError):
        bench.unlock()
    assert bench.manager.session_keys() is None
    assert bench.manager.reopen() is False


def test_a_session_the_vault_lost_is_reopened_and_the_call_retried_once() -> None:
    """🇺🇸 `SessionNotFound` → a new session, same group keys, one retry; a vault that keeps losing it is an error.

    🇧🇷 `SessionNotFound` → sessão nova, mesmas chaves de grupo, uma retentativa; um cofre que segue perdendo é erro.
    """
    bench = Bench()
    keyring = bench.unlock()
    group_key = keyring.group_key("sg1")
    lost = {"times": 1, "calls": 0}

    def forgetful(request: httpx.Request) -> httpx.Response | None:
        """🇺🇸 Forgets the session `times` times. 🇧🇷 Esquece a sessão `times` vezes."""
        if not request.url.path.endswith("/patients"):
            return None
        lost["calls"] += 1
        if lost["calls"] <= lost["times"]:
            return failure("SessionNotFound", 401)
        return httpx.Response(200, json={"success": True, "result": {"items": []}})

    bench.tamper = forgetful
    path = f"/api/external/v1/workspaces/{bench.world.workspace_id}/patients"

    assert bench.transport.get(path) == {"items": []}
    assert (lost["calls"], bench.vault.opened) == (2, 2)
    assert keyring.group_key("sg1") is group_key

    lost.update(times=9, calls=0)
    with pytest.raises(AuthenticationError, match="SessionNotFound"):
        bench.transport.get(path)
    assert lost["calls"] == 2


def test_the_process_is_hardened_once_and_only_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 `harden_process=True` runs it on the first `unlock()` and never again. 🇧🇷 Só no primeiro `unlock()`."""
    calls: list[int] = []
    monkeypatch.setattr("diagnos.session.manager.harden_process", lambda: calls.append(1) or {"ok": True})
    bench = Bench()
    bench.unlock()
    assert calls == []

    settings = Settings(token=bench.world.token, vault_url="https://vault.example.test", harden_process=True)
    bench.manager = SessionManager(settings, bench.world.token, bench.transport)
    bench.unlock()
    bench.manager.lock()
    bench.unlock()
    assert calls == [1]
