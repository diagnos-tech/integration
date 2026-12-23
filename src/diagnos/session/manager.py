"""🇺🇸 `SessionManager`: the one object that turns "I have a token" into "I have a live, usable session".

`open_token_session()` asks the vault for a session with the token's
signature; `VaultKeySource` follows the trust log and opens the group keys.
This module composes them into the lifecycle a caller wants: open, reopen when
the vault lost the session, and tear it all down cleanly on `lock()`. Nothing
is ever written to disk: a restart costs a few signed requests, and a revoked
token stops working at once, with no saved key outliving it.

🇧🇷 `SessionManager`: o objeto que transforma "eu tenho um token" em "eu tenho uma sessão viva e utilizável".

`open_token_session()` pede uma sessão ao cofre com a assinatura do token;
`VaultKeySource` segue o log de confiança e abre as chaves de grupo. Este
módulo os compõe no ciclo de vida que quem chama quer: abrir, reabrir quando o
cofre perdeu a sessão, e desmontar tudo direito no `lock()`. Nada é gravado em
disco: um reinício custa algumas requisições assinadas, e um token revogado
para na hora, sem chave salva que sobreviva a ele.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from diagnos.crypto.hybrid import HybridKeyPair
from diagnos.crypto.secure import harden_process, warn_if_unlocked
from diagnos.errors import SessionExpiredError
from diagnos.session.key_source import VaultKeySource
from diagnos.session.keyring import Keyring, SessionKeys
from diagnos.session.token_session import lock_path, open_token_session

# 🇺🇸 `diagnos.transport` eagerly imports `diagnos.session.keyring`, so importing any of its submodules at module
#    scope here would close an import cycle; these are only ever type hints.
# 🇧🇷 O `diagnos.transport` importa `diagnos.session.keyring` de forma antecipada, então importar qualquer submódulo
#    dele aqui no nível do módulo fecharia um ciclo; estes só são usados como type hint.
if TYPE_CHECKING:
    from diagnos.transport.config import Settings
    from diagnos.transport.http import VaultTransport
    from diagnos.transport.service_token import DiagnosToken

logger = logging.getLogger("diagnos")


class SessionManager:
    """🇺🇸 Orchestrates unlock, the live `Keyring`, and `lock()`.

    🇧🇷 Orquestra o unlock, o `Keyring` vivo, e o `lock()`.
    """

    def __init__(
        self,
        settings: Settings,
        token: DiagnosToken,
        transport: VaultTransport,
        *,
        now: Callable[[], float] = time.time,
    ) -> None:
        """🇺🇸 Nothing is asked of the vault until `unlock()`. 🇧🇷 Nada é pedido ao cofre até o `unlock()`."""
        self._settings = settings
        self._token = token
        self._transport = transport
        self._now = now
        self._keypair: HybridKeyPair | None = None
        self._keyring: Keyring | None = None
        # 🇺🇸 Outlives a session on purpose: it remembers how far the trust log was checked.
        # 🇧🇷 Sobrevive a uma sessão de propósito: ele lembra até onde o log de confiança foi conferido.
        self._source: VaultKeySource | None = None
        self._hardened = False

    @property
    def keyring(self) -> Keyring:
        """🇺🇸 The live `Keyring`, or `SessionExpiredError` if there is none or it has lapsed.

        Checking `is_valid` here, not just "is it set", is what stops a
        caller from silently signing requests with a session that is about
        to be rejected by the vault anyway — better to fail on the SDK side
        with a clear exception than to let `VaultTransport` turn it into a
        401 two layers down.

        🇧🇷 O `Keyring` vivo, ou `SessionExpiredError` se não houver um ou se
        ele tiver vencido.

        Conferir `is_valid` aqui, não só "está definido", é o que impede
        quem chama de assinar requisições em silêncio com uma sessão prestes
        a ser rejeitada pelo cofre de qualquer jeito — melhor falhar do lado
        do SDK com uma exceção clara do que deixar o `VaultTransport`
        transformar isso num 401 duas camadas abaixo.
        """
        if self._keyring is None or self.session_keys() is None:
            raise SessionExpiredError(
                "🇺🇸 no live session; call unlock() first. 🇧🇷 nenhuma sessão viva; chame unlock() primeiro."
            )
        return self._keyring

    def session_keys(self) -> SessionKeys | None:
        """🇺🇸 The provider `VaultTransport(session_keys=...)` expects: never raises, `None` when unusable.

        🇧🇷 O provedor que `VaultTransport(session_keys=...)` espera: nunca lança, `None` quando inutilizável.
        """
        if self._keyring is None:
            return None
        session = self._keyring.session
        return session if session.is_valid(now=int(self._now())) else None

    def _harden_once(self) -> None:
        """🇺🇸 Process hardening, right before the first secret exists, once per manager.

        Done here and not at import time: importing a library must never
        change process-wide state, but *unlocking* is the explicit moment
        the caller decides this process will hold clinical keys — the report
        (what took effect on this platform) goes to the debug log.

        🇧🇷 Hardening do processo, logo antes de o primeiro segredo existir, uma vez por manager.

        Feito aqui e não no import: importar uma biblioteca nunca deve mudar
        estado do processo inteiro, mas *desbloquear* é o momento explícito
        em que quem chama decide que este processo vai segurar chaves
        clínicas — o relatório (o que teve efeito nesta plataforma) vai para
        o log de debug.
        """
        if self._hardened or not self._settings.harden_process:
            return
        self._hardened = True
        logger.debug("process hardening: %s", harden_process())

    def unlock(self) -> Keyring:
        """🇺🇸 The live session if there is one; otherwise open one, follow the trust log and open the group keys.

        An expired session is renewed in place: whoever holds the `Keyring`
        keeps working, with the group keys brought up to date.

        🇧🇷 A sessão viva se houver uma; senão abre uma, segue o log de confiança e abre as chaves de grupo.

        Uma sessão vencida é renovada no lugar: quem segura o `Keyring` segue
        trabalhando, com as chaves de grupo atualizadas.
        """
        if self._keyring is not None and self.session_keys() is not None:
            return self._keyring
        self._harden_once()
        try:
            keyring = self._renewed()
            keyring.refresh()
        except BaseException:
            self._discard()
            raise
        warn_if_unlocked()
        return keyring

    def _renewed(self) -> Keyring:
        """🇺🇸 The keyring with a new session in it; the old session's keys are wiped.

        🇧🇷 O chaveiro com uma sessão nova dentro; as chaves da sessão velha são apagadas.
        """
        if self._keypair is None:
            self._keypair = self._token.keypair()
        session = open_token_session(self._transport, self._token, self._keypair)
        if self._keyring is not None:
            self._keyring.session.zeroize()
            self._keyring.session = session
            return self._keyring
        if self._source is None:
            self._source = VaultKeySource(self._transport, self._token)
        self._source.use_keypair(self._keypair)
        self._keyring = Keyring(session=session, source=self._source)
        return self._keyring

    def lock(self) -> None:
        """🇺🇸 Best-effort server-side end, then unconditional local teardown.

        The `session/lock` call is best-effort on purpose: a network error
        or an already-expired session (401) still means the caller's intent
        — "I am done with this session" — has to succeed locally. Zeroizing
        happens regardless of whether the server call did.

        🇧🇷 Encerramento do lado do servidor best-effort, depois desmonte
        local incondicional.

        A chamada a `session/lock` é best-effort de propósito: um erro de
        rede ou uma sessão já expirada (401) ainda significam que a intenção
        de quem chama — "terminei com esta sessão" — precisa dar certo
        localmente. A zeroização acontece independente da chamada ao
        servidor ter dado certo.
        """
        if self.session_keys() is not None:
            try:
                self._transport.post(lock_path(self._token.workspace_id), signed=True)
            except Exception:
                logger.debug("session/lock failed; ending the session locally anyway", exc_info=True)
        self._discard()

    def reopen(self) -> bool:
        """🇺🇸 After the vault lost the session (`SessionNotFound`): the token opens a new one, in place.

        One signed request, no human — so `VaultTransport` may retry the
        call once. The group keys stay: they belong to the token, not to the
        session. `False` when there is no session to replace.

        🇧🇷 Depois que o cofre perdeu a sessão (`SessionNotFound`): o token abre outra, no lugar.

        Uma requisição assinada, sem pessoa — então o `VaultTransport` pode
        repetir a chamada uma vez. As chaves de grupo ficam: são do token, não
        da sessão. `False` quando não há sessão a substituir.
        """
        if self._keyring is None:
            return False
        self._renewed()
        return True

    def _discard(self) -> None:
        """🇺🇸 Wipe the local session and the key pair. 🇧🇷 Apaga a sessão local e o par de chaves."""
        if self._keyring is not None:
            self._keyring.zeroize()
        if self._keypair is not None:
            self._keypair.zeroize()
        self._keyring = None
        self._keypair = None
