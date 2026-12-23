"""🇺🇸 The token vectors through the Python wrappers, plus independent oracles and the copy's provenance.

`vectors/sdk-token-v2.json` is a verbatim copy of the monorepo's
`packages/security-module/test-vectors/sdk-token-v2.json`
(spec §3: "the SDK copies the same file and fails if it diverges"). The
Rust core runs it in `apps/sdk/native/tests/token_vectors.rs`; here the same
file goes through `DiagnosToken` and the session's AAD, and `cryptography`
recomputes the HKDF outputs on its own. With `DIAGNOS_MONOREPO` pointing at
a monorepo checkout, the copy is also compared with its source byte for byte.

🇧🇷 Os vetores do token pelos wrappers Python, mais oráculos independentes e a procedência da cópia.

`vectors/sdk-token-v2.json` é uma cópia literal do
`packages/security-module/test-vectors/sdk-token-v2.json` do
monorepo (spec §3: "o SDK copia o mesmo arquivo e reprova se divergir"). O
núcleo Rust o roda em `apps/sdk/native/tests/token_vectors.rs`; aqui o mesmo
arquivo passa pelo `DiagnosToken` e pelo AAD da sessão, e o `cryptography`
recalcula as saídas do HKDF por conta própria. Com `DIAGNOS_MONOREPO`
apontando para um checkout do monorepo, a cópia também é comparada com a
origem byte a byte.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from diagnos.crypto.hybrid import HYBRID_SEAL_INFO, HybridSealed
from diagnos.session.token_session import SESSION_AAD_PREFIX, session_aad
from diagnos.transport.service_token import DiagnosToken

from conftest import VECTORS

FILE = VECTORS / "sdk-token-v2.json"
DATA: dict[str, Any] = json.loads(FILE.read_text(encoding="utf-8"))
SOURCE = Path("packages/security-module/test-vectors")
"""🇺🇸 Where the reference keeps the files copied here verbatim. 🇧🇷 Onde a referência guarda os arquivos copiados."""
PUBLISHED = sorted(
    str(path.relative_to(VECTORS))
    for path in (FILE, VECTORS / "ed25519-strict.json", *(VECTORS / "envelope").glob("*.json"))
)


def test_constants_are_the_sdks() -> None:
    """🇺🇸 Prefix, AAD prefix and the frozen seal label agree with the reference. 🇧🇷 Constantes iguais à referência."""
    constants = DATA["constants"]
    assert constants["token_prefix"] == "dgn_sk2_"  # noqa: S105 — a format prefix, not a secret
    assert constants["signature_alg"] == "ed25519+ml-dsa-65"
    assert constants["session_seal_aad_prefix"] == SESSION_AAD_PREFIX
    assert constants["hybrid_seal_info"] == HYBRID_SEAL_INFO


@pytest.mark.parametrize("vector", DATA["vectors"], ids=[vector["name"] for vector in DATA["vectors"]])
def test_hkdf_outputs_match_an_independent_implementation(vector: dict[str, Any]) -> None:
    """🇺🇸 `cryptography`'s HKDF over the vector seed gives the reference's four outputs. 🇧🇷 HKDF independente."""
    seed = bytes.fromhex(vector["seed_hex"])
    for label, expected in vector["hkdf_output_hex"].items():
        derived = HKDF(
            algorithm=hashes.SHA256(),
            length=len(expected) // 2,
            salt=DATA["constants"]["hkdf_salt"].encode(),
            info=label.encode(),
        ).derive(seed)
        assert derived.hex() == expected, label


def test_the_session_seal_opens_with_the_tokens_pair_and_the_sdks_aad() -> None:
    """🇺🇸 The SDK's AAD string is the reference's, and the session comes out exactly.

    🇧🇷 A string de AAD do SDK é a da referência, e a sessão sai exatamente.
    """
    seal = DATA["seals"]["session"]
    token = DiagnosToken.parse(DATA["vectors"][0]["token"])
    assert session_aad(token.workspace_id, token.key_id) == seal["aad"]
    opened = token.keypair().open_session(HybridSealed.from_dict(seal["sealed"]), seal["aad"])
    plaintext = json.loads(seal["plaintext_utf8"])
    assert (opened.session_id, opened.expires_at) == (plaintext["session_id"], plaintext["expires_at"])


@pytest.mark.skipif(not os.environ.get("DIAGNOS_MONOREPO"), reason="DIAGNOS_MONOREPO not set · não definida")
@pytest.mark.parametrize("name", PUBLISHED)
def test_the_copies_are_byte_for_byte_the_monorepos_files(name: str) -> None:
    """🇺🇸 The vendored vectors equal the reference's current files. 🇧🇷 As cópias são iguais aos arquivos atuais."""
    source = Path(os.environ["DIAGNOS_MONOREPO"]) / SOURCE / name
    assert source.read_bytes() == (VECTORS / name).read_bytes()
