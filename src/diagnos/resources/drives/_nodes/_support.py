"""🇺🇸 Constants, the batch-upload input type, and small free helpers the write path builds on.

`_PreparedUpload` and `_segments` are pure data/algorithm — no
`self`, no network — so they live apart from `_Writing` (`_writing.py`)
itself, and the vault's own batch/part limits (`services/uploads/policy.ts`,
§13) are named once here instead of scattered across call sites.

🇧🇷 Constantes, o tipo de entrada de upload em lote, e pequenos ajudantes livres em que o caminho de escrita se apoia.

`_PreparedUpload` e `_segments` são dado/algoritmo puro — sem
`self`, sem rede — então vivem à parte de `_Writing` (`_writing.py`) em si,
e os próprios limites de lote/parte do cofre
(`services/uploads/policy.ts`, §13) são nomeados uma única vez aqui, em vez
de espalhados pelos pontos de chamada.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, BinaryIO, Final

from diagnos.crypto import SEGMENT_BYTES, SecretBox
from diagnos.errors import InputError

from .._source import UploadSource
from .._source import _PlaintextSource as _PlaintextSource

# 🇺🇸 The vault's own limits (`services/uploads/policy.ts`, §13).
# 🇧🇷 Os limites do próprio cofre (`services/uploads/policy.ts`, §13).
MAX_FILES_PER_BATCH: Final[int] = 100
MAX_IDS_PER_COMPLETE_CALL: Final[int] = 200
MAX_PARTS_PER_SIGN_REQUEST: Final[int] = 200
DEFAULT_PAGE_SIZE: Final[int] = 50

UploadInput = UploadSource | str | os.PathLike[str] | bytes | BinaryIO


DOCUMENT_FILE_KINDS: Final[dict[str, str]] = {"application/pdf": "pdf", "application/dicom": "dicom"}


@dataclass
class _PreparedUpload:
    """🇺🇸 One file, ready to stage: its plaintext, its fresh key and everything the reservation carries.

    🇧🇷 Um arquivo, pronto para a reserva: o texto claro, a chave nova e tudo o que a reserva leva.
    """

    node_id: str
    plaintext: _PlaintextSource
    file_key: SecretBox
    stage_entry: dict[str, Any]

    @property
    def encrypted_bytes(self) -> int:
        """🇺🇸 The size declared at staging (the sealed object). 🇧🇷 O tamanho declarado na reserva."""
        return int(self.stage_entry["size"])


def exam_file_kind(mime_type: str | None, name: str) -> str:
    """🇺🇸 Which of an exam's three attachment kinds a file is: `pdf`, `dicom` or `images` (images and videos).

    The vault takes no other kind on an exam, so another type is refused
    here, naming the way out, before anything is encrypted.

    🇧🇷 Qual dos três tipos de anexo de um exame um arquivo é: `pdf`, `dicom` ou `images` (imagens e vídeos).

    O cofre não aceita outro tipo num exame, então outro é recusado aqui,
    dizendo a saída, antes de qualquer coisa ser cifrada.
    """
    media_type = (mime_type or "").partition(";")[0].strip().lower()
    if media_type in DOCUMENT_FILE_KINDS:
        return DOCUMENT_FILE_KINDS[media_type]
    if media_type.startswith(("image/", "video/")):
        return "images"
    raise InputError(
        f"an exam takes PDF, DICOM, image and video files, not {name!r} ({mime_type or 'unknown type'}); pass "
        "mime_type=... if the type was guessed wrong, or upload it to the patient without exam_id · um exame aceita "
        f"arquivos PDF, DICOM, de imagem e de vídeo, não {name!r}; passe mime_type=... se o tipo foi mal deduzido, ou "
        "suba-o no paciente, sem exam_id"
    )


def _segments(handle: BinaryIO, count: int) -> Iterator[bytes]:
    """🇺🇸 Exactly `count` plaintext segments; a file that changed size since it was measured is refused.

    🇧🇷 Exatamente `count` segmentos de texto claro; um arquivo que mudou de tamanho desde a medição é recusado.
    """
    for _ in range(count):
        piece = handle.read(SEGMENT_BYTES)
        while 0 < len(piece) < SEGMENT_BYTES:
            more = handle.read(SEGMENT_BYTES - len(piece))
            if not more:
                break
            piece += more
        yield piece
    if handle.read(1):
        raise InputError("the file grew while it was being uploaded · o arquivo cresceu durante o envio")
