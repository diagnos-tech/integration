"""🇺🇸 `context.py` itself — the one thing every other `apps/cli/tests` file monkeypatches away.

`build_client` never runs for real anywhere else in this suite
(`conftest.py`'s own docstring: every command test replaces it with a fake).
This file is where its real body gets exercised: the env-override merge,
where the token comes from, and the hint towards `diagnos login`.

🇧🇷 O próprio `context.py` — a única coisa que todo outro arquivo de
`apps/cli/tests` neutraliza com monkeypatch.

`build_client` nunca roda de verdade em nenhum outro lugar desta suíte (a
própria docstring do `conftest.py`: todo teste de comando o substitui por um
falso). Este arquivo é onde o corpo de verdade dele é exercitado: a fusão de
sobrescritas de ambiente, de onde vem o token, e a dica para o `diagnos login`.
"""

from __future__ import annotations

import keyring
import pytest

from diagnos import ConfigError
from diagnos.cli import context
from diagnos.cli.context import CliOptions

from .conftest import mint_token


def test_build_client_options_override_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 `--token`/`--vault-url` win over whatever `DIAGNOS_TOKEN`/`DIAGNOS_VAULT_URL` already say.

    🇧🇷 `--token`/`--vault-url` vencem o que `DIAGNOS_TOKEN`/`DIAGNOS_VAULT_URL` já diziam.
    """
    monkeypatch.setenv("DIAGNOS_TOKEN", mint_token("ws_from_env"))
    monkeypatch.delenv("DIAGNOS_VAULT_URL", raising=False)
    options = CliOptions(token=mint_token("ws_from_flag"), vault_url="https://vault.example.test")

    vault = context.build_client(options)

    assert vault.workspace_id == "ws_from_flag"


def test_build_client_falls_back_to_the_environment_without_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 With no `--token`/`--vault-url`, `build_client` reads exactly what `Settings.from_env()` would.

    🇧🇷 Sem `--token`/`--vault-url`, `build_client` lê exatamente o que `Settings.from_env()` leria.
    """
    monkeypatch.setenv("DIAGNOS_TOKEN", mint_token("ws_env_only"))
    monkeypatch.delenv("DIAGNOS_VAULT_URL", raising=False)

    vault = context.build_client(CliOptions())

    assert vault.workspace_id == "ws_env_only"


def test_the_cli_takes_the_token_from_the_environment_or_the_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 `DIAGNOS_TOKEN` needs no flag; `--token dgn_sk2_…` wins over it; the old variable is not read.

    🇧🇷 `DIAGNOS_TOKEN` não precisa de flag; `--token dgn_sk2_…` vence; a variável antiga não é lida.
    """
    monkeypatch.setenv("DIAGNOS_TOKEN", mint_token("ws_env"))
    vault = context.build_client(CliOptions())
    assert (vault.workspace_id, vault.token_source) == ("ws_env", "DIAGNOS_TOKEN")
    assert context.build_client(CliOptions(token=mint_token("ws_flag"))).workspace_id == "ws_flag"
    monkeypatch.delenv("DIAGNOS_TOKEN")
    monkeypatch.setenv("DIAGNOS_API_TOKEN", mint_token())
    with pytest.raises(ConfigError, match="No diagnos token found"):
        context.build_client(CliOptions())


def test_the_cli_reads_the_keyring_that_login_filled(monkeypatch: pytest.MonkeyPatch) -> None:
    """🇺🇸 Unlike a library call on a mapping, the CLI always looks in the system keyring.

    🇧🇷 Diferente de uma chamada de biblioteca sobre um mapeamento, a CLI sempre procura no chaveiro do sistema.
    """
    stored = {("diagnos", "https://vault.example.test"): mint_token("ws_stored")}
    namespace = {
        "__module__": "keyring.backends.macOS",
        "get_password": lambda self, service, user: stored.get((service, user)),
    }
    backend = type("Keyring", (), namespace)()
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    vault = context.build_client(CliOptions(vault_url="https://vault.example.test"))
    assert (vault.workspace_id, vault.token_source) == ("ws_stored", "keyring")


@pytest.mark.parametrize(("tty", "quiet", "hinted"), [(True, False, True), (False, False, False), (True, True, False)])
def test_a_token_from_the_environment_of_a_terminal_gets_one_hint(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tty: bool, quiet: bool, hinted: bool
) -> None:
    """🇺🇸 Interactive and not `--quiet`: one hint towards `diagnos login`, once per run; never in CI or scripts.

    🇧🇷 Interativo e sem `--quiet`: uma dica para o `diagnos login`, uma vez por execução; nunca em CI ou script.
    """
    monkeypatch.setattr(context, "_environment_hinted", False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: tty)
    monkeypatch.setattr("sys.stderr.isatty", lambda: tty)
    monkeypatch.setenv("DIAGNOS_TOKEN", mint_token())
    context.build_client(CliOptions(quiet=quiet))
    context.build_client(CliOptions(quiet=quiet))
    err = capsys.readouterr().err
    assert err.count("DIAGNOS_TOKEN is meant for CI and containers") == (1 if hinted else 0)
    context.hint_environment_token("keyring", quiet=False)
    assert capsys.readouterr().err == ""
