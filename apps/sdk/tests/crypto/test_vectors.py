"""🇺🇸 Every crypto primitive against the vectors the vault's own code generates (PROTOCOL is normative).

🇧🇷 Toda primitiva de cripto contra os vetores que o próprio código do cofre gera (o PROTOCOL é normativo).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from diagnos import _secure
from diagnos.crypto import labels
from diagnos.crypto.canonical import associated_data, body_digest, canonical
from diagnos.crypto.encoding import b64url_decode, b64url_encode
from diagnos.crypto.envelope import AeadEnvelope, Binding, derive
from diagnos.crypto.hkdf import hkdf_sha256
from diagnos.crypto.hybrid import HybridKeyPair, HybridSealed
from diagnos.crypto.secretstream import decrypt_bytes, decrypt_stream
from diagnos.crypto.secure import SecretBox
from diagnos.crypto.segments import decrypt_object, encrypt_segment, object_size, segment_count
from diagnos.errors import CryptoError

from conftest import VECTORS


def load_vector(name: str) -> dict[str, Any]:
    """🇺🇸 Reads and parses one `tests/vectors/<name>.json` file.

    🇧🇷 Lê e faz o parse de um arquivo `tests/vectors/<name>.json`.
    """
    parsed: dict[str, Any] = json.loads((VECTORS / f"{name}.json").read_text("utf-8"))
    return parsed


def box(hex_text: str) -> SecretBox:
    """🇺🇸 A vector's key, boxed. 🇧🇷 A chave de um vetor, numa caixa."""
    return SecretBox.from_bytes(bytes.fromhex(hex_text))


def test_hkdf_matches_vector() -> None:
    """🇺🇸 HKDF with and without salt gives the vault's bytes. 🇧🇷 HKDF com e sem salt dá os bytes do cofre."""
    vector = load_vector("aes_gcm_envelope")["hkdf"]
    ikm, salt = b64url_decode(vector["ikm_b64url"]), b64url_decode(vector["salt_b64url"])
    assert bytes(hkdf_sha256(ikm, vector["info"], 32, salt).reveal()) == b64url_decode(vector["okm_32_b64url"])
    assert bytes(hkdf_sha256(ikm, vector["info"], 32).reveal()) == b64url_decode(vector["okm_no_salt_b64url"])


@pytest.mark.parametrize("case", load_vector("envelope/canonical")["canonical"], ids=lambda case: case["purpose"])
def test_canonical_bytes(case: dict[str, Any]) -> None:
    """🇺🇸 Purpose, fields, accents and long fields encode alike. 🇧🇷 Propósito, campos, acentos e campos longos."""
    assert canonical(case["purpose"], *case["fields"]).hex() == case["bytes"]


def test_associated_data_bytes() -> None:
    """🇺🇸 The associated data carries `ad/` and the format version. 🇧🇷 A AD leva `ad/` e a versão do formato."""
    for case in load_vector("envelope/canonical")["ad"]:
        assert associated_data(case["purpose"], *case["fields"]).hex() == case["bytes"]


# 🇺🇸 The rows the SDK uses, by the vault's names: the function and the ids it takes from the vector's fields.
# 🇧🇷 As linhas que o SDK usa, pelos nomes do cofre: a função e os ids que ela tira dos campos do vetor.
_BINDINGS: dict[str, Any] = {
    "group-key-chain-wrap": lambda f: labels.group_key_chain(f[0], f[1], int(f[2]), f[3]),
    "patient-key-wrap": lambda f: labels.patient_key(f[0], f[1], f[2], int(f[3]), f[4]),
    "patient-summary": lambda f: labels.patient_summary(*f),
    "patient-record-content": lambda f: labels.patient_content(*f),
    "patient-record-draft": lambda f: labels.patient_draft(*f),
    "document-key-wrap": lambda f: labels.document_key(*f),
    "media-output-key-wrap": lambda f: labels.media_output_key(*f),
    "document-summary": lambda f: labels.document_summary(*f),
    "document-content": lambda f: labels.document_content(*f),
    "document-draft": lambda f: labels.document_draft(*f),
    "file-key-wrap/group": lambda f: labels.group_file_key(f[0], f[2], f[3], int(f[4]), f[5]),
    "file-key-wrap/patient": lambda f: labels.patient_file_key(f[0], f[2], f[3], f[4]),
    "file-metadata": lambda f: labels.file_metadata(*f),
    "file-content-stream": lambda f: labels.file_content(*f),
}
_ROWS: dict[str, dict[str, Any]] = {row["name"]: row for row in load_vector("envelope/derivations")["rows"]}


@pytest.mark.parametrize("name", list(_BINDINGS))
def test_binding_matches_the_vaults_row(name: str) -> None:
    """🇺🇸 Label, id order, padding, derived key and associated data of a row are the vault's.

    🇧🇷 Rótulo, ordem dos ids, preenchimento, chave derivada e AD de uma linha são os do cofre.
    """
    row = _ROWS[name]
    binding: Binding = _BINDINGS[name](row["ad_fields"])
    assert (binding.label, binding.padding) == (row["label"], row["padding"])
    assert canonical(f"kdf/{binding.label}", *binding.kdf_fields).hex() == row["kdf_input"]
    assert bytes(binding.key(box(row["parent_material"])).reveal()).hex() == row["derived"]
    assert binding.ad().hex() == row["ad"]


