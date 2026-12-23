# Changelog

All notable changes to `diagnos` — the package, its extras and its images — are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/). The package and its two images are versioned and released together.

This file is English-only and exempt from the repository's bilingual-documentation pairing rule
(`scripts/check_docs.py`).

## [Unreleased]

The next release speaks the vault's new protocol from end to end, behind `https://api.diagnos.health`, and only that
one: earlier tokens are refused, and records sealed by earlier releases are not readable.
[`MIGRATING.md`](MIGRATING.md#to-the-dgn_sk2_-token-and-the-new-vault-unreleased) has the steps.

### Known gap

- There is no public way to get a `dgn_sk2_` token yet: `diagnos connect` waits for a route on the vault
  ([`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md#token-and-session)). Do not release before it.

### Security

- **The request signature covers the host.** `@authority` joins `@method`, `@path`, `@query` and `content-digest` in the
  RFC 9421 components, so a request captured by another server is worthless at the vault. Any proxy in between must
  forward the original `Host`.
- **The vault cannot slip in a key.** The token carries the workspace's fingerprint; the SDK follows the log the
  workspace's admins sign, checks every signature (Ed25519 and ML-DSA-65) and every transition, and accepts a group key
  only when it matches the log. Anything else raises `TrustError`.
- **Ciphertext is bound to its place.** XChaCha20-Poly1305 with padding, under a key derived for each patient, exam,
  version or file, with the ids and the vault's `security_context` as associated data. Document objects now carry SSE-C
  too.
- OpenBao's policy for the API is reduced to *reading* the token. Nothing else is stored: session and group keys live
  only in memory.

### Added

- `TrustError` and `InputError`, both under `DiagnosError`; in the CLI they exit with `3` and `1`, in the REST API they
  answer `502 trust_error` and `400 invalid_input`.
- `FileMetadata` and `metadata_of(node)`: a file's sealed name and MIME type. `patient_id=` on uploads and folders, for
  files that belong to a patient.
- `exams.update(..., revision=True)` opens a correction of a published exam.
- When an admin rotates a group's key during a creation, the SDK reads the log again and retries once; records under
  older keys stay readable.

- **`npx diagnos`, the Node.js wrapper** (`wrappers/ts`, on npm as `diagnos`). The same four commands as
  `pip install diagnos` — `docs`, `version`, `setup sdk|cli|api`, `help` — with the same safeguards (every command
  shown and confirmed first, no shell, no installer ever downloaded, the API image verified by its pulled digest)
  and the same `--json` shapes, checked against `wrappers/contract.json`. No dependencies and no install scripts.
  Every other command is handed to the Python `diagnos` once its CLI is installed. Its version follows the release
  it sets up: `diagnos@0.1.0` on npm installs `diagnos==0.1.0` and the `0.1.0` image.

### Changed

- **Breaking:** the token is `dgn_sk2_…`; `dgn_sk1_…` is refused before any network call. The session HMAC uses the
  `diagnos-request-v2` format.
- **Breaking:** an exam lives in its patient's security group. `security_group` on `exams.create` (and in the REST API)
  is optional and only checked.
- **Breaking:** `DocumentIndex` and `DriveNode` follow the vault's new shape (`patient_id`/`exam_id`, `lifecycle`,
  `report`, `encrypted_summary`, `storage`); `meta` and `mime_type` are gone from them.
- **Breaking:** an exam takes PDF, DICOM, image and video files only.
- Files are sealed in 5 MiB segments, one per part of a multipart upload, which the SDK opens itself with a temporary
  credential. A file above 5 MiB is multipart.
- **Breaking:** the default `DIAGNOS_VAULT_URL` is `https://api.diagnos.health`. The keyring files a token under that
  address: run `diagnos login` again.
- The contract has 45 interactions over 19 provider states, multipart included.

### Removed

- **Breaking:** the `apikey-` token (`DIAGNOS_API_TOKEN`, `Settings.api_token`, `LegacyTokenWarning`) and its
  enrollment (`on_prompt`, `EnrollmentPrompt`, `EnrollmentDeniedError`, `EnrollmentExpiredError`).
- **Breaking:** saving the unlocked session in OpenBao (`auto_unseal`), and the CLI's session agent (`diagnos session`,
  `DIAGNOS_AGENT`, `DIAGNOS_AGENT_IDLE_MINUTES`).
- **Breaking:** `Diagnos.account_id`, `.name`, `.email` and `.token_kind`; `account_id` in `GET /v1/session`.
- The `random_seed` of each response, which the vault no longer sends: keys come from the operating system's generator.

## [0.2.0] - 2026-10-15

`0.2.0` replaces the service account's `apikey-` token with a **service account token**, `dgn_sk1_…`: one line whose
32-byte seed derives four keys — Ed25519 and ML-DSA-65 (FIPS 204) sign every request, and the vault requires both;
X25519 and ML-KEM-768 (FIPS 203) open the keys the vault hands back — classic and post-quantum together, so breaking
one algorithm is not enough. The token is the identity *and* the key: the enrollment with a link, a six-digit code and
an admin approving each process is gone. The `apikey-` token keeps working, with a deprecation warning and its
enrollment, until the vault stops accepting it on **2027-04-15** —
[`MIGRATING.md`](MIGRATING.md) covers the move to the current token.

### Added

- **Service account token.** `dgn_sk1_<base64url(key_id(16) ‖ seed(32) ‖ workspace_id ‖ crc32)>`, about 100
  characters, shown once by the web app. Its CRC-32 is checked before any network call, so a token cut short or
  pasted wrong fails with "truncated or pasted wrong" (`TokenError`, with a machine-readable `reason`) instead of a
  confusing 401. The seed moves into the Rust enclave the moment the text is parsed, where HKDF-SHA-256 derives the
  four keys; the seed and the private keys never reach the Python heap. `repr`/`str` show only the identity
  (`svc_<hex>@<workspace_id>.diagnos.health`), a token refuses to be pickled, and no error or traceback carries its
  text. `DiagnosToken` (`parse`, `from_env`, `identity`, `key_id`, `workspace_id`).
- **Hybrid request signature (RFC 9421).** Every request to `/api/external/v1` carries `Signature-Input`, `Signature`
  — Ed25519 and ML-DSA-65 (pure mode, context `diagnos-sa-request-v1`) over the same signature base of `@method`,
  `@path`, `@query` when there is one, `content-digest` when there is a body, `created`, `keyid="svc_<hex>"`, a 16-byte
  `nonce` and `alg="ed25519+ml-dsa-65"`; 3373 bytes — and, with a body, `Content-Digest` (RFC 9530). No
  `Authorization` header is sent. Every attempt, retries included, gets a fresh nonce. The session HMAC
  (`X-Signature-*`) is unchanged.
- **Sessions without pairing.** `POST /workspaces/{ws}/session`, signed by the token, returns the session keys and the
  keys of the token's security groups sealed to its X25519 + ML-KEM-768 pair; the enclave opens them. No prompt, no
  approval. When the vault answers `SessionNotFound`, the SDK opens a new session and retries the call once.
  `lock()` uses `POST /workspaces/{ws}/session/lock`.
- **Where the token lives.** `token=` / `--token`, then `DIAGNOS_TOKEN` (CI and ephemeral containers), then the system
  keyring, then OpenBao at `<OPENBAO_PATH_PREFIX>/token` (a server). `save_token()` / `forget_token()` and
  `Settings.without_token()`; `Diagnos(token=…)`, `Diagnos.from_env(env=None, **options)` (never the keyring),
  `Settings.token` and `Settings.from_env(env, *, token=…, keyring=…)`.
- **`diagnos login`** reads the token with hidden input, checks its CRC, proves it with a session, and stores it: in
  the system keyring when there is one that encrypts at rest (plain-text and "null" backends such as `keyrings.alt`'s
  count as none), else in OpenBao, else it refuses with `TokenStoreError` explaining both options. Never in a text
  file. `--store keyring|openbao` narrows the choice. **`diagnos logout`** forgets it; **`diagnos whoami`** proves the
  token and prints its identity, where it came from and its groups (`Diagnos.whoami()` → `Whoami`). The CLI says once
  when the token came from the environment in an interactive terminal.
- `Diagnos.identity`, `Diagnos.email`, `Diagnos.token_kind` (`"hybrid"` or `"legacy_apikey"`) and
  `Diagnos.token_source`.
- Typed errors for every credential failure, each one saying exactly what to do: `CredentialError` (catch-all),
  `CredentialSignatureError`, `CredentialReplayError`, `ClockSkewError` (with `skew_seconds` and `server_time`,
  read from the error's `server_time` or the response's `Date`, and printed as "N s ahead/behind the vault"),
  `CredentialRevokedError`, `CredentialExpiredError`, `CredentialUnknownError` (all `AuthenticationError`),
  `WorkspaceMismatchError` and `ScopeMissingError` (with `resource`, `action` and `security_group_id`; both
  `DiagnosPermissionError`), one per vault code. `VaultError.details` carries the error's recovery data.
  `TokenError` and `TokenStoreError` are `ConfigError`s.
- The enclave derives and signs with Ed25519 (`ed25519-dalek`) and ML-DSA-65 (`ml-dsa`), checked byte for byte
  against the vault's `service-account-token-v1.json` vectors (Rust and Python), and fuzzes the token decoder.
- Deployment: the token goes into OpenBao, never into `.env` or a Kubernetes Secret. The Compose stack gains a
  `login` service (`docker compose --profile login run --rm login`) and a `diagnos-token-writer` policy whose token
  only the `login` service mounts; the API's `diagnos-sdk` policy may only *read* `secret/diagnos/token`.
- cargo-fuzz targets for the enclave's AEAD, secretstream, hybrid-seal and token parsers, run weekly (`make fuzz`
  locally).
- CodeQL analysis of the Python package, the Rust enclave and the workflows on every pull request.
- Every release carries its SLSA provenance (`diagnos-<version>.intoto.jsonl`) and a signed CycloneDX SBOM of its
  Python dependencies (`diagnos-<version>.cdx.json`).

### Changed

- `diagnos login` stores the token instead of enrolling; keeping one approved session for the commands that follow
  — the legacy token's flow — is now `diagnos session start`.
- `Diagnos.name` is the service account's short name (the slug) with the legacy token, no longer the full address —
  that is `Diagnos.email`. With the token, `name`, `email` and `account_id` are `None` (its identity is the key
  itself); the REST API's `GET /v1/session` returns `account_id: null` in that case.
- OpenBao auto-unseal is **off by default with the service account token**: a restart costs one signed request, and a
  saved session would keep the group keys in OpenBao, where they outlive a revocation of the token.
  `Diagnos(auto_unseal=True)` (or `diagnos session start --auto-unseal`) still turns it on, keeping the session at
  `<prefix>/<workspace_id>/<key_id>`. The legacy `apikey-` token keeps it on by default whenever `OPENBAO_ADDR` is
  set, since its restart would otherwise wait for an approval.
- `diagnos-api` reads the token like the SDK — from OpenBao in a deployment — and its `dev-certs` hint suggests
  `diagnos login`.
- A `CredentialClockSkew` answer re-syncs the clock against `GET /time` and retries once, like
  `SignatureTimestampSkew`; `CredentialReplayed` is never retried, because the first copy may have gone through.
- The contract (`contracts/diagnos-sdk-diagnos-vault.json`) describes the token's hybrid signature on every
  interaction, opens a session with real seals to the token's keys, covers a revoked token and the token's lock, and
  keeps the legacy token's enrollment and lock.
- The PyPI summary is now "SDK, CLI & API to integrate with diagnos.health".
- Releases: `main` is fast-forwarded to the `develop` commit being released, never merged into, so both branches keep
  one linear history; Package runs on that push.

### Deprecated

- `DIAGNOS_API_TOKEN` / `Diagnos(token="apikey-…")` / `--token apikey-…`: still accepted, with a
  `LegacyTokenWarning` (a `DeprecationWarning`, attributed to the caller's line) and one log line per process, and
  still enrolled with an admin's approval. The vault stops accepting the token on 2027-04-15.

### Fixed

- The Compose OpenBao bootstrap's `_json_bool` used a basic regular expression, so `(true|false)` never matched:
  `is_initialized` was always false, and a second `docker compose up` re-ran `bao operator init` and failed. It now
  uses an extended one (the Kubernetes copy too).
- The Rust enclave's secretstream panicked (a `PanicException` in Python) on associated data longer than 16 bytes,
  instead of authenticating it: the padding arithmetic underflowed. Found by the new fuzz targets. The SDK's own file
  encryption passes no associated data and was not affected.

## [0.1.0] - 2026-10-13

`0.1.0` is the first version of `diagnos` ever published — see
[`MIGRATING.md`](MIGRATING.md) if you are coming from an internal or from-source checkout of the former `imgexam`
monorepo.

### Added

- **One package, `diagnos`, with extras.** `pip install diagnos` is the base: no dependencies at all, and four
  commands — `diagnos docs` (Help Center, Developer Central, Trust Center), `diagnos version` (version, interpreter,
  platform and installed extras, `--json` too), `diagnos setup` and `diagnos help`. `diagnos[sdk]` adds the SDK
  (`from diagnos import Diagnos`), `diagnos[cli]` the full command line, `diagnos[api]` the REST API (`diagnos-api`);
  `openbao` and `dev-certs` sit on top. `import diagnos` works on the base install, and a missing extra raises
  `MissingExtraError` naming the command that adds it. `diagnos-cli` and `diagnos-api` are no longer separate
  packages; [`MIGRATING.md`](MIGRATING.md) maps the old names.
- `diagnos setup sdk | cli | api`: installs one layer step by step — the SDK into your project with `uv add`, the CLI
  into the environment that runs `diagnos` (or as a `uv tool`), the API as its signed image with Docker. Every
  command is shown first and confirmed once (default no); `--dry-run` and `--yes` for scripts. The API image is
  verified by the pulled digest with cosign (3.1.3+) against the release workflow's identity, and the `docker run` is
  printed by that digest. A missing `uv` or Docker exits with `69` and its install page — nothing is ever installed
  behind your back.
- `wrappers/contract.json`: the language-neutral contract of the four base commands, for wrappers in other
  languages; the Python base is tested against it.
- Signed releases: every wheel, the sdist and `SHA256SUMS` carry a cosign keyless signature and a SLSA provenance
  attestation; PyPI gets PEP 740 attestations through Trusted Publishing; the GitHub release attaches every file,
  bundle and the commands that verify them ([`SECURITY.md`](SECURITY.md#verifying-a-release)).
- Images on GHCR, for `linux/amd64` and `linux/arm64`: `ghcr.io/diagnos-tech/diagnos-api` and
  `ghcr.io/diagnos-tech/diagnos` (the CLI), built from the released wheels, with SBOM and provenance, signed by
  digest. They run as uid `10001` with root-owned, read-only code and no pip or uv.

- Renamed the project from `imgexam` to `diagnos`, end to end: packages (`imgexam` → `diagnos`, `imgexam-cli` →
  `diagnos-cli`, `imgexam-api` → `diagnos-api`), modules (`imgexam` → `diagnos`, `imgexam_cli` → `diagnos_cli`,
  `imgexam_api` → `diagnos_api`), the public class (`Imgexam` → `Diagnos`) and exceptions (`ImgexamError` →
  `DiagnosError`, `ImgexamPermissionError` → `DiagnosPermissionError`), every `IMGEXAM_*` environment variable to
  `DIAGNOS_*`, the CLI command (`imgexam` → `diagnos`), the Docker image (`imgexam-api` → `diagnos-api`), and the
  default vault URL to `https://vault.diagnos.health`. See [`MIGRATING.md`](MIGRATING.md) for the full list,
  including what was deliberately left unrenamed (the `imgexam-*-v1` cryptographic labels and the OpenBao static
  seal key id).
- Consumer-driven Pact contract test suite (`contracts/`) between the SDK and the vault: `make contract` /
  `make contract-check`, a deterministic, normalized `contracts/diagnos-sdk-diagnos-vault.json`, and provider states
  covering the clock, enrollment (pending, approved, denied, forgotten), lock, patients, exams and files. See
  [`contracts/README.md`](contracts/README.md).
- `Makefile` as the single entry point for every check a contributor or CI runs (`sync`, `fmt`, `lint`, `types`,
  `test`, `cov`, `contract`, `contract-check`, `check`).
- GitHub Actions: `CI` on every pull request (lint, `mypy --strict`, the docs, the Pact contract, the Rust enclave,
  every Python suite on CPython 3.11 and 3.13 with a coverage floor, and zizmor and actionlint over the workflows),
  behind one required check; `Package` on pull requests into `main`; `Release` on `v*` tags on `main`; monthly
  grouped Dependabot updates into `develop`, whose minor and patch updates merge on their own once CI passes; and a
  weekly OpenSSF Scorecard.
- A self-hosted coverage badge, published to the orphan `badges` branch by `CI` on every release.
- Bilingual (🇺🇸/🇧🇷) documentation across the repository, enforced by `scripts/check_docs.py` (every document ships
  as `NAME.md` + `NAME.pt-BR.md`) and `scripts/check_bilingual.py` (every module, class and public function's
  docstring, Python and Rust).
- Repository layout: the three packages live under `apps/` (`apps/sdk`, `apps/cli`, `apps/api`); `contracts/`,
  `docs/` and `scripts/` stay at the root.
- `update(..., expected_latest_version_id=...)` (CLI `--expect-version`): the vault refuses the write if another
  version was saved since. Reservations that meet another writer's pending version are retried briefly (1.5 s, 3 s),
  and commits lost to the network or a `5xx` are replayed with backoff.
- Patient `tags` (sealed list labels): `create(..., tags=[...])`, `update(..., tags=...)` (`None` keeps them), CLI
  `--tag`.
- `DIAGNOS_TIME_PRECISION` / `Settings.time_precision`: truncate dates to the workspace's anonymization precision
  before sealing, as the web app does; `diagnos.truncate_timestamp` and `diagnos.to_iso_instant` for your own dates.
- `ProtocolError` for a vault answer the protocol does not allow (e.g. a signed size that is not the body's); the API
  answers it with `502` and `code: protocol_error`.
- Folders: `Drive.create_folder()`, and `parent_id=` on `upload`, `upload_many`, `list` and `iter_all` (CLI
  `files mkdir` and `--folder`; API `POST /v1/drives/{sg}/folders` and `parent_id`).
- Workspace-wide files: `vault.drives.list()`/`iter_all()` across every group the session may list, filtered by
  `security_group`, `exam_id`, `parent_id` and `include_pending`; `vault.drives.get()`, `name_of()`, `download()` and
  `iter_download()` read any file by node id alone (CLI `files list` without `--group`, `files get`/`download` by id).
- `DIAGNOS_STORAGE_HOSTS` / `Settings.storage_hosts`: presigned storage URLs are followed only over HTTPS to an
  allowed host or its subdomains — by default the user-content domain `diagnosusercontent.com` and R2's
  `r2.cloudflarestorage.com` — so ciphertext and SSE-C keys never go to a host nobody chose.
- CLI: `--group` is optional on `patients create`, `exams create`, `files upload` and `files mkdir` — it falls back to
  `DIAGNOS_GROUP`, then (for an exam) the patient's group, then the session's only group, and says which it picked;
  with several groups it stops and lists them.
- `Patients.index(id)` / `Exams.index(id)`: a document's metadata (group, versions, flags) without opening its record.
- CLI session agent: `diagnos login` keeps the session for the commands that follow, until `diagnos logout`, the idle
  timeout (`DIAGNOS_AGENT_IDLE_MINUTES`, 8 hours by default) or `SIGTERM`. The session stays in one background
  process, in the SDK's locked memory; later commands send it their arguments over a private Unix socket and it runs
  them, streaming output, prompts and exit codes back — the keys never leave that process, nothing is written to disk
  and no OS keychain is used. `DIAGNOS_AGENT=off` keeps every command in its own process. `diagnos status` shows the
  agent.
- CLI `diagnos logout`: revokes the kept session, wipes its keys and stops the agent.
- CLI global options (`--json`, `--quiet`, `--no-color`, `--token`, `--vault-url`) go anywhere on the line:
  `diagnos patients list --json` works.
- API `diagnos-api dev-certs [DIR]`: a throwaway local CA, a `localhost` server pair and a client pair in one step
  (keys `0600`, 30 days, never overwritten without `--force`; needs the `diagnos[dev-certs]` extra outside a
  checkout). `python -m diagnos.api` runs the API like `diagnos-api`.
- `diagnos.UploadSource`, exported at the top level. A `.dcm` file is typed `application/dicom`, so the vault
  classifies it.

### Changed

- **Patients and exams speak the vault's current protocol** (`vault.patients`, `vault.exams`, and the matching CLI
  commands and API routes). A document belongs to exactly one security group (`security_group=` takes one id;
  `DocumentIndex.security_group_id`); version state lives in `DocumentIndex.streams` (with `latest_version_id`,
  `versions` and `pending_version_id` shorthands for the `data` stream); patients' version routes carry
  `/streams/data`; every version is sealed under a per-version key derived from the vault's `security_context`, as a
  raw `salt ‖ nonce ‖ ciphertext` body; every write carries the sealed summary (`encrypted_index`). Pinned by vectors
  sealed with the web app's own code and by 13 new contract interactions.
- `PatientRecord` and `ExamRecord` now mirror the web app's records: `identifiers` (vault-sealed), `address`,
  `race_identity`; `report_lexical`/`report_html`, `modality`, `exam_date`. `legal_id`, `ExamRecord.description` and
  `ExamRecord.report` are gone. Dates are stored the way the web app stores them (UTC ISO 8601 instants).
- A misspelled record field (`birthdate`) is refused with the field it resembles; any other unknown field is kept, so
  a read-modify-write never drops a field the web app added. Validation errors on records never echo the value.
- `list()` returns rows with the decrypted summary (`PatientListItem`/`ExamListItem`); the CLI shows it with
  `--summary` and the API with `?summary=true` — rows stay anonymous by default.
- `get()` returns the newest content like the web app (a newer draft wins); `include_draft=False` / `--committed`
  read committed versions only.
- Archive and delete no longer re-upload the record: they are flag changes without a new version. New `restore()`
  (CLI `restore`, API `POST …/restore`) takes a document out of the trash.
- `Exams.create` no longer takes `modality=`: modality is a sealed record field; only `patient_id` is sent in clear.
- **Files speak the vault's current protocol** (`vault.drives`, CLI `files`, API `/v1/drives`): the `/nodes` routes;
  a DEK per file or folder, wrapped for its group (`imgexam-node-dek-v1`); the name sealed under it
  (`imgexam-node-name-v1`); a content key derived from the vault's `security_context`; the web app's SSE-C key (the
  content key's sister) on the `PUT`, on every multipart part and on the `GET`; up to 100 files per reservation, with
  an idempotency `client_ref` each; multipart parts signed in waves of up to 200 and aborted on failure. Pinned by
  vectors generated with the web app's upload code and by 5 new contract interactions.
- The secretstream framing now always ends with its own `FINAL` frame (empty when the size is an exact multiple of
  1 MiB), as the web app writes it; `encrypted_size()` follows.
- `DriveNode` mirrors the vault's node (`kind`, `parent_id`, `encrypted_name`, `encrypted_keys`, `media_kind`,
  `optimized_variants`, …); `StagedNode` replaces `UploadedNode`.
- `upload()` of `bytes` or an anonymous stream requires `name=`: every node carries a sealed name.
- An upload confirmed as `missing` raises `ConflictError` with code `UploadIncomplete`.
- API: a node read under another group's `{sg}` answers `404`; `limit` is bounded to 1–200.
- A missing group key (`GroupKeyUnavailable`) is a permission error: API `403` with `code: group_key_unavailable`
  (was a generic `500`), CLI exit code `3`. Listings degrade instead of failing: a file whose group key the session
  lacks is listed with `name: null` (CLI: 🔒), like document summaries.
- CLI `files … --json` prints `{node, name}` per file, the same shape as the API.
- CLI: `--file` together with inline record flags (`--legal-name`, `--title`, …) is a usage error naming the flags;
  the flags used to be dropped without a word. `--file -` reads the record from stdin.
- CLI: a bare `diagnos` prints the help with where to start and exits `0` (was `2`).

### Removed

- `DIAGNOS_SSE_C` and `Settings.sse_c`: files always use SSE-C exactly as the web app does, and documents never do,
  so there is nothing left to choose.

### Fixed

- CLI: decrypted fields, file names, vault-issued ids and the approval URL are printed literally instead of being
  parsed as `rich` markup (a `[html]` label disappeared; a record could restyle the terminal).
- API: `404` on an unknown route and `405` on a wrong method now answer with the uniform
  `{"error": {code, message, trace_id}}` envelope.
- Docker image: the build context's ignore file is at the repository root (the one under `api/` was never read, so
  local `.venv`/`target/` could reach the build), and uv is pinned to a version that reads the current `uv.lock`.
- `GET /time`: the SDK previously sent a `POST` with an id body and read nothing back, so clock sync failed before
  the first signed request; it now sends the `GET` the vault actually serves and reads the raw `{"result": <ms>}`
  response.
- The per-response entropy seed: the SDK read it from an `X-Session-Seed` header that the vault no longer sends; it
  is now read from `random_seed` in the JSON envelope of every signed response, where the vault actually puts it.
- `__version__` is now read from the installed package's metadata instead of being hard-coded, so the SDK reports
  its real version to the vault during enrollment.
- CLI `files download` without `-o` writes to the last segment of the decrypted name only: the web app stores a
  relative path there, and a name such as `../../.bashrc` could otherwise write outside the working directory. The
  API's `Content-Disposition` offers the same base name.
- Contract harness: running with `-p no:cacheprovider` no longer crashes the partial-run check.
- CLI: a local file problem (an `-o` into a directory that does not exist, an unreadable upload) prints
  `I/O error` and exits `1` instead of a Python traceback.
- CLI: `--no-color` and `NO_COLOR` drop every ANSI escape, bold and dim included, not only colors.
- API: `/openapi.json` and `/docs` require the client certificate like every other route (FastAPI mounts its own
  schema routes outside the app's dependencies); `/redoc` is gone.

### Known issues

- Multipart uploads (files above 64 MiB) are covered by unit tests, not by the contract: the vault's provider
  verification has no S3 endpoint for R2. Whether R2 accepts SSE-C on those parts is one of the questions still open
  on the vault side — see [`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md).
