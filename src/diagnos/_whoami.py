"""🇺🇸 `Whoami`: what `Diagnos.whoami()` (and `diagnos whoami`) report once the vault accepted the token.

🇧🇷 `Whoami`: o que `Diagnos.whoami()` (e `diagnos whoami`) informam depois que o cofre aceitou o token.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Whoami:
    """🇺🇸 The token's identity and what the session opened with it was granted. Nothing in it is secret.

    🇧🇷 A identidade do token e o que a sessão aberta com ele recebeu. Nada aqui é segredo.
    """

    identity: str
    """🇺🇸 `svc_<hex>@<workspace_id>.diagnos.health`, as the panel shows it. 🇧🇷 Como o painel mostra."""
    key_id: str
    """🇺🇸 The key an admin rotates or revokes. 🇧🇷 A chave que um admin gira ou revoga."""
    workspace_id: str
    """🇺🇸 The workspace the token belongs to. 🇧🇷 O workspace a que o token pertence."""
    token_source: str
    """🇺🇸 Where the token was read from. 🇧🇷 De onde o token foi lido."""
    security_groups: list[str] = field(default_factory=list)
    """🇺🇸 The groups in the token's scope (their keys opened). 🇧🇷 Os grupos do escopo do token (chaves abertas)."""
    session_expires_at: int = 0
    """🇺🇸 When the session just opened expires, Unix seconds. 🇧🇷 Quando a sessão recém-aberta expira, em segundos."""
