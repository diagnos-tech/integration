"""🇺🇸 `Drives`: the workspace's files — upload, list, name and download (`docs/PROTOCOL.md §9`).

Every file (DICOM, image, video, PDF) and every folder is a **node** of the
workspace, in exactly one security group, and belongs either to a patient of
that group or to the group itself. Each node has its own key, wrapped under
its owner's, and its name sealed under that key — so whoever cannot open the
patient cannot open the patient's files.

`_nodes.py` holds every byte of protocol (keys, staging, single and
multipart upload, SSE-C, download); `_source.py` turns any accepted input
into a named, known-size plaintext; `_drive.py` is the public face:
`vault.drives` for the whole workspace and `vault.drives.drive(group)` for
one group's files. Only the names re-exported below are public.

🇧🇷 `Drives`: os arquivos do workspace — subir, listar, nomear e baixar (`docs/PROTOCOL.md §9`).

Todo arquivo (DICOM, imagem, vídeo, PDF) e toda pasta é um **nó** do
workspace, em exatamente um security group, e pertence a um paciente desse
grupo ou ao próprio grupo. Cada nó tem a própria chave, embrulhada pela do
dono, e o nome selado sob ela — então quem não abre o paciente não abre os
arquivos dele.

`_nodes.py` guarda todo byte de protocolo (chaves, reserva, upload único e
multipart, SSE-C, download); `_source.py` transforma qualquer entrada aceita
num texto claro nomeado e de tamanho conhecido; `_drive.py` é a face
pública: `vault.drives` para o workspace inteiro e
`vault.drives.drive(grupo)` para os arquivos de um grupo. Só os nomes
reexportados abaixo são públicos.
"""

from __future__ import annotations

from ._drive import Drive, Drives
from ._source import UploadSource

__all__ = ["Drive", "Drives", "UploadSource"]
