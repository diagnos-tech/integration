"""🇺🇸 The patient domain: identity documents, address, the sealed record, and its clear-index summary.

🇧🇷 O domínio de paciente: documentos de identidade, endereço, o registro selado, e o resumo do índice em claro.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from ._shared import _from_vault, _Record
from ._temporal import IsoInstant

BiologicalSex = Literal["MALE", "FEMALE", "INTERSEX", "UNDEFINED"]
GenderIdentity = Literal[
    "CIS_MALE",
    "CIS_FEMALE",
    "TRANS_MALE",
    "TRANS_FEMALE",
    "NON_BINARY",
    "AGENDER",
    "FLUID",
    "OTHER",
    "PREFER_NOT_TO_SAY",
]
RaceIdentity = Literal["WHITE", "BLACK", "BROWN", "YELLOW", "INDIGENOUS", "NOT_DECLARED"]

DocumentCategory = Literal["national_id", "tax_id", "health_id", "drivers_license", "passport", "professional_registry"]


class PersonalIdentifier(_Record):
    """🇺🇸 An identity document (CPF, RG, passport…): a free label and its value, sealed with the rest of the record.

    The value is the document itself, in text: the whole record is encrypted
    under the patient's key, which the vault never has, so there is no second
    seal. It never goes into the summary. For an id from another system, use
    `PatientRecord.external_id`.

    🇧🇷 Um documento de identidade (CPF, RG, passaporte…): um rótulo livre e o valor, selado com o resto da ficha.

    O valor é o próprio documento, em texto: a ficha inteira é cifrada sob a
    chave do paciente, que o cofre nunca tem, então não há segundo selo. Ele
    nunca entra no resumo. Para um id de outro sistema, use
    `PatientRecord.external_id`.
    """

    name: str = Field(min_length=1)
    value: str = Field(min_length=1)
    category: DocumentCategory | None = None
    """🇺🇸 The document's role, whatever its local name. 🇧🇷 O papel do documento, qualquer que seja a sigla."""
    country: str | None = None
    """🇺🇸 Issuing country, ISO 3166-1 alpha-2. 🇧🇷 País emissor, ISO 3166-1 alfa-2."""

    @field_validator("value")
    @classmethod
    def _value_is_the_document(cls, value: str, info: ValidationInfo) -> str:
        """🇺🇸 Refuses the retired `secret:v1:` seal. 🇧🇷 Recusa o selo `secret:v1:`, aposentado."""
        if _from_vault(info) or not value.startswith("secret:v1:"):
            return value
        raise ValueError(
            "identifiers[].value is the document itself, in text; the 'secret:v1:' seal no longer exists · "
            "identifiers[].value é o próprio documento, em texto; o selo 'secret:v1:' não existe mais"
        )


class PatientAddress(_Record):
    """🇺🇸 A patient's address; every field optional (an emergency registration may have none).

    🇧🇷 O endereço de um paciente; todo campo opcional (um cadastro de emergência pode não ter nenhum).
    """

    postal_code: str | None = None
    street: str | None = None
    number: str | None = None
    complement: str | None = None
    district: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None


class PatientRecord(_Record):
    """🇺🇸 The `data` stream of a patient (`PatientData` in the web app) — everything here is sealed before upload.

    `birth_date` accepts a `date` or an aware `datetime` and is stored the
    way the web app stores it, as a UTC ISO 8601 instant. Set
    `Settings.time_precision` to truncate it to the workspace's
    anonymization precision before sealing, like the web app does.

    🇧🇷 O fluxo `data` de um paciente (`PatientData` no app web) — tudo aqui é selado antes do upload.

    `birth_date` aceita `date` ou `datetime` com fuso e é gravado do jeito
    que o app web grava, como um instante ISO 8601 em UTC. Defina
    `Settings.time_precision` para truncá-lo à precisão de anonimização do
    workspace antes de selar, como o app web faz.
    """

    _MISPLACED: ClassVar[dict[str, str]] = {
        "tags": "not a record field — pass tags=[...] to create/update · não é campo do registro — passe tags=[...]",
        "specialist_ids": "clear metadata — pass specialist_ids=[...] to create/update · metadado em claro — passe "
        "specialist_ids=[...]",
    }

    legal_name: str
    display_name: str
    identifiers: list[PersonalIdentifier] | None = None
    external_id: str | None = None
    birth_date: IsoInstant = None
    biological_sex: BiologicalSex | None = None
    gender_identity: GenderIdentity | None = None
    race_identity: RaceIdentity | None = None
    email: str | None = None
    phone: str | None = None
    address: PatientAddress | None = None
    internal_notes: list[str] | None = None
    custom_attributes: dict[str, Any] | None = None


class PatientSummary(BaseModel):
    """🇺🇸 The plaintext of a patient's `encrypted_summary`: what a list shows without opening any version.

    The SDK derives it from the record on every write (plus `tags`, which
    are not a record field): what a list shows and what the advanced search
    filters by. It never carries identity documents, contact or address.

    🇧🇷 O texto claro do `encrypted_summary` de um paciente: o que uma lista mostra sem abrir nenhuma versão.

    O SDK o deriva do registro a cada gravação (mais `tags`, que não são
    campo do registro): o que uma lista mostra e o que a busca avançada
    filtra. Ele nunca carrega documento de identidade, contato nem endereço.
    """

    model_config = ConfigDict(frozen=True, extra="allow", hide_input_in_errors=True)

    display_name: str | None = None
    legal_name: str | None = None
    external_id: str | None = None
    birth_date: str | None = None
    biological_sex: str | None = None
    gender_identity: str | None = None
    race_identity: str | None = None
    tags: list[str] = Field(default_factory=list)

    @classmethod
    def of(cls, record: PatientRecord, tags: Sequence[str]) -> PatientSummary:
        """🇺🇸 The summary the web app would write for `record`. 🇧🇷 O resumo que o app web gravaria para `record`."""
        return cls(
            display_name=record.display_name,
            legal_name=record.legal_name,
            external_id=record.external_id,
            birth_date=record.birth_date,
            biological_sex=record.biological_sex,
            gender_identity=record.gender_identity,
            race_identity=record.race_identity,
            tags=list(tags),
        )
