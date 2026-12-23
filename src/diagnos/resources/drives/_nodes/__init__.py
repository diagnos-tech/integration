"""🇺🇸 `_Nodes`: the one engine behind `vault.drives` — every byte of the `/nodes` protocol (`docs/PROTOCOL.md §9`).

It follows the web app's upload pipeline (`@repo/magic-files`) step for
step, so a file the SDK uploads is one the web app and the vault's
processor can open:

- **Keys.** Every node (file or folder) gets its own key, wrapped under its
  owner's: the patient's when the file is a patient's (or an exam's), the
  group's otherwise (`_owner.py`). Name and MIME type are sealed under the
  file's key, and so is the body, under a key derived from it.
- **Context first.** The SDK picks the node id and asks the vault for its
  `security_context` (`POST …/reserve`) before sealing anything.
- **Body.** 5 MiB segments, each a libsodium secretstream of 64 KiB frames
  (`crypto/segments.py`); the declared size is computed before any byte is
  encrypted.
- **SSE-C.** R2's second layer uses a sister of the content key, sent on the
  single `PUT`, on opening a multipart upload, on every part and on the `GET`.
- **Batches.** Up to 100 files per reservation; small files go up in one
  signed `PUT` and are confirmed together; large ones go up in parts,
  signed in waves of up to 200 as the upload advances.

This is a package, not a single module, so no file grows past the project's
~250-line convention: `_support.py` holds constants and pure data/algorithm
helpers; `_base.py` is shared construction plus the one read both directions
need; `_reading.py` is list/get/name/download; `_transfer.py` is the raw
single-`PUT`/multipart byte-moving; `_writing.py` is batching, staging and
folders, built on `_transfer.py`. `_Nodes` below stitches `_Reading` and
`_Writing` together.

🇧🇷 `_Nodes`: o único motor por trás de `vault.drives` — todo byte do protocolo `/nodes` (`docs/PROTOCOL.md §9`).

Segue o pipeline de upload do app web (`@repo/magic-files`) passo a passo,
para um arquivo que o SDK sobe ser um que o app web e o processador do
cofre conseguem abrir:

- **Chaves.** Todo nó (arquivo ou pasta) ganha a própria chave, embrulhada
  pela do dono: a do paciente quando o arquivo é de um paciente (ou de um
  exame), a do grupo no resto (`_owner.py`). Nome e tipo MIME são selados sob
  a chave do arquivo, e o corpo também, sob uma chave derivada dela.
- **Contexto antes.** O SDK escolhe o id do nó e pede ao cofre o
  `security_context` dele (`POST …/reserve`) antes de selar qualquer coisa.
- **Corpo.** Segmentos de 5 MiB, cada um um secretstream da libsodium com
  frames de 64 KiB (`crypto/segments.py`); o tamanho declarado é calculado
  antes de cifrar um byte.
- **SSE-C.** A segunda camada do R2 usa uma irmã da chave de conteúdo, mandada
  no `PUT` único, ao abrir um upload multipart, em toda parte e no `GET`.
- **Lotes.** Até 100 arquivos por reserva; arquivos pequenos sobem num
  `PUT` assinado e são confirmados juntos; os grandes sobem por partes,
  assinadas em ondas de até 200 conforme o upload avança.

Isto é um pacote, não um módulo único, para nenhum arquivo passar da
convenção de ~250 linhas do projeto: `_support.py` guarda constantes e
ajudantes de dado/algoritmo puros; `_base.py` é a construção compartilhada
mais a leitura de que as duas direções precisam; `_reading.py` é
listar/buscar/nomear/baixar; `_transfer.py` é o `PUT` único/multipart cru de
mover bytes; `_writing.py` é lote, reserva e pastas, construído sobre
`_transfer.py`. `_Nodes` abaixo costura `_Reading` e `_Writing` juntas.
"""

from __future__ import annotations

from ._reading import _Reading
from ._support import DEFAULT_PAGE_SIZE, UploadInput
from ._writing import _Writing

__all__ = ["DEFAULT_PAGE_SIZE", "UploadInput", "_Nodes"]


class _Nodes(_Reading, _Writing):
    """🇺🇸 The `/nodes` routes of one workspace: list, read, name, download, upload, folders.

    One instance per `Drive`/`Drives` (`_drive.py`), so both halves share a
    transport, a keyring and the vault's `security_context` handling.

    🇧🇷 As rotas `/nodes` de um workspace: listar, ler, nomear, baixar, subir, pastas.

    Uma instância por `Drive`/`Drives` (`_drive.py`), para as duas metades
    dividirem transporte, keyring e o tratamento do `security_context` do cofre.
    """
