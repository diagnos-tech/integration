"""🇺🇸 The sandbox every runnable doc snippet runs in: the real SDK, an in-memory vault, nothing else faked.

`from diagnos import Diagnos; Diagnos()` inside a snippet is the real class
doing the real work — token parsing, the session opened with the token's
hybrid signature, sealing and opening every record and file in the Rust
enclave. Only the network is replaced: the two `httpx` clients
`VaultTransport` would open are swapped for `httpx.MockTransport`s that
answer from `FakeVault`, the SDK's own test double of the vault and R2
(`apps/sdk/tests/resources/vault_double/`), plus the token's session and
trust routes (`apps/sdk/tests/_token_vault.py`), where a signed log commits
to the keys of the groups `sg_oncology` and `sg_radiology` and everything
is sealed to the token for real.

The working directory is a fresh temporary folder holding the files the
guides upload (`FIXTURES`), the environment carries a sandbox
`DIAGNOS_TOKEN` (an all-zero seed: obviously not a secret), and the
system keyring is out of reach — so a snippet reads exactly like production
code and never touches the machine's own token.

🇧🇷 O sandbox em que todo snippet executável da doc roda: o SDK de verdade, um cofre em memória, nada mais falso.

`from diagnos import Diagnos; Diagnos()` dentro de um snippet é a classe de
verdade fazendo o trabalho de verdade — leitura do token, a sessão aberta com
a assinatura híbrida do token, selar e abrir todo registro e arquivo no
enclave Rust. Só a rede é trocada: os dois clients `httpx` que o
`VaultTransport` abriria viram `httpx.MockTransport`s que respondem a partir
do `FakeVault`, o duplo de teste do próprio SDK para o cofre e o R2
(`apps/sdk/tests/resources/vault_double/`), mais as rotas de sessão e de
confiança do token (`apps/sdk/tests/_token_vault.py`), onde um log assinado
se compromete com as chaves dos grupos `sg_oncology` e `sg_radiology` e tudo
é selado para o token de verdade.

O diretório de trabalho é uma pasta temporária nova com os arquivos que os
guias sobem (`FIXTURES`), o ambiente carrega um `DIAGNOS_TOKEN` de sandbox
(uma semente toda zero: obviamente não é segredo), e o chaveiro do
sistema fica fora de alcance — então um snippet se lê exatamente como código
de produção e nunca toca o token da própria máquina.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest import mock

import httpx

import diagnos.client
from diagnos.transport.http import VaultTransport

from .output import REPO_ROOT

# 🇺🇸 The SDK's vault double lives with its tests, outside any package; this is the one place that reaches it.
# 🇧🇷 O duplo do cofre do SDK mora com os testes, fora de pacote; este é o único lugar que o alcança.
_SDK_TESTS = REPO_ROOT / "apps" / "sdk" / "tests"
sys.path[:0] = [str(_SDK_TESTS), str(_SDK_TESTS / "resources")]
from _token_vault import SessionVault  # noqa: E402
from _trust_world import TrustWorld  # noqa: E402

from vault_double import VAULT_URL, WORKSPACE_ID, FakeVault  # noqa: E402

GRANTED_GROUPS = ("sg_oncology", "sg_radiology")
FIXTURES: dict[str, bytes] = {
    "scans/IM-0001.dcm": b"DICM" + bytes(128),
    "scans/IM-0002.dcm": b"DICM" + bytes(256),
    "photo.jpg": b"\xff\xd8\xff\xe0" + bytes(64),
    "report.pdf": b"%PDF-1.7\n" + bytes(64),
}
_SESSION_SECONDS = 3600


class SandboxVault:
    """🇺🇸 `FakeVault` plus the token's session and trust routes, all of one freshly founded workspace.

    🇧🇷 `FakeVault` mais as rotas de sessão e de confiança do token, tudo de um workspace recém-fundado.
    """

    def __init__(self) -> None:
        """🇺🇸 An empty workspace with two granted groups. 🇧🇷 Um workspace vazio com dois grupos concedidos."""
        self.documents = FakeVault()
        world = TrustWorld(WORKSPACE_ID, GRANTED_GROUPS, seed=bytes(32))
        self.token_text = world.token_text
        self.sessions = SessionVault(world)

    def handle_api(self, request: httpx.Request) -> httpx.Response:
        """🇺🇸 Session and trust here; the rest goes to `FakeVault`. 🇧🇷 Sessão e confiança aqui; o resto, ao duplo."""
        self.sessions.expires_at = int(time.time()) + _SESSION_SECONDS
        return self.sessions.handle(request) or self.documents.handle_api(request)


def _transport_factory(vault: SandboxVault) -> Any:
    """🇺🇸 Stands in for `VaultTransport` inside `diagnos.client`: the real class, mock clients injected.

    🇧🇷 Substitui `VaultTransport` dentro de `diagnos.client`: a classe de verdade, com clients falsos injetados.
    """

    def build(*args: Any, **kwargs: Any) -> VaultTransport:
        """🇺🇸 What `Diagnos` passes, plus the two mock clients. 🇧🇷 O que o `Diagnos` passa, mais os dois clients."""
        api = httpx.Client(transport=httpx.MockTransport(vault.handle_api), base_url=VAULT_URL)
        storage = httpx.Client(transport=httpx.MockTransport(vault.documents.handle_storage))
        return VaultTransport(*args, client=api, storage_client=storage, **kwargs)

    return build


def _no_keyring() -> object:
    """🇺🇸 `keyring`'s "no keyring": a snippet never reads the machine's own token. 🇧🇷 Nunca o token da máquina."""
    from keyring.backends import fail

    return fail.Keyring()  # type: ignore[no-untyped-call]


@contextlib.contextmanager
def sandbox() -> Iterator[SandboxVault]:
    """🇺🇸 Everything a snippet needs, undone on exit: environment, working directory, the patched transport.

    `DIAGNOS_HARDEN_PROCESS=0` keeps the checking process debuggable: the
    hardening itself is the enclave's business, not the docs'.

    🇧🇷 Tudo que um snippet precisa, desfeito na saída: ambiente, diretório de trabalho, o transporte trocado.

    `DIAGNOS_HARDEN_PROCESS=0` mantém o processo que checa depurável: o
    hardening em si é assunto do enclave, não da doc.
    """
    vault = SandboxVault()
    with (
        tempfile.TemporaryDirectory(prefix="diagnos-docs-") as workdir,
        mock.patch.dict(os.environ),
        mock.patch.object(diagnos.client, "VaultTransport", _transport_factory(vault)),
        mock.patch("keyring.get_keyring", _no_keyring),
    ):
        for key in [key for key in os.environ if key.startswith(("DIAGNOS_", "OPENBAO_"))]:
            del os.environ[key]
        os.environ.update(
            {"DIAGNOS_TOKEN": vault.token_text, "DIAGNOS_VAULT_URL": VAULT_URL, "DIAGNOS_HARDEN_PROCESS": "0"}
        )
        for name, content in FIXTURES.items():
            (Path(workdir) / name).parent.mkdir(parents=True, exist_ok=True)
            (Path(workdir) / name).write_bytes(content)
        with contextlib.chdir(workdir):
            yield vault
