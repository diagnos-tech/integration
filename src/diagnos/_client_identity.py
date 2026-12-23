"""🇺🇸 Which token `Diagnos` runs as: resolving it, and the identity properties.

Kept apart from `client.py` so the client stays the wiring of layers.

🇧🇷 Com qual token a `Diagnos` roda: resolvê-lo, e as propriedades de identidade.

Separado de `client.py` para o client continuar sendo a ligação das camadas.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

from diagnos._whoami import Whoami
from diagnos.errors import ConfigError
from diagnos.transport.config import Settings
from diagnos.transport.service_token import DiagnosToken
from diagnos.transport.token_sources import NOT_CONFIGURED

if TYPE_CHECKING:
    from diagnos.session.keyring import Keyring

TokenLike = DiagnosToken | str
"""🇺🇸 A parsed token, or its text (`dgn_sk2_…`). 🇧🇷 Um token lido, ou o texto dele (`dgn_sk2_…`)."""


def resolve_settings(settings: Settings | None, token: TokenLike | None) -> Settings:
    """🇺🇸 An explicit `token` replaces only the identity; everything else comes from `settings` or the environment.

    A caller passing a token is choosing *which identity* to use, not opting
    out of `vault_url`, `time_precision` or the OpenBao configuration.

    🇧🇷 Um `token` explícito substitui só a identidade; o resto vem de `settings` ou do ambiente.

    Quem passa um token está escolhendo *qual identidade* usar, não saindo de
    `vault_url`, `time_precision` ou da configuração do OpenBao.
    """
    if settings is None:
        return Settings.from_env(token=token)
    if token is None:
        return settings
    try:
        found = token if isinstance(token, DiagnosToken) else DiagnosToken.parse(token, source="token=")
    finally:
        # 🇺🇸 No frame of the SDK keeps the text past this point. 🇧🇷 Nenhum quadro do SDK guarda o texto daqui em diante.
        del token
    return dataclasses.replace(settings, token=found)


def resolve_identity(settings: Settings) -> DiagnosToken:
    """🇺🇸 The token, or a `ConfigError` saying where to put one. 🇧🇷 O token, ou um `ConfigError` dizendo onde pôr um."""
    if settings.token is None:
        raise ConfigError(NOT_CONFIGURED)
    return settings.token


class IdentityView:
    """🇺🇸 The identity properties of `Diagnos`, read from the token it runs as.

    🇧🇷 As propriedades de identidade da `Diagnos`, lidas do token com que ela roda.
    """

    _identity: DiagnosToken

    def _keyring_provider(self) -> Keyring:
        """🇺🇸 The live keyring, unlocking on first use — `Diagnos` implements it. 🇧🇷 A `Diagnos` o implementa."""
        raise NotImplementedError

    def whoami(self) -> Whoami:
        """🇺🇸 Proves the token against the vault — a session opens only if both signatures verify — and says who it is.

        `diagnos login` calls this before storing a token: a revoked key, a
        wrong workspace, a trust log that does not check out or a skewed clock
        fails here, with the fix in the message, instead of on the first real
        command.

        🇧🇷 Prova o token contra o cofre — uma sessão só abre se as duas assinaturas conferirem — e diz quem ele é.

        O `diagnos login` chama isto antes de guardar um token: uma chave
        revogada, um workspace errado, um log de confiança que não confere ou
        um relógio fora falham aqui, com a correção na mensagem, em vez de no
        primeiro comando de verdade.
        """
        keyring = self._keyring_provider()
        return Whoami(
            identity=self.identity,
            key_id=self.key_id,
            workspace_id=self.workspace_id,
            token_source=self.token_source,
            security_groups=keyring.security_group_ids,
            session_expires_at=keyring.session.expires_at,
        )

    @property
    def workspace_id(self) -> str:
        """🇺🇸 The workspace this token belongs to. 🇧🇷 O workspace a que este token pertence."""
        return self._identity.workspace_id

    @property
    def key_id(self) -> str:
        """🇺🇸 The key an admin rotates or revokes (`svc_<hex>`). 🇧🇷 A chave que um admin gira ou revoga."""
        return self._identity.key_id

    @property
    def identity(self) -> str:
        """🇺🇸 `svc_<hex>@<workspace_id>.diagnos.health`, as the panel shows it. 🇧🇷 Como o painel mostra."""
        return self._identity.identity

    @property
    def token_source(self) -> str:
        """🇺🇸 Where the token was read from: `DIAGNOS_TOKEN`, `keyring`, `OpenBao …`, `token=`.

        🇧🇷 De onde o token foi lido: `DIAGNOS_TOKEN`, `keyring`, `OpenBao …`, `token=`.
        """
        return self._identity.source
