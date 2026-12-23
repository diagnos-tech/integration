"""🇺🇸 `SessionKeys`/`Keyring`: expiry margin, zeroization, and the never-a-secret-in-`repr` promise.

🇧🇷 `SessionKeys`/`Keyring`: margem de expiração, zeroização, e a promessa de nunca ter segredo em `repr`.
"""

from __future__ import annotations

import pytest

from diagnos.crypto.secure import SecretBox
from diagnos.session.keyring import GroupKeyUnavailable, Keyring, SessionKeys
from diagnos.trust.group_keys import GroupKey


def _session_keys(expires_at: int = 1_000) -> SessionKeys:
    """🇺🇸 A `SessionKeys` with fixed, recognizable (non-random) key bytes, each its own `SecretBox`.

    🇧🇷 Um `SessionKeys` com bytes de chave fixos e reconhecíveis (não aleatórios), cada um seu próprio `SecretBox`.
    """
    return SessionKeys(
        session_id="sess_1",
        sign_key=SecretBox.from_bytes(bytearray(b"\xaa" * 32)),
        enc_key=SecretBox.from_bytes(bytearray(b"\xbb" * 32)),
        expires_at=expires_at,
    )


def test_is_valid_true_with_margin_to_spare() -> None:
    """🇺🇸 Well before `expires_at`, with margin to spare, the session is valid.

    🇧🇷 Bem antes de `expires_at`, com margem de sobra, a sessão é válida.
    """
    keys = _session_keys(expires_at=1_000)
    assert keys.is_valid(now=900, margin_seconds=60) is True  # 100 s left, margin 60 s


def test_is_valid_false_inside_the_margin() -> None:
    """🇺🇸 Inside the margin window, the session already counts as invalid.

    🇧🇷 Dentro da janela de margem, a sessão já conta como inválida.
    """
    keys = _session_keys(expires_at=1_000)
    assert keys.is_valid(now=950, margin_seconds=60) is False  # 50 s left, margin 60 s


def test_is_valid_false_once_expired() -> None:
    """🇺🇸 Past `expires_at`, the session is invalid even with zero margin.

    🇧🇷 Depois de `expires_at`, a sessão é inválida mesmo com margem zero.
    """
    keys = _session_keys(expires_at=1_000)
    assert keys.is_valid(now=1_001, margin_seconds=0) is False


def test_zeroize_overwrites_both_keys() -> None:
    """🇺🇸 `zeroize()` wipes `sign_key` and `enc_key`; either one raises `SecureError` afterwards.

    🇧🇷 `zeroize()` apaga `sign_key` e `enc_key`; qualquer uma lança `SecureError` depois.
    """
    keys = _session_keys()
    keys.zeroize()
    assert keys.sign_key.is_wiped is True
    assert keys.enc_key.is_wiped is True


def test_session_keys_repr_never_contains_key_bytes() -> None:
    """🇺🇸 `repr(keys)` shows neither key's bytes, only a redacted marker.

    🇧🇷 `repr(keys)` não mostra os bytes de nenhuma chave, só um marcador redigido.
    """
    keys = _session_keys()
    rendered = repr(keys)
    assert "\\xaa" not in rendered
    assert "\\xbb" not in rendered
    assert "redacted" in rendered


def _group(name: str, byte: int = 0xCC, generation: int = 1) -> GroupKey:
    """🇺🇸 A group key of one repeated byte, easy to spot in a leak. 🇧🇷 Uma chave de um byte só, fácil de ver vazar."""
    return GroupKey(name, generation, f"key_{name}_{generation}", SecretBox.from_bytes(bytearray([byte]) * 32))


def _keyring(*groups: GroupKey) -> Keyring:
    """🇺🇸 A keyring with no key source, holding exactly `groups`. 🇧🇷 Um chaveiro sem fonte, só com `groups`."""
    return Keyring(session=_session_keys(), group_keys={group.group_id: group for group in groups})


