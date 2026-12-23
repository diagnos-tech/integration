//! 🇺🇸 The vault's data envelope (`docs/PROTOCOL.md §7`): keyed BLAKE2b derivations and XChaCha20-Poly1305 with padding.
//!
//! Every key below a group is `BLAKE2b-256(key = parent, canonical(label, ids))`
//! and every record is sealed with XChaCha20-Poly1305-IETF over
//! `sodium_pad(plaintext, block)`, with the ids and the vault's
//! `security_context` as associated data. The canonical bytes are built in
//! Python (they are public); what happens here is only what touches a key. The
//! padding is stripped here too, so an unpadded buffer never outlives the call.
//!
//! 🇧🇷 O envelope de dado do cofre (`docs/PROTOCOL.md §7`): derivações BLAKE2b com chave e XChaCha20-Poly1305 com padding.
//!
//! Toda chave abaixo de um grupo é `BLAKE2b-256(key = pai, canonical(rótulo,
//! ids))` e todo registro é selado com XChaCha20-Poly1305-IETF sobre
//! `sodium_pad(texto, bloco)`, com os ids e o `security_context` do cofre como
//! dado associado. Os bytes canônicos são montados no Python (são públicos); o
//! que acontece aqui é só o que toca uma chave. O padding também sai aqui,
//! para um buffer sem padding nunca sobreviver à chamada.

use blake2::digest::consts::U32;
use blake2::digest::{KeyInit as _, Mac as _};
use blake2::Blake2bMac;
use chacha20poly1305::aead::{Aead as _, Payload};
use chacha20poly1305::{XChaCha20Poly1305, XNonce};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use zeroize::Zeroizing;

use crate::buffer::read_bytes;
use crate::error::{expect_len, Error};
use crate::secret_box::SecretBox;

/// 🇺🇸 Every key of the vault. 🇧🇷 Toda chave do cofre.
pub const KEY_BYTES: usize = 32;
/// 🇺🇸 XChaCha20's 192-bit nonce. 🇧🇷 O nonce de 192 bits do XChaCha20.
pub const NONCE_BYTES: usize = 24;
/// 🇺🇸 Poly1305 tag, appended. 🇧🇷 Tag Poly1305, anexada.
pub const TAG_BYTES: usize = 16;

/// 🇺🇸 `BLAKE2b-256(message, key)` (`crypto_generichash`); 32-byte keys only. 🇧🇷 `BLAKE2b-256(message, key)`; só chaves de 32 bytes.
pub fn keyed_hash(key: &[u8], message: &[u8]) -> Result<Zeroizing<[u8; KEY_BYTES]>, Error> {
    expect_len("vault key", key, KEY_BYTES)?;
    let mut mac = Blake2bMac::<U32>::new_from_slice(key).map_err(|_| Error::InvalidKey)?;
    mac.update(message);
    let mut out = Zeroizing::new([0u8; KEY_BYTES]);
    out.copy_from_slice(&mac.finalize().into_bytes());
    Ok(out)
}

/// 🇺🇸 `sodium_pad` (ISO/IEC 7816-4): `0x80`, then zeros up to the next multiple of `block`; `block = 0` pads nothing.
/// 🇧🇷 `sodium_pad` (ISO/IEC 7816-4): `0x80`, depois zeros até o próximo múltiplo de `block`; `block = 0` não preenche.
fn pad(plaintext: &[u8], block: usize) -> Zeroizing<Vec<u8>> {
    let length = if block == 0 { plaintext.len() } else { plaintext.len() - plaintext.len() % block + block };
    let mut padded = Zeroizing::new(Vec::with_capacity(length));
    padded.extend_from_slice(plaintext);
    if block > 0 {
        padded.push(0x80);
        padded.resize(length, 0);
    }
    padded
}

/// 🇺🇸 The inverse of [`pad`]; the tag was already verified, so a bad padding is a malformed envelope, not an oracle.
/// 🇧🇷 O inverso de [`pad`]; a tag já foi conferida, então padding ruim é envelope malformado, não oráculo.
fn unpad(padded: &[u8], block: usize) -> Result<&[u8], Error> {
    if block == 0 {
        return Ok(padded);
    }
    let end = padded.iter().rposition(|byte| *byte != 0).ok_or(Error::DidNotOpen)?;
    if padded.len() % block != 0 || padded[end] != 0x80 || padded.len() - end > block {
        return Err(Error::DidNotOpen);
    }
    Ok(&padded[..end])
}

