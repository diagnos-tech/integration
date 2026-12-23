"""🇺🇸 `_SendMixin`: build one signed request and send it.

`VaultTransport.request` calls `_send_once` once per loop iteration; it does
not need the retry loop itself, so pulling it out here is what keeps
`http.py` down to the loop and the public `get`/`post`/`put`/`request`
surface. It takes `self: _SendHost`, a structural `Protocol` naming just the
four attributes it touches — not `self: VaultTransport` itself, because mypy requires an
explicit self-type to be a *supertype* of the defining class, and
`VaultTransport` (which inherits this mixin) is the other way round: a
subtype of it.

🇧🇷 `_SendMixin`: monta uma requisição assinada e envia.

`VaultTransport.request` chama `_send_once` uma vez por volta do laço; ela não
precisa do próprio laço de retentativa, então tirá-la dali é o que mantém
`http.py` restrito ao laço e à superfície pública `get`/`post`/`put`/`request`.
Ela recebe `self: _SendHost`, um `Protocol` estrutural que só nomeia os
quatro atributos que ela toca — não `self: VaultTransport` em si, porque
o mypy exige que um self-type explícito seja um *supertipo* da classe que o
define, e `VaultTransport` (que herda este mixin) é o contrário disso: um
subtipo dele.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Protocol

import httpx

from diagnos.errors import SessionExpiredError
from diagnos.session.keyring import SessionKeys

from .message_signature import wire_target
from .service_token import DiagnosToken
from .signing import new_nonce, signature_headers
from .timesync import ClockSync

logger = logging.getLogger("diagnos")


class _SendHost(Protocol):
    """🇺🇸 What `_SendMixin` needs from `VaultTransport` — see the module docstring for why this is a `Protocol`.

    🇧🇷 O que `_SendMixin` precisa de `VaultTransport` — ver a docstring do módulo para o porquê de `Protocol`.
    """

    _client: httpx.Client
    _identity: DiagnosToken
    _session_keys: Callable[[], SessionKeys | None]
    _clock: ClockSync


class _SendMixin:
    """🇺🇸 The per-request half of `VaultTransport`: sign and send.

    🇧🇷 A metade por-requisição de `VaultTransport`: assinar e enviar.
    """

    def _send_once(
        self: _SendHost,
        method: str,
        path: str,
        *,
        query: Mapping[str, str | int | bool] | None,
        body: bytes,
        headers: Mapping[str, str],
        signed: bool,
    ) -> httpx.Response:
        """🇺🇸 Build one request (identity on every one, session HMAC if `signed`) and send it — no retry logic here.

        The identity headers go on *every* external request, `signed` or not:
        the token's signature is what proves which service account is calling,
        even before any session exists (opening one). `signed` only adds the
        session HMAC (`X-Signature-*`) on top, which ties a request to the E2EE
        session.

        🇧🇷 Monta uma requisição (identidade em toda uma, HMAC de sessão se `signed`) e envia — sem retentativa aqui.

        Os headers de identidade vão em *toda* requisição externa, `signed` ou
        não: a assinatura do token é o que prova qual conta de serviço chama,
        mesmo antes de existir sessão (ao abrir uma). `signed` só soma o HMAC
        de sessão (`X-Signature-*`) por cima, que amarra a requisição à sessão
        E2EE.
        """
        keys = self._session_keys() if signed else None
        if signed and keys is None:
            raise SessionExpiredError(
                "🇺🇸 no session keys available; call unlock() before making "
                " signed calls. "
                "🇧🇷 nenhuma chave de sessão disponível; chame unlock() antes "
                " de chamadas assinadas."
            )
        request = self._client.build_request(method, path, params=query, content=body, headers=dict(headers))
        target = wire_target(request.url.raw_path.decode("ascii"))
        request.url = request.url.copy_with(raw_path=target.encode("ascii"))
        if not self._clock.is_synced:
            self._clock.sync(self._client)
        request.headers.update(self._identity.request_headers(method, request.url, body, self._clock.now_seconds()))
        if keys is not None:
            sig_headers = signature_headers(
                keys.sign_key,
                method=method,
                url=request.url,
                body=body,
                timestamp=self._clock.now_seconds(),
                nonce=new_nonce(),
            )
            request.headers.update(sig_headers)
        return self._client.send(request)
