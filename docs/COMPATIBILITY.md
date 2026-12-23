# Compatibility with the vault

**English** · [Português (Brasil)](COMPATIBILITY.pt-BR.md)

What in this repository works against today's vault (`https://api.diagnos.health`), what does not yet, and why.
It is kept honest by the [contract tests](../contracts/README.md): an interaction is only in the contract once the
SDK speaks the vault's current protocol for it.

## At a glance

| Area | SDK surface | Status | Verified by |
|---|---|---|---|
| Clock | `GET /time`, skew correction | ✅ Compatible | contract |
| Identity | the service account token (`dgn_sk2_…`): RFC 9421 over method, host, path, query and body, Ed25519 + ML-DSA-65 | ✅ Compatible | contract + vectors |
| Session | `POST /workspaces/{ws}/session`, sealed to the token; `session/lock` | ✅ Compatible | contract + vectors |
| Request signature | `X-Signature-Timestamp` / `-Nonce` / `-Hmac`, format `diagnos-request-v2` | ✅ Compatible | contract + vectors |
| Group keys | `member-keys`, the signed trust log and its roster, older generations | ✅ Compatible | contract + vectors |
| Patients, exams | `vault.patients`, `vault.exams` (versioned documents) | ✅ Compatible | contract + vectors |
| Files and folders | `vault.drives` (`/nodes`: context, reserve, `PUT`, confirm, multipart, list, read, folders) | ✅ Compatible | contract + vectors |
| Older tokens | `dgn_sk1_…`, `apikey-<jwt>` | ❌ Refused | unit tests |

The CLI (`diagnos[cli]`) and the API (`diagnos[api]`) are thin shells over the SDK: every command and route inherits
its row.

"Verified by contract" means the SDK's side is pinned in
[`contracts/diagnos-sdk-diagnos-vault.json`](../contracts/diagnos-sdk-diagnos-vault.json) and the vault replays it in
its own repository (provider verification). "Vectors" are bytes made by the vault's and the web app's own code
([`envelope/`](../apps/sdk/tests/vectors/envelope), [`node_object.json`](../apps/sdk/tests/vectors/node_object.json)
and the others next to them): what the SDK writes is what the web app opens, and the other way round.

## Patients and exams

- A patient belongs to exactly one security group, and its key is wrapped under that group's key. An exam's key is
  wrapped under its **patient's** key, so exams always live in the patient's group: `exams.create` takes
  `security_group` only as a check.
- Writing is context → reserve → signed `PUT` → commit. Every version is sealed for its own place, so a body the vault
  moved to another patient or version does not open.
- Every write carries the sealed summary, so lists open without downloading any version — `vault.patients.list()`
  returns them already decrypted.
- Reading follows the web app's rule: the editor's draft wins when it is newer than the latest version
  (`include_draft=False` reads committed versions only).
- Archive and delete are flag changes without a new version (`restore` undoes a delete).
- `expected_latest_version_id` makes the vault refuse a write if someone saved in between; a reservation that finds
  another writer's pending version is retried briefly, then raised.
- A published exam is frozen. `exams.update(..., revision=True)` opens a correction on purpose.
- When an admin rotates a group's key while a creation is under way, the SDK reads the log again and retries once.

### Known limits

- **The patient's `file` stream** (the web editor's rich document) is not exposed; the SDK reads and writes the
  structured `data` stream.
- **Identity documents** (`identifiers[].value`, e.g. CPF) are sealed by the vault's sensitive-data route, which the
  external API does not offer. The SDK carries existing values through a read-modify-write untouched and refuses a
  plain-text value.
- **Anonymization precision**: the web app truncates every date to the workspace's `time_precision` before
  encrypting. The external API does not expose that setting; set `DIAGNOS_TIME_PRECISION` to the workspace's value
  and the SDK applies the same truncation.
- **Drafts** are read, never written: the SDK's writes are committed versions.
- **Report templates** have no external route; they are only in the web app.

## Files and folders

- Every file and every folder is a node with its own key, wrapped under its owner's: the group's, or the patient's
  when it belongs to a patient or to one of its exams. Its name and type are sealed under that key.
- The object is a run of 5 MiB segments, each with a key of its own. A file of up to 5 MiB goes up in one signed
  `PUT`; a larger one is multipart, one segment per part, signed in waves of up to 200 as the upload advances, and
  aborted on failure so the vault releases the reserved bytes at once.
- The SDK opens the multipart upload itself, with a temporary credential the vault locks to that one object. The
  SSE-C key is part of that signature, and the vault never sees it.
- Up to 100 files per reservation. Folders: `create_folder`, and `parent_id` on upload and list.
- Reading needs only the node id.

### Known limits

- **Files of an exam are private attachments.** The SDK does not ask for media processing, so thumbnails and
  web-friendly versions of what it uploads are not produced. In the web app a person grants that, exam by exam.
- **An exam takes PDF, DICOM, image and video files.** Anything else is refused before it is encrypted; upload it to
  the patient, without `exam_id`.
- **Delete, move and rename** have no external route yet.
- **Listing by patient** has no filter yet: list by group, exam or folder.
- **Upload progress**: `upload_many` blocks per batch of 100; there is no per-byte progress callback yet.
- **Names are paths**: the web app may seal a relative path as a file's name. The CLI and the API only ever use its
  last segment as a local file name.
- **Closing a multipart upload against real storage** has not been exercised from this repository. The contract pins
  the vault's routes and the vectors pin the signature, but a local vault has no R2 endpoint to close an upload on.

## Token and session

- **Getting a token.** The web app does not issue tokens: it shows `diagnos connect --link '…'`, which would create the
  token on your machine and ask an admin to approve it. That command is not here yet, and cannot be: to ask, it needs
  the workspace, the link's terms and the admins' log, and the vault only answers that to a person signed in to the web
  app. Until the vault opens that route to a machine without an account, **there is no public way to get a `dgn_sk2_`
  token**. `diagnos login` stores one you already have.
- **A cloned machine**: every key is drawn from the operating system's generator. The vault does not send service
  accounts extra entropy, so a virtual machine restored from a snapshot must let its system reseed before it writes.

Follow progress in the [issue tracker](https://github.com/diagnos-tech/integration/issues).
