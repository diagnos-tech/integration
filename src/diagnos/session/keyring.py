"""🇺🇸 In-memory secrets of an open session: the session's keys and the group keys, every one a `SecretBox`.

Nothing here is `bytes` or `bytearray`: each key is a `SecretBox`, bytes in
page-locked Rust memory (`crypto/secure.py`) that never come back to the
Python heap — signing, opening a seed, unwrapping a patient's key all happen
inside the enclave. `zeroize()` wipes each box the moment the session ends
instead of hoping for a timely garbage collection.

A group's key changes generation when someone leaves the group. New records
are always wrapped under the newest one (`group_key`); an old record says
which generation wrapped it, and `group_key_at` walks the chain back to that
one on demand. What the keyring lacks it asks of its `KeySource`
(`session/key_source.py`), the only part that talks to the vault.

🇧🇷 Segredos em memória de uma sessão aberta: as chaves da sessão e as de grupo, cada uma um `SecretBox`.

Nada aqui é `bytes` ou `bytearray`: cada chave é um `SecretBox`, bytes em
memória Rust travada em página (`crypto/secure.py`) que nunca voltam ao heap
do Python — assinar, abrir uma semente, desembrulhar a chave de um paciente
acontecem dentro do enclave. `zeroize()` apaga cada caixa no instante em que
a sessão termina em vez de esperar por uma coleta de lixo a tempo.

A chave de um grupo muda de geração quando alguém sai do grupo. Registro novo
é sempre embrulhado sob a mais nova (`group_key`); um registro antigo diz que
geração o embrulhou, e `group_key_at` anda a cadeia até ela quando preciso. O
que falta ao chaveiro ele pede à sua `KeySource` (`session/key_source.py`), a
única parte que fala com o cofre.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Protocol

from diagnos.crypto.secure import SecretBox
from diagnos.errors import DiagnosError
from diagnos.trust.group_keys import GroupKey

DEFAULT_VALIDITY_MARGIN_SECONDS = 60
# 🇺🇸 Each held key costs a locked page; past this the oldest goes. 🇧🇷 Cada chave guardada custa uma página travada.
MAX_HELD_PATIENT_KEYS = 256


class GroupKeyUnavailable(DiagnosError):  # noqa: N818 — a missing key is a permission gap, not an "Error"
    """🇺🇸 The SDK holds no key for this security group, or not the generation a record needs.

    The token was not granted the group, an admin has not delivered the key
    to it yet, or the sealed key did not check out — a gap to be closed in the
    panel, not a crypto failure of the record, so it is its own exception
    rather than `CryptoError`.

    🇧🇷 O SDK não tem chave deste security group, ou não a geração de que um registro precisa.

    O token não recebeu o grupo, um admin ainda não entregou a chave a ele, ou
    a chave selada não conferiu — uma lacuna a fechar no painel, não uma falha
    de cripto do registro, por isso é exceção própria em vez de `CryptoError`.
    """


@dataclass
class SessionKeys:
    """🇺🇸 The symmetric keys of one session (`docs/PROTOCOL.md §4`).

    🇧🇷 As chaves simétricas de uma sessão (`docs/PROTOCOL.md §4`).
    """

    session_id: str
    sign_key: SecretBox
    enc_key: SecretBox
    expires_at: int

    def is_valid(self, now: int | None = None, margin_seconds: int = DEFAULT_VALIDITY_MARGIN_SECONDS) -> bool:
        """🇺🇸 True while more than `margin_seconds` remain before `expires_at`.

        The margin exists so a request does not start signing with a session
        that expires mid-flight — a request accepted at `t` but checked by
        the vault at `t + network latency` should not depend on that race.

        🇧🇷 Verdadeiro enquanto restam mais de `margin_seconds` até `expires_at`.

        A margem existe para uma requisição não começar a assinar com uma
        sessão que expira no meio do caminho — uma requisição aceita em `t`
        mas conferida pelo cofre em `t + latência de rede` não deveria
        depender dessa corrida.
        """
        current = now if now is not None else int(time.time())
        return current + margin_seconds < self.expires_at

    def zeroize(self) -> None:
        """🇺🇸 Wipe both keys; call this the moment the session ends.

        🇧🇷 Apaga as duas chaves; chame assim que a sessão termina.
        """
        self.sign_key.wipe()
        self.enc_key.wipe()

    def __repr__(self) -> str:
        """🇺🇸 Never the keys — this is what ends up in a log line.

        🇧🇷 Nunca as chaves — é isto que acaba numa linha de log.
        """
        return (
            f"SessionKeys(session_id={self.session_id!r}, expires_at={self.expires_at!r}, "
            f"sign_key=<redacted {len(self.sign_key)}B>, enc_key=<redacted {len(self.enc_key)}B>)"
        )


class KeySource(Protocol):
    """🇺🇸 Where a keyring gets what it does not hold. 🇧🇷 De onde um chaveiro tira o que não tem."""

    def refresh(self, keyring: Keyring) -> None:
        """🇺🇸 Bring the newest generation of every group in. 🇧🇷 Traz a geração mais nova de cada grupo."""
        ...

    def descend(self, start: GroupKey, generation: int) -> list[GroupKey]:
        """🇺🇸 The keys from `start` (exclusive) down to `generation`; empty when unreachable.

        🇧🇷 As chaves de `start` (fora) até `generation`; vazio quando inalcançável.
        """
        ...


@dataclass
class Keyring:
    """🇺🇸 A session's full unlocked state: its own keys plus the group keys, newest and older.

    🇧🇷 O estado desbloqueado completo de uma sessão: as chaves dela mais as de grupo, a mais nova e as antigas.
    """

    session: SessionKeys
    source: KeySource | None = None
    group_keys: dict[str, GroupKey] = field(default_factory=dict)
    closed_groups: dict[str, str] = field(default_factory=dict)
    """🇺🇸 Granted groups whose key did not open, and why. 🇧🇷 Grupos concedidos cuja chave não abriu, e por quê."""
    _older: dict[tuple[str, int], GroupKey] = field(default_factory=dict)
    _patients: dict[str, tuple[str, SecretBox]] = field(default_factory=dict)

    def group_key(self, security_group_id: str) -> GroupKey:
        """🇺🇸 The newest generation of a group's key — what new records are wrapped under — or `GroupKeyUnavailable`.

        🇧🇷 A geração mais nova da chave de um grupo — sob a qual nasce o que é novo — ou `GroupKeyUnavailable`.
        """
        key = self.group_keys.get(security_group_id)
        if key is not None:
            return key
        reason = self.closed_groups.get(security_group_id)
        detail = f" ({reason})" if reason else ""
        raise GroupKeyUnavailable(
            f"🇺🇸 this token has no key for security group {security_group_id!r}{detail}. Ask a workspace admin to "
            "grant the group to the service account, or to deliver its key. "
            f"🇧🇷 este token não tem a chave do security group {security_group_id!r}{detail}. Peça a um admin do "
            "workspace para conceder o grupo à conta de serviço, ou para entregar a chave dele."
        )

    def group_key_at(self, security_group_id: str, generation: int) -> SecretBox:
        """🇺🇸 The generation that wrapped a record: held, reached down the chain, or fetched when it is newer.

        🇧🇷 A geração que embrulhou um registro: em mãos, alcançada pela cadeia, ou buscada quando é mais nova.
        """
        current = self.group_key(security_group_id)
        if generation > current.generation and self.source is not None:
            # 🇺🇸 The record is newer than this session: the group rotated meanwhile.
            # 🇧🇷 O registro é mais novo que esta sessão: o grupo girou nesse meio tempo.
            self.source.refresh(self)
            current = self.group_key(security_group_id)
        if generation == current.generation:
            return current.key
        held = self._older.get((security_group_id, generation))
        if held is None and generation < current.generation and self.source is not None:
            above = [key for (group, _), key in self._older.items() if group == security_group_id]
            start = min((key for key in [current, *above] if key.generation > generation), key=lambda k: k.generation)
            for key in self.source.descend(start, generation):
                self._older[security_group_id, key.generation] = key
            held = self._older.get((security_group_id, generation))
        if held is None:
            raise GroupKeyUnavailable(
                f"🇺🇸 this token cannot reach generation {generation} of the key of group {security_group_id!r}. "
                f"🇧🇷 este token não alcança a geração {generation} da chave do grupo {security_group_id!r}."
            )
        return held.key

    def patient_key(self, patient_id: str) -> SecretBox | None:
        """🇺🇸 A patient's key already opened in this session. 🇧🇷 A chave de um paciente já aberta nesta sessão."""
        held = self._patients.get(patient_id)
        return held[1] if held is not None else None

    def keep_patient_key(self, patient_id: str, security_group_id: str, key: SecretBox) -> None:
        """🇺🇸 Remember it: every exam and file of the patient opens under it, and it never rotates.

        🇧🇷 Guarda-a: todo exame e arquivo do paciente abre sob ela, e ela nunca gira.
        """
        if len(self._patients) >= MAX_HELD_PATIENT_KEYS:
            self._patients.pop(next(iter(self._patients)))
        self._patients[patient_id] = (security_group_id, key)

    def replace_group_keys(self, opened: dict[str, GroupKey], closed: dict[str, str]) -> None:
        """🇺🇸 The outcome of a refresh; the generations it replaces stay reachable, a group taken away does not.

        🇧🇷 O resultado de uma releitura; as gerações trocadas continuam alcançáveis, um grupo retirado não.
        """
        for group_id, previous in self.group_keys.items():
            newer = opened.get(group_id)
            if newer is None:
                previous.key.wipe()
            elif newer.generation != previous.generation:
                self._older[group_id, previous.generation] = previous
        for place in [place for place in self._older if place[0] not in opened]:
            self._older.pop(place).key.wipe()
        for patient_id in [name for name, (group, _) in self._patients.items() if group not in opened]:
            self._patients.pop(patient_id)[1].wipe()
        self.group_keys, self.closed_groups = opened, closed

    def refresh(self) -> None:
        """🇺🇸 Ask the vault for the newest group keys now. 🇧🇷 Pede ao cofre as chaves de grupo mais novas agora."""
        if self.source is not None:
            self.source.refresh(self)

    @property
    def security_group_ids(self) -> list[str]:
        """🇺🇸 Ids of every group this session holds a key for. 🇧🇷 Ids de todo grupo cuja chave esta sessão tem."""
        return list(self.group_keys)

    def zeroize(self) -> None:
        """🇺🇸 Wipe the session keys and every group key. 🇧🇷 Apaga as chaves de sessão e toda chave de grupo."""
        self.session.zeroize()
        for held in [*self.group_keys.values(), *self._older.values()]:
            held.key.wipe()
        for _, key in self._patients.values():
            key.wipe()

    def __repr__(self) -> str:
        """🇺🇸 Group ids are fine to show; the keys themselves never are.

        🇧🇷 Ids de grupo podem aparecer; as chaves em si, nunca.
        """
        return f"Keyring(session={self.session!r}, group_keys=<{len(self.group_keys)} redacted>)"