fn cipher(key: &[u8]) -> Result<XChaCha20Poly1305, Error> {
    expect_len("vault key", key, KEY_BYTES)?;
    XChaCha20Poly1305::new_from_slice(key).map_err(|_| Error::InvalidKey)
}

fn nonce(bytes: &[u8]) -> Result<XNonce, Error> {
    expect_len("vault nonce", bytes, NONCE_BYTES)?;
    XNonce::try_from(bytes).map_err(|_| Error::InvalidKey)
}

/// 🇺🇸 `ciphertext ‖ tag` of the padded plaintext. 🇧🇷 `ciphertext ‖ tag` do texto com padding.
pub fn seal(key: &[u8], nonce_bytes: &[u8], plaintext: &[u8], ad: &[u8], block: usize) -> Result<Vec<u8>, Error> {
    let padded = pad(plaintext, block);
    let payload = Payload { msg: &padded, aad: ad };
    cipher(key)?.encrypt(&nonce(nonce_bytes)?, payload).map_err(|_| Error::DidNotOpen)
}

/// 🇺🇸 The inverse of [`seal`]; wrong key, ids, context or bytes are all [`Error::DidNotOpen`].
/// 🇧🇷 O inverso de [`seal`]; chave, ids, contexto ou bytes errados são todos [`Error::DidNotOpen`].
pub fn open(
    key: &[u8],
    nonce_bytes: &[u8],
    ciphertext: &[u8],
    ad: &[u8],
    block: usize,
) -> Result<Zeroizing<Vec<u8>>, Error> {
    let payload = Payload { msg: ciphertext, aad: ad };
    let padded =
        cipher(key)?.decrypt(&nonce(nonce_bytes)?, payload).map(Zeroizing::new).map_err(|_| Error::DidNotOpen)?;
    Ok(Zeroizing::new(unpad(&padded, block)?.to_vec()))
}

/// 🇺🇸 A key derived under `key`, born in a locked box. 🇧🇷 Uma chave derivada sob `key`, nascida numa caixa travada.
#[pyfunction]
pub fn vault_kdf(key: PyRef<'_, SecretBox>, message: &Bound<'_, PyAny>) -> PyResult<SecretBox> {
    let message = read_bytes(message)?;
    let derived = key.with_bytes(|bytes| keyed_hash(bytes, &message))??;
    Ok(SecretBox::from_slice(&derived[..])?)
}

/// 🇺🇸 The same function where the output is public: a group key's commitment, the proof of a join link.
/// 🇧🇷 A mesma função onde a saída é pública: o compromisso de uma chave de grupo, a prova de um link de entrada.
#[pyfunction]
pub fn vault_mac<'py>(
    py: Python<'py>,
    key: PyRef<'py, SecretBox>,
    message: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyBytes>> {
    let message = read_bytes(message)?;
    let tag = key.with_bytes(|bytes| keyed_hash(bytes, &message))??;
    Ok(PyBytes::new(py, &tag[..]))
}

/// 🇺🇸 Seals content under `key`. 🇧🇷 Sela conteúdo sob `key`.
#[pyfunction]
pub fn vault_seal<'py>(
    py: Python<'py>,
    key: PyRef<'py, SecretBox>,
    nonce: &Bound<'py, PyAny>,
    plaintext: &Bound<'py, PyAny>,
    ad: &Bound<'py, PyAny>,
    block: usize,
) -> PyResult<Bound<'py, PyBytes>> {
    let (nonce, plaintext, ad) = (read_bytes(nonce)?, read_bytes(plaintext)?, read_bytes(ad)?);
    let sealed = key.with_bytes(|bytes| seal(bytes, &nonce, &plaintext, &ad, block))??;
    Ok(PyBytes::new(py, &sealed))
}

