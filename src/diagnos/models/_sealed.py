"""🇺🇸 The two sealed-data shapes every index carries: an envelope, and the context it was sealed for.

🇧🇷 As duas formas de dado selado que todo índice leva: um envelope, e o contexto para o qual foi selado.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, PlainSerializer

from diagnos.crypto import AeadEnvelope


def _read_envelope(value: Any) -> Any:
    """🇺🇸 The wire's `{version, nonce, ciphertext}`, version checked. 🇧🇷 O `{version, nonce, ciphertext}` do fio."""
    return AeadEnvelope.from_dict(value) if isinstance(value, dict) else value


Envelope = Annotated[AeadEnvelope, BeforeValidator(_read_envelope), PlainSerializer(AeadEnvelope.to_dict)]
"""🇺🇸 A sealed value inside a model. 🇧🇷 Um valor selado dentro de um modelo."""


class SecurityContext(BaseModel):
    """🇺🇸 The opaque value the vault issues for a record or object; it is the last id of everything sealed for it.

    🇧🇷 O valor opaco que o cofre emite para um registro ou objeto; é o último id de tudo que é selado para ele.
    """

    model_config = ConfigDict(frozen=True)

    value: str
    kid: str
