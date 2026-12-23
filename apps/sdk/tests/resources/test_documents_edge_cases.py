"""🇺🇸 `VersionedDocuments`: a document missing its own group's DEK, a summary-less index, and a draft that vanishes.

`test_documents.py` already drives the SDK's own `create`/`update`/`read`
end to end; this file is only about the defensive paths that a document
outside the SDK's control can put it in — a `FakeVault` index mutated
directly (a document created before `encrypted_index` existed, or one whose
`encrypted_keys` never carried its own group), and a genuine two-request
race inside `read()` itself (the draft the index pointed to is gone by the
time the second `GET` for it lands).

🇧🇷 `VersionedDocuments`: um documento sem a própria DEK de grupo, um índice
sem resumo, e um rascunho que desaparece.

`test_documents.py` já roda `create`/`update`/`read` do próprio SDK ponta a
ponta; este arquivo é só sobre os caminhos defensivos em que um documento
fora do controle do SDK pode colocá-lo — um índice de `FakeVault` mutado
direto (um cuja chave embrulhada sumiu, ou cujo cifrado veio de outro
registro), e uma corrida de verdade
entre duas requisições dentro do próprio `read()` (o rascunho que o índice
apontava sumiu quando o segundo `GET` dele chega).
"""

from __future__ import annotations

import pytest

from diagnos.errors import CryptoError, ProtocolError

from _documents_common import _JANE, _patients, _seed_patient_draft
from vault_double import Harness, harness  # noqa: F401 — `harness` is a fixture


def test_read_refuses_a_patient_whose_index_carries_no_wrapped_key(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 An index without the wrapped key breaks the contract. 🇧🇷 Um índice sem a chave quebra o contrato."""
    created = harness.patients().create(_JANE, security_group="sg1")
    index = harness.vault._documents[("patients", created.id)]  # noqa: SLF001 — simulating a corrupt index
    del index["wrapped_patient_key"]

    with pytest.raises(ProtocolError, match=created.id):
        _patients(harness).read(created.id)


def test_a_summary_moved_from_another_patient_does_not_open(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 Each ciphertext is bound to its place: swapping two rows is a `CryptoError`, never a wrong name.

    🇧🇷 Todo cifrado está preso ao seu lugar: trocar duas linhas é `CryptoError`, nunca um nome errado.
    """
    first = harness.patients().create(_JANE, security_group="sg1")
    second = harness.patients().create(_JANE, security_group="sg1")
    rows = harness.vault._documents  # noqa: SLF001 — what a hostile vault could do
    rows[("patients", first.id)]["encrypted_summary"] = rows[("patients", second.id)]["encrypted_summary"]

    with pytest.raises(CryptoError):
        _patients(harness).read(first.id)


def test_an_exam_moved_to_another_patient_does_not_open(harness: Harness) -> None:  # noqa: F811
    """🇺🇸 `patient_id` is clear text; changing it makes the exam's key fail to open.

    🇧🇷 `patient_id` é texto claro; mudá-lo faz a chave do exame não abrir.
    """
    first = harness.patients().create(_JANE, security_group="sg1")
    second = harness.patients().create(_JANE, security_group="sg1")
    exam = harness.exams().create({"title": "CT"}, patient_id=first.id)
    harness.vault._documents[("exams", exam.id)]["patient_id"] = second.id  # noqa: SLF001

    with pytest.raises(CryptoError):
        harness.exams().get(exam.id)


def test_read_falls_back_to_the_committed_version_when_the_draft_vanishes_mid_read(
    harness: Harness,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🇺🇸 A draft discarded between `read()`'s index fetch and its own draft fetch is not fatal.

    `read()` decides to fetch the draft from what the *index* said
    (`draft_is_newer`); if the draft is gone by the time the second `GET`
    for it lands — a real race, the web editor discarding it in between —
    the vault answers `null` and `read()` must fall back to the latest
    committed version instead of blowing up on a `None` where it expected a
    dict.

    🇧🇷 Um rascunho descartado entre a busca do índice de `read()` e a busca
    do próprio rascunho não é fatal.

    `read()` decide buscar o rascunho a partir do que o *índice* disse
    (`draft_is_newer`); se o rascunho já não existe quando o segundo `GET`
    dele chega — uma corrida de verdade, o editor web descartando-o no meio
    — o cofre responde `null` e `read()` precisa cair para a última versão
    confirmada em vez de quebrar num `None` onde esperava um dict.
    """
    documents = _patients(harness)
    created = harness.patients().create(_JANE, security_group="sg1")
    document_id = created.index.document_id
    _seed_patient_draft(harness, created.index, _JANE.model_copy(update={"display_name": "typing…"}))

    real_get = harness.transport.get
    calls = {"n": 0}

    def get_then_vanish(path: str, *, query: dict[str, object] | None = None, signed: bool = True) -> object:
        """🇺🇸 Answers once as usual, then lets the draft disappear from under the second call.

        🇧🇷 Responde uma vez normalmente, depois deixa o rascunho sumir antes da segunda chamada.
        """
        result = real_get(path, query=query, signed=signed)
        calls["n"] += 1
        if calls["n"] == 1:
            # 🇺🇸/🇧🇷 discard the draft right after the index says it's newer, before the draft GET lands.
            harness.vault._documents[("patients", document_id)]["streams"]["data"]["draft"] = None  # noqa: SLF001
        return result

    monkeypatch.setattr(harness.transport, "get", get_then_vanish)

    opened = documents.read(document_id)

    assert opened.version_id == created.index.latest_version_id
    assert opened.draft_rev is None
    assert opened.record.display_name == "Jane"  # 🇺🇸/🇧🇷 the committed record, not the vanished draft