/// 🇺🇸 Wraps another key under `key`; keys are never padded. 🇧🇷 Embrulha outra chave sob `key`; chave nunca leva padding.
#[pyfunction]
pub fn vault_seal_secret<'py>(
    py: Python<'py>,
    key: PyRef<'py, SecretBox>,
    nonce: &Bound<'py, PyAny>,
    secret: PyRef<'py, SecretBox>,
    ad: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyBytes>> {
    let (nonce, ad) = (read_bytes(nonce)?, read_bytes(ad)?);
    let plaintext = secret.to_zeroizing()?;
    let sealed = key.with_bytes(|bytes| seal(bytes, &nonce, &plaintext, &ad, 0))??;
    Ok(PyBytes::new(py, &sealed))
}

/// 🇺🇸 Opens content to `bytes`. 🇧🇷 Abre conteúdo em `bytes`.
#[pyfunction]
pub fn vault_open<'py>(
    py: Python<'py>,
    key: PyRef<'py, SecretBox>,
    nonce: &Bound<'py, PyAny>,
    ciphertext: &Bound<'py, PyAny>,
    ad: &Bound<'py, PyAny>,
    block: usize,
) -> PyResult<Bound<'py, PyBytes>> {
    let (nonce, ciphertext, ad) = (read_bytes(nonce)?, read_bytes(ciphertext)?, read_bytes(ad)?);
    let plaintext = key.with_bytes(|bytes| open(bytes, &nonce, &ciphertext, &ad, block))??;
    Ok(PyBytes::new(py, &plaintext))
}

/// 🇺🇸 Unwraps a 32-byte key straight into a locked box. 🇧🇷 Desembrulha uma chave de 32 bytes direto numa caixa travada.
#[pyfunction]
pub fn vault_open_secret(
    key: PyRef<'_, SecretBox>,
    nonce: &Bound<'_, PyAny>,
    ciphertext: &Bound<'_, PyAny>,
    ad: &Bound<'_, PyAny>,
) -> PyResult<SecretBox> {
    let (nonce, ciphertext, ad) = (read_bytes(nonce)?, read_bytes(ciphertext)?, read_bytes(ad)?);
    let plaintext = key.with_bytes(|bytes| open(bytes, &nonce, &ciphertext, &ad, 0))??;
    expect_len("wrapped key", &plaintext, KEY_BYTES)?;
    Ok(SecretBox::from_slice(&plaintext)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trips_with_and_without_padding() {
        let (key, nonce) = ([7u8; KEY_BYTES], [9u8; NONCE_BYTES]);
        for block in [0usize, 64, 256] {
            for length in [0usize, 1, 63, 64, 65, 256] {
                let plaintext = vec![0u8; length];
                let sealed = seal(&key, &nonce, &plaintext, b"ad", block).unwrap();
                let padded = if block == 0 { length } else { length - length % block + block };
                assert_eq!(sealed.len(), padded + TAG_BYTES);
                assert_eq!(*open(&key, &nonce, &sealed, b"ad", block).unwrap(), plaintext);
                assert_eq!(open(&key, &nonce, &sealed, b"other", block).unwrap_err(), Error::DidNotOpen);
            }
        }
    }

    #[test]
    fn refuses_a_padding_that_does_not_belong_to_the_block() {
        let (key, nonce) = ([7u8; KEY_BYTES], [9u8; NONCE_BYTES]);
        // 🇺🇸 No marker, all zeros, and a marker more than one block from the end. 🇧🇷 Sem marca, tudo zero, e marca a mais de um bloco do fim.
        let far = [&[0x80u8][..], &[0u8; 31]].concat();
        for raw in [&[1u8; 16][..], &[0u8; 16][..], &far[..]] {
            let sealed = seal(&key, &nonce, raw, b"", 0).unwrap();
            assert_eq!(open(&key, &nonce, &sealed, b"", 16).unwrap_err(), Error::DidNotOpen);
        }
    }

    #[test]
    fn refuses_wrong_lengths() {
        assert!(matches!(keyed_hash(&[0u8; 31], b""), Err(Error::InvalidLength { .. })));
        assert!(matches!(seal(&[0u8; 32], &[0u8; 12], b"", b"", 0), Err(Error::InvalidLength { .. })));
        assert_eq!(open(&[0u8; 32], &[0u8; 24], &[0u8; 15], b"", 0).unwrap_err(), Error::DidNotOpen);
    }
}