@pytest.mark.parametrize("name", ["record-sse-c/patient", "record-sse-c/document", "file-sse-c"])
def test_storage_keys_match_the_vaults_row(name: str) -> None:
    """🇺🇸 The SSE-C keys are the vault's. 🇧🇷 As chaves de SSE-C são as do cofre."""
    row = _ROWS[name]
    function = labels.file_sse_c if name == "file-sse-c" else labels.record_sse_c
    key = function(box(row["parent_material"]), *row["kdf_fields"])
    assert bytes(key.reveal()).hex() == row["derived"]


def test_derive_is_keyed_blake2b() -> None:
    """🇺🇸 The enclave's derivation equals `hashlib`'s keyed BLAKE2b-256. 🇧🇷 A derivação é o BLAKE2b do `hashlib`."""
    parent = bytes(range(32))
    expected = hashlib.blake2b(canonical("kdf/x", "a", "b"), key=parent, digest_size=32).digest()
    assert bytes(derive(SecretBox.from_bytes(parent), "x", "a", "b").reveal()) == expected


@pytest.mark.parametrize("case", load_vector("envelope/aead")["cases"], ids=lambda case: case["row"])
def test_the_vaults_envelopes_open_in_both_forms(case: dict[str, Any]) -> None:
    """🇺🇸 JSON and binary envelopes sealed by the vault open to the same plaintext.

    🇧🇷 Envelopes JSON e binário selados pelo cofre abrem no mesmo texto claro.
    """
    key, ad, padding = box(case["aead_material"]), bytes.fromhex(case["ad"]), case["padding"]
    nonce, ciphertext = AeadEnvelope.from_dict(case["json"]).decode()
    assert _secure.vault_open(key, nonce, ciphertext, ad, padding).hex() == case["plaintext"]
    binary = bytes.fromhex(case["binary"])
    assert binary[0] == 1
    assert _secure.vault_open(key, binary[1:25], binary[25:], ad, padding).hex() == case["plaintext"]


def test_a_long_body_is_hashed_in_pieces() -> None:
    """🇺🇸 A log entry over 64 KiB splits the way the vault splits it. 🇧🇷 Uma entrada acima de 64 KiB se divide igual."""
    vector = load_vector("envelope/trust-log")["long_body"]
    rule = vector["body_rule"]
    body = {"padding": rule["padding_repeat"] * rule["padding_length"]}
    assert body_digest(vector["purpose"], tuple(vector["fields"]), body) == vector["digest"]


def _vector_keypair(vector: dict[str, Any]) -> HybridKeyPair:
    recipient = vector["recipient"]
    return HybridKeyPair.from_secrets(
        x25519_secret=b64url_decode(recipient["x25519_secret_b64url"]),
        mlkem768_secret=b64url_decode(recipient["mlkem768_secret_b64url"]),
    )


def test_the_session_seal_opens_only_under_its_aad() -> None:
    """🇺🇸 A seal bound to one place opens there and nowhere else. 🇧🇷 Um selo preso a um lugar só abre nele."""
    vector = load_vector("hybrid_seal")
    keypair = _vector_keypair(vector)
    sealed = HybridSealed.from_dict(vector["sealed"])
    assert keypair.open(sealed, vector["aad"]).decode("utf-8") == vector["plaintext_utf8"]
    with pytest.raises(CryptoError):
        keypair.open(sealed, "another-place")


def test_secretstream_body_opens_at_any_boundary() -> None:
    """🇺🇸 The framed body opens whole and one byte at a time — the network never respects our frames.

    🇧🇷 O corpo framed abre inteiro e um byte por vez — a rede nunca respeita os nossos frames.
    """
    vector = load_vector("secretstream")
    key, framed = b64url_decode(vector["key_b64url"]), b64url_decode(vector["framed_body_b64url"])
    expected = "".join(vector["plaintext_chunks_utf8"]).encode("utf-8")
    assert decrypt_bytes(key, framed) == expected
    assert b"".join(decrypt_stream(key, (framed[i : i + 1] for i in range(len(framed))))) == expected


def test_object_sizes_match_the_vaults_layout() -> None:
    """🇺🇸 The size declared at reservation is the vault's, at every boundary. 🇧🇷 O tamanho declarado é o do cofre."""
    for case in load_vector("node_object")["sizes"]:
        assert (object_size(case["plaintext"]), segment_count(case["plaintext"])) == (case["cipher"], case["segments"])


def test_the_web_apps_last_segment_opens_only_in_its_place() -> None:
    """🇺🇸 A segment sealed by the web app opens at its index and count, and at no other.

    🇧🇷 Um segmento selado pelo app web abre no índice e no total dele, e em nenhum outro.
    """
    vector = load_vector("node_object")
    key, ad = SecretBox.from_bytes(b64url_decode(vector["stream_key_b64url"])), b64url_decode(vector["ad_b64url"])
    sealed = b64url_decode(vector["last_segment_b64url"])
    count, total = vector["segment_count"], vector["plaintext_length"]
    plaintext = bytes((i * 31 + 1) & 0xFF for i in range(5 * 1024 * 1024, total))

    first = bytes((i * 31 + 1) & 0xFF for i in range(5 * 1024 * 1024))
    own = encrypt_segment(key, ad, first, 0, count)
    assert b"".join(decrypt_object(key, ad, [own, sealed], vector["cipher_length"])) == first + plaintext
    with pytest.raises(CryptoError):
        b"".join(decrypt_object(key, ad, [sealed], len(sealed)))
    assert b64url_encode(ad) in vector["ad_b64url"]
