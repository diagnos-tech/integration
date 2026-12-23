"""🇺🇸 How `Diagnos` builds the resources behind its lazy properties.

🇧🇷 Como a `Diagnos` monta os recursos por trás das propriedades preguiçosas dela.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from diagnos.crypto import EntropyMixer
from diagnos.dates import TimePrecision
from diagnos.models import ExamRecord, ExamSummary, PatientRecord, PatientSummary
from diagnos.resources._documents import VersionedDocuments
from diagnos.resources._key_chain import KeyChain
from diagnos.resources.exams import Exams
from diagnos.resources.patients import Patients

if TYPE_CHECKING:
    from diagnos.transport.http import VaultTransport


def _build_patients(
    transport: VaultTransport,
    keys: KeyChain,
    entropy: EntropyMixer,
    *,
    time_precision: TimePrecision | None,
) -> Patients:
    """🇺🇸 A fresh `VersionedDocuments` for `patients`, wrapped in its resource-specific face.

    🇧🇷 Um `VersionedDocuments` novo para `patients`, envolto na face específica do recurso.
    """
    documents = VersionedDocuments(
        transport,
        keys,
        entropy,
        resource="patients",
        record_model=PatientRecord,
        summary_model=PatientSummary,
    )
    return Patients(documents, keys, entropy, time_precision=time_precision)


def _build_exams(
    transport: VaultTransport,
    keys: KeyChain,
    entropy: EntropyMixer,
    *,
    time_precision: TimePrecision | None,
) -> Exams:
    """🇺🇸 A fresh `VersionedDocuments` for `exams`, wrapped in its resource-specific face.

    🇧🇷 Um `VersionedDocuments` novo para `exams`, envolto na face específica do recurso.
    """
    documents = VersionedDocuments(
        transport,
        keys,
        entropy,
        resource="exams",
        record_model=ExamRecord,
        summary_model=ExamSummary,
    )
    return Exams(documents, keys, entropy, time_precision=time_precision)
