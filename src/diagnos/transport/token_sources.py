"""🇺🇸 Where the token comes from, in order — the environment first, then the stores.

1. an explicit `token=` / `--token`;
2. `DIAGNOS_TOKEN` — CI and ephemeral containers, where a secret arrives as
   an environment variable: it beats any store, so what a shell exports is
   always what runs;
3. the system keyring (`diagnos login`), only a backend that encrypts at
   rest, and only when the caller asks (`keyring=True`: the CLI, or
   `Settings.from_env()` on the real environment);
4. OpenBao, `<OPENBAO_PATH_PREFIX>/token`, when `OPENBAO_ADDR` is set — how
   a server (`diagnos-api`) gets it.

The text is passed straight from the mapping to `DiagnosToken.parse`: no frame here
keeps a copy of it.

🇧🇷 De onde o token vem, em ordem — o ambiente primeiro, depois os cofres.

1. um `token=` / `--token` explícito;
2. `DIAGNOS_TOKEN` — CI e containers efêmeros, onde um segredo chega como
   variável de ambiente: ele vence qualquer cofre, então o que um shell
   exporta é sempre o que roda;
3. o chaveiro do sistema (`diagnos login`), só backend que cifra em repouso,
   e só quando quem chama pede (`keyring=True`: a CLI, ou o
   `Settings.from_env()` no ambiente real);
4. o OpenBao, `<OPENBAO_PATH_PREFIX>/token`, quando `OPENBAO_ADDR` está
   definida — como um servidor (`diagnos-api`) o obtém.

O texto vai direto do mapeamento para `DiagnosToken.parse`: nenhum quadro daqui guarda
cópia dele.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Final

from diagnos.token_store import Keychain

from .service_token import ENV_VAR, DiagnosToken
from .token_text import PANEL

NOT_CONFIGURED: Final = (
    "🇺🇸 No diagnos token found. Run `diagnos login` (it keeps the token in the system keyring, or in OpenBao), "
    f"or set {ENV_VAR} in CI and containers. A workspace admin grants tokens ({PANEL}). "
    "🇧🇷 Nenhum token do diagnos encontrado. Rode `diagnos login` (ele guarda o token no chaveiro do sistema, ou "
    f"no OpenBao), ou defina {ENV_VAR} em CI e containers. Quem concede tokens é um admin do workspace ({PANEL})."
)


def _from_store(load: Callable[[], str | None], source: str) -> DiagnosToken | None:
    """🇺🇸 Parse what a store holds; the text leaves this frame before any error propagates.

    🇧🇷 Lê o que um cofre guarda; o texto sai deste quadro antes de qualquer erro propagar.
    """
    stored = load()
    if stored is None:
        return None
    try:
        return DiagnosToken.parse(stored, source=source)
    finally:
        del stored


def find_token(
    env: Mapping[str, str],
    *,
    vault_url: str,
    keychain: Keychain | None,
    openbao: Callable[[], str | None] | None,
    openbao_location: str = "OpenBao",
) -> DiagnosToken | None:
    """🇺🇸 Apply the order in the module docstring; `None` means nothing was configured.

    `keychain=None` skips the keyring; `openbao=None` skips OpenBao (no
    `OPENBAO_ADDR`).

    🇧🇷 Aplica a ordem da docstring do módulo; `None` significa que nada foi configurado.

    `keychain=None` pula o chaveiro; `openbao=None` pula o OpenBao (sem
    `OPENBAO_ADDR`).
    """
    if env.get(ENV_VAR):
        return DiagnosToken.parse(env[ENV_VAR], source=ENV_VAR)
    if keychain is not None and (found := _from_store(lambda: keychain.load(vault_url), "keyring")) is not None:
        return found
    return _from_store(openbao, openbao_location) if openbao is not None else None
