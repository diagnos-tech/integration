"""🇺🇸 Round-trip and failure-mode tests for the crypto package.

Properties the vectors don't exercise: random salts/nonces, tamper
detection, and stream truncation.

🇧🇷 Testes de ida-e-volta e de modos de falha do pacote de cripto.

Propriedades que os vetores não exercitam: salts/nonces aleatórios,
detecção de adulteração e truncamento de stream.
"""

from __future__ import annotations

import base64
import hashlib
import secrets

import pytest

from diagnos.crypto import labels
from diagnos.crypto.encoding import b64url_encode
from diagnos.crypto.entropy import EntropyMixer
from diagnos.crypto.envelope import (
    AeadEnvelope,
    Binding,
    open_body,
    open_json,
    seal_body,
    seal_json,
    sealed_body_size,
    unwrap_key,
    wrap_key,
)
from diagnos.crypto.hybrid import HybridKeyPair, HybridSealed, seal_hybrid
from diagnos.crypto.keys import sse_c_headers
from diagnos.crypto.secretstream import (
    ABYTES,
    CHUNK_SIZE,
    decrypt_bytes,
    decrypt_stream,
    encrypt_bytes,
    encrypt_stream,
    encrypted_size,
)
from diagnos.crypto.secure import SecretBox, SecureError
from diagnos.crypto.segments import decrypt_object, encrypt_segment, object_size
from diagnos.errors import CryptoError

CONTEXT = b64url_encode(bytes(32))
"""🇺🇸 A well-formed `security_context`. 🇧🇷 Um `security_context` bem formado."""
PLACE = labels.document_key("ws", "pat", "exam", CONTEXT)


# --- envelope.py ---


def test_a_wrapped_key_opens_to_the_same_key_inside_a_box() -> None:
    """🇺🇸 `unwrap_key(wrap_key(...))` gives the key back, born inside a `SecretBox`. 🇧🇷 A chave volta numa caixa."""
    parent, key = SecretBox.random(32), SecretBox.random(32)
    assert unwrap_key(parent, PLACE, wrap_key(parent, PLACE, key)) == key


@pytest.mark.parametrize("size", [0, 1, 255, 256, 257, 5000])
def test_a_sealed_summary_opens_and_hides_its_size(size: int) -> None:
    """🇺🇸 Both forms round-trip, and the body's size is known before sealing. 🇧🇷 O tamanho é sabido antes de selar."""
    key, plaintext = SecretBox.random(32), secrets.token_bytes(size)
    summary = labels.patient_summary("ws", "pat", CONTEXT)
    assert open_json(key, summary, seal_json(key, summary, plaintext)) == plaintext
    body = seal_body(key, summary, plaintext)
    assert open_body(key, summary, body) == plaintext
    assert len(body) == sealed_body_size(size, labels.SUMMARY_PADDING)
    assert sealed_body_size(1, labels.SUMMARY_PADDING) == sealed_body_size(200, labels.SUMMARY_PADDING)


@pytest.mark.parametrize(
    "elsewhere",
    [
        labels.document_key("ws2", "pat", "exam", CONTEXT),
        labels.document_key("ws", "pat2", "exam", CONTEXT),
        labels.document_key("ws", "pat", "exam2", CONTEXT),
        labels.document_key("ws", "pat", "exam", b64url_encode(b"\x01" * 32)),
        labels.patient_file_key("ws", "pat", "exam", CONTEXT),
    ],
    ids=["workspace", "patient", "exam", "context", "purpose"],
)
def test_an_envelope_opens_in_its_place_only(elsewhere: Binding) -> None:
    """🇺🇸 Changing any one id, the context or the purpose is a `CryptoError`. 🇧🇷 Mudar qualquer um deles falha."""
    parent = SecretBox.random(32)
    wrapped = wrap_key(parent, PLACE, SecretBox.random(32))
    with pytest.raises(CryptoError):
        unwrap_key(parent, elsewhere, wrapped)
    with pytest.raises(CryptoError):
        unwrap_key(SecretBox.random(32), PLACE, wrapped)


@pytest.mark.parametrize(
    "raw",
    [
        {"nonce": "a", "ciphertext": "b"},
        {"version": 2, "nonce": "a", "ciphertext": "b"},
        {"version": 1, "nonce": 1, "ciphertext": "b"},
        {"version": 1, "nonce": "a"},
    ],
    ids=["no_version", "other_version", "not_text", "missing"],
)
def test_an_envelope_of_another_shape_is_refused(raw: dict[str, object]) -> None:
    """🇺🇸 `CryptoError`, never `KeyError` or a silent coercion. 🇧🇷 `CryptoError`, nunca `KeyError` nem conversão."""
    with pytest.raises(CryptoError):
        AeadEnvelope.from_dict(raw)


