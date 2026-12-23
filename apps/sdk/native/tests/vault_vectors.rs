//! 🇺🇸 The vault envelope, the group-key seal and the transcript signatures against the vault's own vectors.
//!
//! `apps/sdk/tests/vectors/envelope/` and `ed25519-strict.json` are verbatim
//! copies of `packages/security-module/test-vectors/` in the monorepo: the
//! same files the web app and the media processor answer to.
//!
//! 🇧🇷 O envelope do cofre, o selo de chave de grupo e as assinaturas de transcrito contra os vetores do próprio cofre.
//!
//! `apps/sdk/tests/vectors/envelope/` e `ed25519-strict.json` são cópias
//! literais de `packages/security-module/test-vectors/` no monorepo: os mesmos
//! arquivos a que o app web e o processador de mídia respondem.

use std::path::PathBuf;

use base64::Engine as _;
use serde_json::Value;

use _secure::token::{self, Domain, Keys};
use _secure::vault;

fn vector(name: &str) -> Value {
    let path: PathBuf = [env!("CARGO_MANIFEST_DIR"), "..", "tests", "vectors", name].iter().collect();
    let text = std::fs::read_to_string(&path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    serde_json::from_str(&text).expect("vector is valid JSON")
}

fn text(value: &Value) -> &str {
    value.as_str().expect("string")
}

fn unhex(value: &Value) -> Vec<u8> {
    let hex = text(value);
    (0..hex.len()).step_by(2).map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap()).collect()
}

fn b64url(value: &Value) -> Vec<u8> {
    base64::engine::general_purpose::URL_SAFE_NO_PAD.decode(text(value)).expect("base64url")
}

#[test]
fn every_32_byte_derivation_row_matches() {
    let mut checked = 0;
    for row in vector("envelope/derivations.json")["rows"].as_array().expect("rows") {
        let parent = unhex(&row["parent_material"]);
        if parent.len() != vault::KEY_BYTES {
            continue; // 🇺🇸 The OPAQUE export key (64 B) is the browser's alone. 🇧🇷 A export key do OPAQUE é só do navegador.
        }
        let derived = vault::keyed_hash(&parent, &unhex(&row["kdf_input"])).unwrap();
        assert_eq!(derived.to_vec(), unhex(&row["derived"]), "{}", text(&row["name"]));
        checked += 1;
    }
    assert!(checked > 50, "only {checked} rows");
}

#[test]
fn every_envelope_opens_and_reseals_to_the_same_bytes() {
    for case in vector("envelope/aead.json")["cases"].as_array().expect("cases") {
        let key = unhex(&case["aead_material"]);
        let ad = unhex(&case["ad"]);
        let block = usize::try_from(case["padding"].as_u64().unwrap()).unwrap();
        let nonce = b64url(&case["json"]["nonce"]);
        let ciphertext = b64url(&case["json"]["ciphertext"]);
        let plaintext = unhex(&case["plaintext"]);
        assert_eq!(*vault::open(&key, &nonce, &ciphertext, &ad, block).unwrap(), plaintext, "{}", text(&case["row"]));
        assert_eq!(vault::seal(&key, &nonce, &plaintext, &ad, block).unwrap(), ciphertext);
        assert_eq!(unhex(&case["binary"]), [&[1u8][..], &nonce, &ciphertext].concat());
    }
}

#[test]
fn the_group_key_seal_opens_with_its_own_domain_only() {
    let v = vector("envelope/group-key-seal.json");
    let x25519 = token_keys_with_salt(&unhex(&v["seed_material"]));
    let sealed = &v["sealed"];
    let (salt, nonce, ciphertext) = (b64url(&sealed["salt"]), b64url(&sealed["nonce"]), b64url(&sealed["ciphertext"]));
    let aad = unhex(&v["aad"]);
    let opened = x25519.open(&salt, &nonce, &ciphertext, &aad, text(&v["info"]).as_bytes()).unwrap();
    assert_eq!(opened.to_vec(), unhex(&v["group_material"]));
    assert!(x25519.open(&salt, &nonce, &ciphertext, &aad, _secure::hybrid::INFO).is_err());
}

/// 🇺🇸 The vector's recipient is a person (`diagnos-personal-keys-v1`), so its pair is derived here with that salt.
/// 🇧🇷 O destinatário do vetor é uma pessoa (`diagnos-personal-keys-v1`), então o par dela é derivado aqui com aquele sal.
#[allow(deprecated)]
fn token_keys_with_salt(seed: &[u8]) -> _secure::hybrid::Identity {
    use ml_kem::ExpandedKeyEncoding;
    let derive = |label: &str, out: &mut [u8]| {
        _secure::kdf::hkdf_sha256(seed, Some(b"diagnos-personal-keys-v1"), label.as_bytes(), out).unwrap();
    };
    let (mut x, mut d_z) = ([0u8; 32], [0u8; 64]);
    derive("x25519", &mut x);
    derive("ml-kem-768", &mut d_z);
    let dk = ml_kem::DecapsulationKey::<ml_kem::MlKem768>::from_seed(ml_kem::Seed::from(d_z));
    _secure::hybrid::Identity::from_secrets(&x, dk.to_expanded_bytes().as_ref()).unwrap()
}

#[test]
fn the_status_proof_is_reproduced_and_every_transcript_signature_verifies() {
    let v = vector("envelope/service-request-status.json");
    let keys = Keys::from_seed(&unhex(&v["seed_material"])).unwrap();
    let message = unhex(&v["bytes"]);
    assert_eq!(keys.sign(Domain::Transcript, &message, true).unwrap(), b64url(&v["signature"]));

    let v = vector("envelope/hybrid-signatures.json");
    let (ed25519, mldsa65) = (b64url(&v["signer"]["ed25519"]), b64url(&v["signer"]["ml_dsa_65"]));
    for case in v["signatures"].as_array().expect("signatures") {
        let (message, signature) = (unhex(&case["bytes"]), b64url(&case["signature"]));
        assert!(
            token::verify(Domain::Transcript, &ed25519, &mldsa65, &message, &signature),
            "{}",
            text(&case["label"])
        );
        assert!(!token::verify(Domain::Request, &ed25519, &mldsa65, &message, &signature));
    }
}

/// 🇺🇸 The Ed25519 half refuses exactly what libsodium refuses: the web app and the SDK must agree on one log.
/// 🇧🇷 A metade Ed25519 recusa exatamente o que o libsodium recusa: o app web e o SDK precisam concordar num log só.
#[test]
fn the_classic_half_is_as_strict_as_libsodium() {
    for case in vector("ed25519-strict.json")["cases"].as_array().expect("cases") {
        let valid =
            token::verify_ed25519(&unhex(&case["public_key"]), &unhex(&case["message"]), &unhex(&case["signature"]));
        assert_eq!(valid, case["valid"].as_bool().unwrap(), "{}", text(&case["name"]));
    }
}