def test_keyring_group_key_returns_the_stored_key_itself() -> None:
    """🇺🇸 `group_key` hands back the held key, not a copy — a box needs no copy to be safe.

    🇧🇷 `group_key` devolve a chave guardada, não uma cópia — a caixa não precisa de cópia.
    """
    held = _group("sg1")
    keyring = _keyring(held)

    assert keyring.group_key("sg1") is held
    assert keyring.group_key_at("sg1", 1) is held.key


def test_a_generation_nobody_can_reach_is_unavailable() -> None:
    """🇺🇸 Neither newer nor older generations are guessed. 🇧🇷 Nem geração mais nova nem mais antiga é adivinhada."""
    keyring = _keyring(_group("sg1", generation=2))
    for generation in (1, 3):
        with pytest.raises(GroupKeyUnavailable, match=str(generation)):
            keyring.group_key_at("sg1", generation)


def test_a_group_taken_away_takes_its_patients_along() -> None:
    """🇺🇸 A refresh without the group wipes its keys, older ones and patients' included; the other group stays.

    🇧🇷 Uma releitura sem o grupo apaga as chaves dele, as antigas e as de pacientes também; o outro grupo fica.
    """
    keyring = _keyring(_group("sg1", generation=1), _group("sg2"))
    first, other = keyring.group_key("sg1"), keyring.group_key("sg2")
    newer = _group("sg1", generation=2)
    patient, kept = SecretBox.random(32), SecretBox.random(32)
    keyring.keep_patient_key("pat_1", "sg1", patient)
    keyring.keep_patient_key("pat_2", "sg2", kept)

    keyring.replace_group_keys({"sg1": newer, "sg2": other}, {})
    assert keyring.group_key_at("sg1", 1) is first.key

    keyring.replace_group_keys({"sg2": other}, {"sg1": "revoked"})
    assert first.key.is_wiped
    assert newer.key.is_wiped
    assert patient.is_wiped
    assert keyring.patient_key("pat_1") is None
    assert keyring.patient_key("pat_2") is kept
    with pytest.raises(GroupKeyUnavailable, match="revoked"):
        keyring.group_key("sg1")


def test_keyring_group_key_missing_raises_group_key_unavailable() -> None:
    """🇺🇸 A security group with no key raises `GroupKeyUnavailable`, not `KeyError`.

    🇧🇷 Um security group sem chave lança `GroupKeyUnavailable`, não `KeyError`.
    """
    with pytest.raises(GroupKeyUnavailable):
        _keyring().group_key("sg-missing")


def test_keyring_security_group_ids_lists_every_group() -> None:
    """🇺🇸 `security_group_ids` lists exactly the groups this keyring holds a key for.

    🇧🇷 `security_group_ids` lista exatamente os grupos cuja chave este chaveiro tem.
    """
    assert sorted(_keyring(_group("sg1"), _group("sg2")).security_group_ids) == ["sg1", "sg2"]


def test_keyring_zeroize_wipes_every_key_it_holds() -> None:
    """🇺🇸 `zeroize()` wipes the session keys, every group's and every patient's, not just one.

    🇧🇷 `zeroize()` apaga as chaves de sessão, a de todo grupo e a de todo paciente, não só uma.
    """
    first, second, patient = _group("sg1"), _group("sg2"), SecretBox.random(32)
    keyring = _keyring(first, second)
    keyring.keep_patient_key("pat_1", "sg1", patient)

    keyring.zeroize()

    boxes = (keyring.session.sign_key, keyring.session.enc_key, first.key, second.key, patient)
    assert all(box.is_wiped for box in boxes)


def test_keyring_repr_never_contains_group_key_bytes() -> None:
    """🇺🇸 `repr(keyring)` counts the group keys and never shows their bytes.

    🇧🇷 `repr(keyring)` conta as chaves de grupo e nunca mostra os bytes delas.
    """
    rendered = repr(_keyring(_group("sg1")))
    assert "\\xcc" not in rendered
    assert "1 redacted" in rendered