def test_ids_are_checked_before_they_bind_anything() -> None:
    """🇺🇸 An empty id, a separator, a short context, generation 0: refused. 🇧🇷 Id vazio, separador, geração 0: não."""
    for build in (
        lambda: labels.patient_summary("ws", "", CONTEXT),
        lambda: labels.patient_summary("ws", "a/b", CONTEXT),
        lambda: labels.patient_summary("ws", "pat", "short"),
        lambda: labels.patient_key("ws", "sg", "pat", 0, CONTEXT),
    ):
        with pytest.raises(CryptoError):
            build()


# --- segments.py ---


@pytest.mark.parametrize("size", [0, 1, 70_000])
def test_an_object_of_one_segment_round_trips(size: int) -> None:
    """🇺🇸 The declared size is exact and any network split opens. 🇧🇷 O tamanho é exato e qualquer corte abre."""
    key, plaintext = SecretBox.random(32), secrets.token_bytes(size)
    sealed = encrypt_segment(key, b"ad", plaintext, 0, 1)
    assert len(sealed) == object_size(size)
    pieces = [sealed[i : i + 777] for i in range(0, len(sealed), 777)]
    assert b"".join(decrypt_object(key, b"ad", pieces, len(sealed))) == plaintext


def test_an_object_cut_or_padded_does_not_open() -> None:
    """🇺🇸 Missing bytes, extra bytes, another object's data: refused. 🇧🇷 Bytes a menos, a mais, de outro objeto: não."""
    key = SecretBox.random(32)
    sealed = encrypt_segment(key, b"ad", b"exam", 0, 1)
    for ad, body in ((b"ad", sealed[:-1]), (b"ad", sealed + b"x"), (b"other", sealed)):
        with pytest.raises(CryptoError):
            b"".join(decrypt_object(key, ad, [body], len(sealed)))


# --- hybrid.py ---


def test_a_hybrid_seal_opens_for_its_recipient() -> None:
    """🇺🇸 A freshly generated keypair can open what was sealed to its public keys.

    🇧🇷 Um par gerado na hora consegue abrir o que foi selado para as chaves públicas dele.
    """
    keypair = HybridKeyPair.generate()
    plaintext = b'{"session_id":"sess-1"}'
    sealed = seal_hybrid(keypair.x25519_public, keypair.mlkem768_public, plaintext, aad="place-1")
    assert keypair.open(sealed, "place-1") == plaintext


@pytest.mark.parametrize(
    "raw",
    [
        {"salt": "a", "nonce": "b"},
        {"salt": "a", "nonce": 1, "ciphertext": "c"},
        {"salt": "!!", "nonce": "b", "ciphertext": "c"},
    ],
    ids=["missing", "not_text", "not_base64url"],
)
def test_a_malformed_seal_is_a_crypto_error(raw: dict[str, object]) -> None:
    """🇺🇸 Never a `KeyError` or a bare `binascii.Error`. 🇧🇷 Nunca um `KeyError` nem um `binascii.Error` cru."""
    with pytest.raises(CryptoError):
        HybridSealed.from_dict(raw).decode()


def test_open_hybrid_wrong_keypair_raises_crypto_error() -> None:
    """🇺🇸 A seal only opens under the keypair it was addressed to. 🇧🇷 Um selo só abre sob o par a que foi endereçado."""
    recipient = HybridKeyPair.generate()
    other = HybridKeyPair.generate()
    sealed = seal_hybrid(recipient.x25519_public, recipient.mlkem768_public, b"data", aad="place-1")
    with pytest.raises(CryptoError):
        other.open(sealed, "place-1")


def test_from_secrets_reproduces_generate_public_keys() -> None:
    """🇺🇸 `from_secrets` must recompute the exact public keys `generate()` produced.

    Confirms the FIPS 203 offset (`dk[1152:2336] == ek`) holds for keys this
    SDK itself generates, not only for the vector's fixed keypair.

    🇧🇷 `from_secrets` precisa recalcular exatamente as públicas que `generate()` produziu.

    Confirma que o offset da FIPS 203 (`dk[1152:2336] == ek`) vale para
    chaves que o próprio SDK gera, não só para o par fixo do vetor.
    """
    generated = HybridKeyPair.generate()
    rebuilt = HybridKeyPair.from_secrets(generated.x25519_secret(), generated.mlkem768_secret())
    assert rebuilt.x25519_public == generated.x25519_public
    assert rebuilt.mlkem768_public == generated.mlkem768_public


