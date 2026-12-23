r"""🇺🇸 HTTP Message Signatures (RFC 9421), the closed profile the vault verifies — the token's proof of identity.

Every external request carries `Signature-Input`, `Signature` and, when it
has a body, `Content-Digest` (RFC 9530). The signature base is built exactly
as RFC 9421 §2.5 says: one `"component": value` line per covered component,
in the order `Signature-Input` lists them, then `"@signature-params"` — the
`Signature-Input` value without its label — joined by `\n`, no trailing
newline. The vault rebuilds the same string from the raw request, so every
choice below is fixed by the vault (`docs/PROTOCOL.md §2`), never "what
seems reasonable":

- covered components: `@method`, `@authority`, `@path`, `@query` only if there
  is a query string, `content-digest` only if there is a body;
- `@authority` is the host the request is sent to, lowercase, with the port
  only when it is not the scheme's default — so a request signed for one host
  is refused by any other;
- `@path` and `@query` are the bytes on the wire (`httpx.URL.raw_path`),
  still percent-encoded and in the order sent — never decoded or sorted;
- parameters in this order: `created`, `keyid` (`svc_<32 hex>` alone — the
  workspace comes from the route), `nonce` (16 random bytes, base64url),
  `alg="ed25519+ml-dsa-65"`;
- `Signature` is `ed25519(64) ‖ ml-dsa-65(3309)` over the same base, in
  standard base64; the vault requires both halves.

🇧🇷 HTTP Message Signatures (RFC 9421), o perfil fechado que o cofre verifica — a prova de identidade do token.

Toda requisição externa leva `Signature-Input`, `Signature` e, quando tem
corpo, `Content-Digest` (RFC 9530). A signature base é montada exatamente como
diz a RFC 9421 §2.5: uma linha `"componente": valor` por componente coberto,
na ordem em que o `Signature-Input` os lista, depois `"@signature-params"` — o
valor do `Signature-Input` sem o rótulo — unidas por `\n`, sem quebra de linha
final. O cofre remonta a mesma string a partir da requisição crua, então toda
escolha abaixo é fixada pelo cofre (`docs/PROTOCOL.md §2`), nunca
"o que parece razoável":

- componentes cobertos: `@method`, `@authority`, `@path`, `@query` só se
  houver query string, `content-digest` só se houver corpo;
- `@authority` é o host para onde a requisição vai, em minúsculas, com a porta
  só quando não é a padrão do esquema — então uma requisição assinada para um
  host é recusada por qualquer outro;
- `@path` e `@query` são os bytes do fio (`httpx.URL.raw_path`), ainda
  percent-encoded e na ordem enviada — nunca decodificados nem ordenados;
- parâmetros nesta ordem: `created`, `keyid` (só `svc_<32 hex>` — o
  workspace vem da rota), `nonce` (16 bytes aleatórios, base64url),
  `alg="ed25519+ml-dsa-65"`;
- `Signature` é `ed25519(64) ‖ ml-dsa-65(3309)` sobre a mesma base, em
  base64 padrão; o cofre exige as duas metades.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from collections.abc import Callable
from typing import Final

import httpx

from diagnos.crypto.encoding import b64url_encode

SIGNATURE_LABEL: Final = "diagnos"
# 🇺🇸 The WHATWG URL percent-encode sets (path, special-scheme query): what `new URL()` on the vault escapes.
# 🇧🇷 Os conjuntos de percent-encode da URL WHATWG (path, query especial): o que o `new URL()` do cofre escapa.
_PATH_SET: Final = frozenset(' "#<>`{}')
_QUERY_SET: Final = frozenset(" \"#<>'")
ALGORITHM: Final = "ed25519+ml-dsa-65"
# 🇺🇸 16 bytes matches the vault's own minimum (`docs/PROTOCOL.md §3`); more would
# just be a longer header for no extra uniqueness the OS RNG doesn't already give.
# 🇧🇷 16 bytes casa com o mínimo do próprio cofre (`docs/PROTOCOL.md §3`); mais seria
# só um header maior sem unicidade extra que o RNG do SO já não dê.
NONCE_BYTES = 16


def _b64(data: bytes) -> str:
    """🇺🇸 Standard base64 with padding — what RFC 8941 byte sequences use. 🇧🇷 base64 padrão com padding (RFC 8941)."""
    return base64.b64encode(data).decode("ascii")


def _escape(part: str, escaped: frozenset[str]) -> str:
    """🇺🇸 Escape controls, non-ASCII and `escaped`; `%XX` stay. 🇧🇷 Escapa controles, não ASCII e `escaped`."""
    return "".join(
        "".join(f"%{byte:02X}" for byte in char.encode("utf-8"))
        if ord(char) < 0x21 or ord(char) > 0x7E or char in escaped
        else char
        for char in part
    )


def wire_target(raw_path: str) -> str:
    """🇺🇸 The request target exactly as the vault's `new URL()` re-serializes it — sent *and* signed in this form.

    httpx leaves a few bytes raw that WHATWG URL escapes (a `'` in a query
    written into the path string becomes `%27` on the vault), and the vault
    signs over its own parse. Escaping them first makes the bytes on the wire
    and the bytes the vault reconstructs the same; already-escaped `%XX` are
    never touched, so nothing is decoded or double-encoded.

    🇧🇷 O alvo da requisição exatamente como o `new URL()` do cofre o re-serializa — enviado *e* assinado assim.

    O httpx deixa crus alguns bytes que a URL WHATWG escapa (um `'` numa query
    escrita na string do path vira `%27` no cofre), e o cofre assina sobre o
    próprio parse. Escapá-los antes faz os bytes no fio e os que o cofre
    remonta serem os mesmos; `%XX` já escapados nunca são tocados, então nada
    é decodificado nem codificado duas vezes.
    """
    path, separator, query = raw_path.partition("?")
    return _escape(path, _PATH_SET) + separator + _escape(query, _QUERY_SET)


def authority(url: httpx.URL) -> str:
    """🇺🇸 The host this request is signed for — the bytes httpx puts in `Host`, as the vault's `URL.host` reads them.

    `httpx.URL.netloc` is already lowercase, IDNA-encoded and without the
    scheme's default port, the normalization RFC 9421 §2.2.3 asks for.

    🇧🇷 O host para o qual esta requisição é assinada — os bytes que o httpx põe em `Host`, como o `URL.host` lê.

    O `httpx.URL.netloc` já vem em minúsculas, em IDNA e sem a porta padrão do
    esquema, a normalização que a RFC 9421 §2.2.3 pede.
    """
    return url.netloc.decode("ascii").lower()


def content_digest(body: bytes) -> str:
    """🇺🇸 The `Content-Digest` value (RFC 9530): `sha-256=:<base64>:`. 🇧🇷 O valor de `Content-Digest` (RFC 9530)."""
    return f"sha-256=:{_b64(hashlib.sha256(body).digest())}:"


def covered_components(*, has_query: bool, has_body: bool) -> tuple[str, ...]:
    """🇺🇸 `@method`, `@authority`, `@path`, then `@query`/`content-digest` only when present.

    🇧🇷 `@method`, `@authority`, `@path`, depois `@query`/`content-digest` só quando presentes.
    """
    components = ["@method", "@authority", "@path"]
    if has_query:
        components.append("@query")
    if has_body:
        components.append("content-digest")
    return tuple(components)


def signature_params(components: tuple[str, ...], *, created: int, keyid: str, nonce: str) -> str:
    """🇺🇸 The inner list plus parameters — `Signature-Input` without its label, and the last line of the base.

    🇧🇷 A lista interna mais os parâmetros — o `Signature-Input` sem rótulo, e a última linha da base.
    """
    inner = " ".join(f'"{component}"' for component in components)
    return f'({inner});created={created};keyid="{keyid}";nonce="{nonce}";alg="{ALGORITHM}"'


def signature_base(*, method: str, authority: str, path: str, query: str, digest: str | None, params: str) -> str:
    """🇺🇸 The exact string both algorithms sign (RFC 9421 §2.5); `query` without its `?`, empty when there is none.

    🇧🇷 A string exata que os dois algoritmos assinam (RFC 9421 §2.5); `query` sem o `?`, vazia quando não há.
    """
    lines = [f'"@method": {method.upper()}', f'"@authority": {authority}', f'"@path": {path}']
    if query:
        lines.append(f'"@query": ?{query}')
    if digest is not None:
        lines.append(f'"content-digest": {digest}')
    lines.append(f'"@signature-params": {params}')
    return "\n".join(lines)


def identity_headers(
    sign: Callable[[bytes], bytes],
    *,
    keyid: str,
    method: str,
    url: httpx.URL,
    body: bytes,
    created: int,
    nonce: str,
) -> dict[str, str]:
    """🇺🇸 `Signature-Input`, `Signature` and (with a body) `Content-Digest` for one request.

    `sign` is the token's hybrid signer: the seed never comes here.
    An empty body is "no body" — no digest, no `content-digest` component —
    which is how the vault reads a `GET` or a body-less `POST`.

    🇧🇷 `Signature-Input`, `Signature` e (com corpo) `Content-Digest` de uma requisição.

    `sign` é o assinador híbrido do token: a semente nunca chega aqui.
    Corpo vazio é "sem corpo" — sem digest, sem componente
    `content-digest` — que é como o cofre lê um `GET` ou um `POST` sem corpo.
    """
    path, _, query = url.raw_path.decode("ascii").partition("?")
    digest = content_digest(body) if body else None
    components = covered_components(has_query=bool(query), has_body=digest is not None)
    params = signature_params(components, created=created, keyid=keyid, nonce=nonce)
    base = signature_base(method=method, authority=authority(url), path=path, query=query, digest=digest, params=params)
    headers = {
        "Signature-Input": f"{SIGNATURE_LABEL}={params}",
        "Signature": f"{SIGNATURE_LABEL}=:{_b64(sign(base.encode('utf-8')))}:",
    }
    if digest is not None:
        headers["Content-Digest"] = digest
    return headers


def new_nonce(random: Callable[[int], bytes] = secrets.token_bytes) -> str:
    """🇺🇸 A fresh `(timestamp, nonce)` half: 16 random bytes, b64url.

    The vault treats `(timestamp, nonce)` as single-use (`409 ReplayDetected`
    on a byte-identical resend, `docs/PROTOCOL.md §3`), so every signed
    attempt — including retries — calls this again rather than reusing one.

    🇧🇷 Metade de um `(timestamp, nonce)` novo: 16 bytes aleatórios, b64url.

    O cofre trata `(timestamp, nonce)` como uso único (`409 ReplayDetected`
    num reenvio idêntico, `docs/PROTOCOL.md §3`), então toda tentativa
    assinada — inclusive retentativas — chama isto de novo em vez de reusar.
    """
    return b64url_encode(random(NONCE_BYTES))
