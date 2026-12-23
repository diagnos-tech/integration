"""🇺🇸 Turns CLI options into a live `Diagnos`.

`build_client` is the one seam every command calls through — and the one
seam `apps/cli/tests` monkeypatch to hand back a fake `Diagnos` that never
touches the network. The token comes from `--token`, `DIAGNOS_TOKEN`, the
system keyring (`diagnos login`) or OpenBao, in that order
(`diagnos/transport/token_sources.py`); a token taken from the environment
of an interactive terminal earns one hint towards `diagnos login`.

🇧🇷 Transforma opções da CLI numa `Diagnos` viva.

`build_client` é o único ponto por onde todo comando passa — e o único ponto
que `apps/cli/tests` faz monkeypatch para devolver uma `Diagnos` falsa que
nunca toca a rede. O token vem de `--token`, `DIAGNOS_TOKEN`, do chaveiro do
sistema (`diagnos login`) ou do OpenBao, nessa ordem
(`diagnos/transport/token_sources.py`); um token tirado do ambiente de um
terminal interativo ganha uma dica apontando para o `diagnos login`.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from rich.console import Console

from diagnos import Diagnos, Settings


@dataclass(frozen=True)
class CliOptions:
    """🇺🇸 The root `--json`/`--quiet`/`--vault-url`/`--token`/`--no-color` options, threaded through every command.

    🇧🇷 As opções de raiz `--json`/`--quiet`/`--vault-url`/`--token`/`--no-color`, passadas por todo comando.
    """

    json_output: bool = False
    quiet: bool = False
    vault_url: str | None = None
    token: str | None = None
    no_color: bool = False


_environment_hinted = False


def environment(options: CliOptions) -> dict[str, str]:
    """🇺🇸 The real environment with `--vault-url` on top. 🇧🇷 O ambiente de verdade com `--vault-url` por cima."""
    env = dict(os.environ)
    if options.vault_url is not None:
        env["DIAGNOS_VAULT_URL"] = options.vault_url
    return env


def build_client(options: CliOptions) -> Diagnos:
    """🇺🇸 Builds a new `Diagnos`; `--token`/`--vault-url` override the real environment on top of it.

    Routing overrides through `Settings.from_env` (instead of hand-building
    a `Settings`) mirrors what `Diagnos(token=...)` does: every other
    env var (`DIAGNOS_TIMEOUT_SECONDS`, `OPENBAO_*`) still applies exactly as
    it would without `--token`/`--vault-url` — a flag is choosing one token
    or endpoint, not opting out of the rest of the configuration. The CLI,
    unlike a library call on an explicit mapping, does look in the keyring.

    🇧🇷 Constrói a `Diagnos` desta invocação; `--token`/`--vault-url` sobrescrevem o ambiente de verdade.

    Rotear as sobrescritas por `Settings.from_env` (em vez de montar um
    `Settings` à mão) espelha o que `Diagnos(token=...)` faz:
    toda outra variável de ambiente (`DIAGNOS_TIMEOUT_SECONDS`, `OPENBAO_*`)
    continua valendo exatamente como valeria sem `--token`/`--vault-url` —
    uma flag está escolhendo um token ou um endpoint, não saindo do resto da
    configuração. A CLI, diferente de uma chamada de biblioteca sobre um
    mapeamento explícito, procura no chaveiro.
    """
    settings = Settings.from_env(environment(options), token=options.token, keyring=True)
    vault = Diagnos(settings=settings)
    hint_environment_token(vault.token_source, quiet=options.quiet)
    return vault


def hint_environment_token(source: str, *, quiet: bool) -> None:
    """🇺🇸 Once per run: a token from `DIAGNOS_TOKEN` in an interactive terminal belongs in the keyring.

    `DIAGNOS_TOKEN` is how CI and containers receive a secret; on a
    workstation it sits in the shell's environment (and often its history),
    where every process the user starts can read it.

    🇧🇷 Uma vez por execução: um token de `DIAGNOS_TOKEN` num terminal interativo deveria estar no chaveiro.

    `DIAGNOS_TOKEN` é como CI e containers recebem um segredo; numa estação
    de trabalho ele fica no ambiente do shell (e muitas vezes no histórico),
    onde todo processo que a pessoa sobe consegue lê-lo.
    """
    global _environment_hinted
    if _environment_hinted or quiet or source != "DIAGNOS_TOKEN":
        return
    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        return
    _environment_hinted = True
    Console(stderr=True, highlight=False).print(
        "[yellow]DIAGNOS_TOKEN is meant for CI and containers; on this machine `diagnos login` keeps the token in "
        "the system keyring (or OpenBao), out of the shell's environment.\n"
        "DIAGNOS_TOKEN é para CI e containers; nesta máquina o `diagnos login` guarda o token no chaveiro do "
        "sistema (ou no OpenBao), fora do ambiente do shell.[/yellow]"
    )