def test_hybrid_keypair_repr_never_contains_secret_material() -> None:
    """🇺🇸 `repr(keypair)` shows a preview of the public key only, never the secrets.

    🇧🇷 `repr(keypair)` mostra só uma prévia da chave pública, nunca as secretas.
    """
    keypair = HybridKeyPair.generate()
    rendered = repr(keypair)
    assert "enclave" in rendered
    assert bytes(keypair.x25519_secret().reveal()).hex() not in rendered
    assert bytes(keypair.mlkem768_secret().reveal()).hex() not in rendered


def test_zeroize_clears_secrets() -> None:
    """🇺🇸 After `zeroize()`, `is_wiped` is true and using either secret raises `SecureError`.

    🇧🇷 Depois de `zeroize()`, `is_wiped` é verdadeiro e usar qualquer secreta lança `SecureError`.
    """
    keypair = HybridKeyPair.generate()
    keypair.zeroize()
    assert keypair.is_wiped is True
    with pytest.raises(SecureError):
        keypair.x25519_secret()
    with pytest.raises(SecureError):
        keypair.mlkem768_secret()


# --- secretstream.py ---

_SMALL_CHUNK = 64


@pytest.mark.parametrize(
    "size",
    [0, 1, _SMALL_CHUNK, _SMALL_CHUNK + 1, _SMALL_CHUNK * 3],
    ids=["empty", "one_byte", "exact_chunk", "chunk_plus_one", "multi_chunk"],
)
def test_secretstream_roundtrip_at_chunk_boundaries(size: int) -> None:
    """🇺🇸 Round-trips at every interesting boundary around `chunk_size`.

    🇧🇷 Ida-e-volta em toda fronteira interessante ao redor de `chunk_size`.
    """
    key = secrets.token_bytes(32)
    plaintext = secrets.token_bytes(size)
    encrypted = b"".join(encrypt_stream(key, [plaintext], chunk_size=_SMALL_CHUNK))
    assert len(encrypted) == encrypted_size(size, chunk_size=_SMALL_CHUNK)
    decrypted = b"".join(decrypt_stream(key, [encrypted]))
    assert decrypted == plaintext


def test_encrypt_bytes_decrypt_bytes_roundtrip() -> None:
    """🇺🇸 The whole-blob convenience wrappers agree with each other.

    🇧🇷 Os atalhos de blob inteiro concordam entre si.
    """
    key = secrets.token_bytes(32)
    plaintext = secrets.token_bytes(10_000)
    encrypted = encrypt_bytes(key, plaintext)
    assert len(encrypted) == encrypted_size(len(plaintext))
    assert decrypt_bytes(key, encrypted) == plaintext


def test_encrypted_size_matches_actual_output_length() -> None:
    """🇺🇸 `encrypted_size` must predict the byte count before a single byte is uploaded.

    🇧🇷 `encrypted_size` precisa prever a contagem de bytes antes de um único byte ser enviado.
    """
    key = secrets.token_bytes(32)
    for size in (0, 1, CHUNK_SIZE, CHUNK_SIZE + 1):
        plaintext = secrets.token_bytes(size)
        encrypted = encrypt_bytes(key, plaintext)
        assert len(encrypted) == encrypted_size(size)


def test_an_exact_multiple_of_the_chunk_ends_with_an_empty_final_frame() -> None:
    """🇺🇸 Like the web app: full chunks are regular frames and `TAG_FINAL` rides an empty last frame.

    🇧🇷 Como no app web: chunks cheios são frames comuns e o `TAG_FINAL` vai num último frame vazio.
    """
    key = secrets.token_bytes(32)
    frames = list(encrypt_stream(key, [secrets.token_bytes(_SMALL_CHUNK * 2)], chunk_size=_SMALL_CHUNK))
    assert len(frames) == 4  # 🇺🇸/🇧🇷 header + 2 full + empty final
    assert len(frames[-1]) == 4 + ABYTES


def test_decrypt_stream_rejects_tampered_byte() -> None:
    """🇺🇸 Flipping one ciphertext byte must fail the AEAD, not silently corrupt the plaintext.

    🇧🇷 Inverter um byte do ciphertext precisa falhar no AEAD, não corromper o texto claro em silêncio.
    """
    key = secrets.token_bytes(32)
    encrypted = bytearray(encrypt_bytes(key, b"conteudo sensivel do exame"))
    encrypted[-1] ^= 0x01  # 🇺🇸 flips a bit inside the final tag · 🇧🇷 inverte um bit dentro da tag final
    with pytest.raises(CryptoError):
        b"".join(decrypt_stream(key, [bytes(encrypted)]))


def test_decrypt_stream_rejects_data_after_final_tag() -> None:
    """🇺🇸 Bytes appended after `TAG_FINAL` must be rejected, not ignored.

    🇧🇷 Bytes anexados depois do `TAG_FINAL` precisam ser rejeitados, não ignorados.
    """
    key = secrets.token_bytes(32)
    encrypted = encrypt_bytes(key, b"conteudo")
    with pytest.raises(CryptoError):
        b"".join(decrypt_stream(key, [encrypted + b"lixo extra"]))


def test_decrypt_stream_rejects_truncated_stream() -> None:
    """🇺🇸 A stream that stops before `TAG_FINAL` looks like a failed upload, not a short file.

    🇧🇷 Um stream que para antes do `TAG_FINAL` parece um upload que falhou, não um arquivo curto.
    """
    key = secrets.token_bytes(32)
    encrypted = encrypt_bytes(key, secrets.token_bytes(200))
    with pytest.raises(CryptoError):
        b"".join(decrypt_stream(key, [encrypted[:-5]]))


# --- keys.py ---


def test_storage_keys_differ_per_version_and_from_the_records_key() -> None:
    """🇺🇸 Each object has its own SSE-C key, never the key it derives from. 🇧🇷 Cada objeto tem a sua chave de SSE-C."""
    key = SecretBox.random(32)
    first = labels.record_sse_c(key, "ws", "pat", "data", "v1")
    assert first == labels.record_sse_c(key, "ws", "pat", "data", "v1")
    others = (labels.record_sse_c(key, "ws", "pat", "data", "v2"), labels.file_sse_c(key, "ws", "pat", "v1"), key)
    assert all(first != other for other in others)


def test_sse_c_headers_shape_and_md5() -> None:
    """🇺🇸 Standard (padded) base64 key and a matching MD5, per PROTOCOL §10.

    🇧🇷 Chave em base64 padrão (com padding) e MD5 correspondente, conforme PROTOCOL §10.
    """
    key = secrets.token_bytes(32)
    headers = sse_c_headers(SecretBox.from_bytes(key))
    assert headers["x-amz-server-side-encryption-customer-algorithm"] == "AES256"
    assert base64.b64decode(headers["x-amz-server-side-encryption-customer-key"]) == key
    expected_md5 = hashlib.md5(key, usedforsecurity=False).digest()
    assert base64.b64decode(headers["x-amz-server-side-encryption-customer-key-md5"]) == expected_md5


# --- entropy.py ---


def test_entropy_mixer_never_repeats() -> None:
    """🇺🇸 Successive calls must not produce the same bytes.

    🇧🇷 Chamadas sucessivas não podem produzir os mesmos bytes.
    """
    mixer = EntropyMixer()
    outputs = {mixer.random(32) for _ in range(50)}
    assert len(outputs) == 50


def test_entropy_mixer_changes_with_seed() -> None:
    """🇺🇸 Mixing in a server seed changes the output stream.

    🇧🇷 Misturar uma semente do servidor muda o fluxo de saída.
    """
    mixer = EntropyMixer()
    before = mixer.random(32)
    mixer.mix(b"server-seed-example")
    after = mixer.random(32)
    assert before != after


def test_entropy_mixer_random_respects_length() -> None:
    """🇺🇸 Arbitrary lengths, including non-multiples of the block size, come back exact.

    🇧🇷 Tamanhos arbitrários, inclusive não múltiplos do tamanho do bloco, voltam exatos.
    """
    mixer = EntropyMixer()
    assert len(mixer.random(1)) == 1
    assert len(mixer.random(100)) == 100
    assert mixer.random(0) == b""


def test_entropy_mixer_random_rejects_a_negative_length() -> None:
    """🇺🇸 A negative `n` is a caller mistake, not a request for `0` bytes.

    🇧🇷 Um `n` negativo é um engano de quem chama, não um pedido de `0` bytes.
    """
    mixer = EntropyMixer()
    with pytest.raises(ValueError, match="n não pode ser negativo"):
        mixer.random(-1)
