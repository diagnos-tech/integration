# Migrating

**English** · [Português (Brasil)](MIGRATING.pt-BR.md)

Two migrations, newest first: to the `dgn_sk2_` token and the vault behind `api.diagnos.health` (the next release), and
from the former `imgexam` packages to `diagnos` (`0.1.0`).

## To the `dgn_sk2_` token and the new vault (unreleased)

The next release speaks the vault's new protocol from end to end, and **only that one**: no earlier token opens a
session, and earlier releases of this SDK do not work against the new vault. Data did not move either: records and files
sealed by an earlier release stay unreadable to this one, and the other way round.

Four things are new:

- **The token carries your workspace's fingerprint.** `dgn_sk2_…` is one line of about 145 characters. The SDK uses the
  fingerprint to check a log your admins sign, and accepts a group key only if that log names it.
- **The signature covers the host.** A request signed for `api.diagnos.health` is refused anywhere else.
- **Every record has a key of its own, bound to its place.** An exam's key lives under its patient's, so an exam is always
  in its patient's security group.
- **The vault's address** is `https://api.diagnos.health`.

### Four steps

1. **Upgrade** the package, the CLI or the image.
2. **Get a new token.** It is born on the machine that will use it, and a workspace admin approves it —
   [Authentication](docs/guides/authentication.md#the-service-account-token) explains how, and which part is not ready
   yet. **Do not upgrade before you have one.**
3. **Store it.**

   | Where it runs | How |
   |---|---|
   | a workstation | `diagnos login` — paste it; it is checked, proven against the vault and kept in the system keyring. Do it even if you logged in before: the keyring files a token under the vault's address, and the address changed |
   | a server | OpenBao: `diagnos login --store openbao` with a writer token — the Compose stack has a `login` service for it ([Deploying](apps/api/deploy/README.md)) |
   | CI, an ephemeral container | `DIAGNOS_TOKEN`, straight from the secret store |

   Unset `DIAGNOS_API_TOKEN`: nothing reads it any more. If you set `DIAGNOS_VAULT_URL` by hand, point it at
   `https://api.diagnos.health` or remove it.
4. **Revoke the old key** in *Settings → Service accounts*.

If a proxy of yours stands between the SDK and the vault, it has to forward the original `Host` header: a request that
arrives under another name fails with `CredentialSignatureError`.

### What changed in your code

| Before | After |
|---|---|
| `DIAGNOS_API_TOKEN`, `Diagnos(token="apikey-…")`, `Settings(api_token=…)`, `LegacyTokenWarning` | gone; a token is `dgn_sk2_…`, in `DIAGNOS_TOKEN`, the keyring or OpenBao |
| the enrollment: `Diagnos(on_prompt=…)`, `EnrollmentPrompt`, `EnrollmentDeniedError`, `EnrollmentExpiredError` | gone; no person approves a session |
| `Diagnos(auto_unseal=…)` and the session saved in OpenBao | gone; a restart opens a new session, and OpenBao keeps only the token |
| `vault.account_id`, `vault.name`, `vault.email`, `vault.token_kind` | `vault.identity` and `vault.key_id` |
| `vault.exams.create(…, security_group=…)`, required | optional, and only a check: the exam goes to its patient's group; a different one raises `InputError` |
| `index.document_id` in JSON | `index.patient_id`, and `index.exam_id` on an exam. In Python, `index.document_id` still works |
| `index.meta["patient_id"]`, `index.meta["report_status"]` | `index.patient_id`, `index.report.status` (or `exam.report_status`) |
| `index.is_archived`, `index.is_deleted` in JSON | `index.lifecycle.is_archived`, `index.lifecycle.is_deleted`. In Python, both names still work |
| `node.mime_type` | sealed now: `drive.metadata_of(node).mime_type` |
| any file on an exam | PDF, DICOM, images and videos; another type raises `InputError` (upload it to the patient, without `exam_id`) |
| updating a published exam | `ConflictError` `DocumentPublished`, unless you pass `revision=True` |

In the command line, `diagnos session start`, `diagnos session lock`, `DIAGNOS_AGENT` and `DIAGNOS_AGENT_IDLE_MINUTES` are
gone, and `--json` no longer has `token_kind`, `agent` or `agent_stopped`. In the REST API, `GET /v1/session` returns
`key_id` instead of `account_id`, and `security_group` is optional when creating an exam.

In a deployment, OpenBao's policy got narrower (the API may only read the token) and `.env` no longer needs
`DIAGNOS_WORKSPACE_ID` or `DIAGNOS_ACCOUNT_ID` — [Compose](apps/api/deploy/compose/README.md#the-diagnos-token) has the
upgrade.

### Errors you may meet while migrating

| Exception | What it means | What to do |
|---|---|---|
| `ConfigError` "No diagnos token found" | not in `DIAGNOS_TOKEN`, the keyring or OpenBao | `diagnos login`, or set `DIAGNOS_TOKEN` |
| `TokenError` "is not a diagnos service account token" | a `dgn_sk1_` or `apikey-` token | get a new token |
| `TokenError` "truncated or was pasted wrong" | the CRC does not match: part of the token is missing | copy it again, whole |
| `TokenStoreError` | `diagnos login` found no keyring that encrypts at rest and no OpenBao | use a secure keyring or configure OpenBao; in CI, `DIAGNOS_TOKEN` |
| `CredentialSignatureError` | a signature does not verify: another token, or a request that changed on the way | store the token again, whole; look for a proxy that rewrites requests or their `Host` |
| `CredentialUnknownError` | the vault has no such key | check `DIAGNOS_VAULT_URL` points where the token was created |
| `TrustError` | the log your admins sign does not lead to this token | ask an admin for a new token; if it persists, have the admin compare the workspace's fingerprint |
| `GroupKeyUnavailable` | the token was not granted the group, or its key was not delivered yet | ask an admin |
| `ClockSkewError` | this machine's clock is more than 60 s off; the message shows by how much | turn on automatic time (NTP) |

## From imgexam (0.1.0)

This project was renamed from `imgexam` to `diagnos`, and its three packages became one, `diagnos`, with extras.
Nothing was published to PyPI under any of the old names. This guide is for anyone who ran an internal or
from-source checkout of the former `imgexam` monorepo, or of the short-lived three-package `diagnos` layout
(packages, a vendored copy, or a deployment built from source), and is moving that checkout to this repository.

`0.1.0` is the first version of `diagnos` ever published — see [`CHANGELOG.md`](CHANGELOG.md). It restarts the
versioning at `0.1.0` regardless of what `imgexam`'s internal version numbers were.

### What changed

#### Packages, modules, classes, exceptions

| Before (`imgexam`) | After (`diagnos`) |
|---|---|
| package `imgexam` | package `diagnos[sdk]` |
| package `imgexam-cli` | package `diagnos[cli]` |
| package `imgexam-api` | package `diagnos[api]` |
| import `imgexam` | import `diagnos` |
| import `imgexam_cli` | import `diagnos.cli` |
| import `imgexam_api` | import `diagnos.api` |
| class `Imgexam` | class `Diagnos` |
| exception `ImgexamError` | exception `DiagnosError` |
| exception `ImgexamPermissionError` | exception `DiagnosPermissionError` |

```python no-run
# before
from imgexam import Imgexam, ImgexamError

# after
from diagnos import Diagnos, DiagnosError
```

#### CLI command and Docker image

| Before | After |
|---|---|
| `imgexam` (command) | `diagnos` (command) |
| `imgexam-api` (Docker image) | `ghcr.io/diagnos-tech/diagnos-api` (Docker image) |

#### From three packages to one

Before `0.1.0` shipped, the project was briefly three packages — `diagnos` (the SDK), `diagnos-cli` and
`diagnos-api`. It is now one, `diagnos`, whose base installs no dependency at all and whose layers are extras. Code
that only does `from diagnos import …` keeps working unchanged, as long as the `sdk` extra is installed.

| Before | After |
|---|---|
| `pip install diagnos` (it was the SDK) | `pip install "diagnos[sdk]"` — plain `diagnos` is now the base, with no dependencies |
| `pipx install diagnos-cli`, `diagnos-cli[openbao]` | `uv tool install "diagnos[cli]"` or `pipx install "diagnos[cli]"`, `diagnos[cli,openbao]` |
| `diagnos-api`, `diagnos-api[dev]` | `diagnos[api]`, `diagnos[dev-certs]` |
| import `diagnos_cli`, `diagnos_api` | import `diagnos.cli`, `diagnos.api` |
| `python -m diagnos_api` | `python -m diagnos.api` (or `diagnos-api`) |
| logger `diagnos_api` | logger `diagnos.api` |
| `docker build -f apps/api/Dockerfile .` | `docker build --target api .` — or the signed `ghcr.io/diagnos-tech/diagnos-api` |
| `uv sync --all-packages`, `uv run --package …` | `uv sync`, `uv run …` — every extra is installed for development |

#### Default vault URL

The default vault URL changed from the previous internal address to `https://vault.diagnos.health`. If you set
`DIAGNOS_VAULT_URL` (see below) explicitly, this does not affect you.

#### Environment variables

Every `IMGEXAM_*` environment variable was renamed to `DIAGNOS_*`, with no other change in meaning or accepted
values:

| Before | After | Where it is read |
|---|---|---|
| `IMGEXAM_API_TOKEN` | `DIAGNOS_API_TOKEN` | SDK (`transport/config.py`, `transport/token.py`), CLI, API |
| `IMGEXAM_VAULT_URL` | `DIAGNOS_VAULT_URL` | SDK (`transport/config.py`), CLI (`--vault-url` override) |
| `IMGEXAM_TIMEOUT_SECONDS` | `DIAGNOS_TIMEOUT_SECONDS` | SDK (`transport/config.py`) |
| `IMGEXAM_SSE_C` | — (removed: files always use SSE-C, like the web app; documents never do) | — |
| `IMGEXAM_HARDEN_PROCESS` | `DIAGNOS_HARDEN_PROCESS` | SDK (`transport/config.py`), Rust enclave (`apps/sdk/native`) |
| `IMGEXAM_MEMORY_LOCK` | `DIAGNOS_MEMORY_LOCK` | Rust enclave (`apps/sdk/native/src/locked/mod.rs`, `error.rs`) |
| `IMGEXAM_API_MTLS_CA_FILE` | `DIAGNOS_API_MTLS_CA_FILE` | API (`diagnos/api/settings.py`), deploy manifests |
| `IMGEXAM_API_TLS_CERT_FILE` | `DIAGNOS_API_TLS_CERT_FILE` | API (`diagnos/api/settings.py`), deploy manifests |
| `IMGEXAM_API_TLS_KEY_FILE` | `DIAGNOS_API_TLS_KEY_FILE` | API (`diagnos/api/settings.py`), deploy manifests |
| `IMGEXAM_API_HOST` | `DIAGNOS_API_HOST` | API (`diagnos/api/settings.py`) |
| `IMGEXAM_API_PORT` | `DIAGNOS_API_PORT` | API (`diagnos/api/settings.py`), deploy manifests |
| `IMGEXAM_API_ALLOWED_CLIENT_CN` | `DIAGNOS_API_ALLOWED_CLIENT_CN` | API (`diagnos/api/settings.py`) |
| `IMGEXAM_WORKSPACE_ID` | `DIAGNOS_WORKSPACE_ID` | deploy-time only — OpenBao policy bootstrap (`apps/api/deploy/k8s/openbao/`, `apps/api/deploy/compose/openbao/`) |
| `IMGEXAM_ACCOUNT_ID` | `DIAGNOS_ACCOUNT_ID` | deploy-time only — OpenBao policy bootstrap (`apps/api/deploy/k8s/openbao/`, `apps/api/deploy/compose/openbao/`) |

`OPENBAO_*` variables (`OPENBAO_ADDR`, `OPENBAO_TOKEN`, `OPENBAO_TOKEN_FILE`, `OPENBAO_MOUNT`,
`OPENBAO_PATH_PREFIX`, `OPENBAO_NAMESPACE`) were never `IMGEXAM_`-prefixed and are unchanged — OpenBao is a separate
product with its own naming. One of them changes behaviour, though: see the next section.

#### OpenBao auto-unseal: the default KV path prefix

The **default** value of the OpenBao KV path prefix (`DEFAULT_OPENBAO_PATH_PREFIX` in
`src/diagnos/transport/config.py`) changed from `"imgexam"` to `"diagnos"`. It is still overridden by the
`OPENBAO_PATH_PREFIX` environment variable, whose name did not change.

If you already run OpenBao auto-unseal against an `imgexam` deployment and upgrade in place without setting
`OPENBAO_PATH_PREFIX`, the SDK will start reading and writing under `diagnos/...` instead of `imgexam/...` — a path
that does not exist yet, so it will look like the saved session vanished. You have two options:

1. **Keep the old path.** Set `OPENBAO_PATH_PREFIX=imgexam` explicitly, and nothing else changes.
2. **Re-enroll.** Leave the new default (`diagnos`) in place and go through the enrollment/approval flow again; the
   SDK will save the new session under the new prefix on first success.

Either is safe — there is no silent data loss, only a saved session that needs to be found again or re-created.

#### What did NOT change, on purpose

Two categories of constant were deliberately **not** renamed, because they are persisted cryptographic wire
constants rather than product names:

- The `imgexam-*-v1` HKDF/AAD labels (`src/diagnos/crypto/hkdf.py`, `hybrid.py`, `keys.py`,
  `apps/sdk/native/src/hybrid/`) — for example `imgexam-sdk-hybrid-seal-v1`, `imgexam-patient-dek-v1`,
  `imgexam-drive-node-key-v1`.
- The OpenBao static seal key id `imgexam-static-v1` (`apps/api/deploy/k8s/autounseal/static/seal.hcl`).

Renaming any of these would make every piece of ciphertext already produced under the old label — or an existing
OpenBao static-seal install keyed to `imgexam-static-v1` — permanently unreadable. They are documented as frozen
next to their definitions and in [`CONTRIBUTING.md`](CONTRIBUTING.md); do not rename them in a fork or a patch.

### Find/replace checklist

Going through a checkout or a downstream fork, in roughly the order that will catch the most with the least risk of
a false match:

- [ ] Package names in your own `pyproject.toml`/`requirements`: `imgexam` → `diagnos[sdk]`, `imgexam-cli` →
      `diagnos[cli]`, `imgexam-api` → `diagnos[api]`.
- [ ] Python imports: `from imgexam` / `import imgexam` → `diagnos` (and `imgexam_cli`/`imgexam_api` →
      `diagnos.cli`/`diagnos.api`). Careful with a
      plain substring replace here — do it as import statements, not free text, or you will also touch the frozen
      `imgexam-*-v1` labels below.
- [ ] `Imgexam` → `Diagnos`, `ImgexamError` → `DiagnosError`, `ImgexamPermissionError` → `DiagnosPermissionError`.
- [ ] Every `IMGEXAM_*` environment variable in your shell profiles, `.env` files, CI secrets, Kubernetes
      `ConfigMap`/`Secret` manifests and Docker Compose files, per the table above.
- [ ] The `imgexam` CLI command → `diagnos` in scripts, cron jobs, systemd units, shell aliases.
- [ ] The `imgexam-api` Docker image reference → `ghcr.io/diagnos-tech/diagnos-api`, pinned by digest, in Compose
      files, Kubernetes manifests, CI.
- [ ] If you pin the vault URL: confirm it still points where you intend — the default changed, per above.
- [ ] If you use OpenBao auto-unseal: decide between the two options in the section above (`OPENBAO_PATH_PREFIX` or
      re-enroll) **before** deploying the rename, not after.
- [ ] **Leave untouched**: every `imgexam-*-v1` string in `crypto/`, `native/src/hybrid/`, `apps/sdk/tests/vectors/`,
      and `imgexam-static-v1` in `apps/api/deploy/k8s/autounseal/static/seal.hcl`.

### A one-liner to adapt

This covers the mechanical renames only — imports, the class/exception names, the CLI command, and the Docker image.
It deliberately does **not** touch environment variables (review those by hand against the table above, since some
live in secrets you don't want a blind rewrite near) or anything under `crypto/`, `native/src/`, `apps/sdk/tests/vectors/`
or `autounseal/` (the frozen `imgexam-*-v1` / `imgexam-static-v1` labels):

```sh
# Adjust the file list to your checkout; run on a clean git tree so you can review the diff.
grep -rlZ --include='*.py' --include='*.toml' --include='*.md' \
  -e 'imgexam' -e 'Imgexam' . \
  --exclude-dir={.git,crypto,native,vectors,autounseal} \
  | xargs -0 perl -pi -e '
      s/\bimgexam_(cli|api)\b/diagnos.$1/g;
      s/\bImgexam(PermissionError|Error)?\b/Diagnos$1/g;
      s/\bimgexam\b(?!-[a-z0-9-]*-v\d)/diagnos/g'
git diff   # review before committing — this is a blunt instrument
```

Adapt the `--exclude-dir` list and file globs to your own checkout's layout, and always review the diff: a blind
pass can still hit a string you did not expect; the `(?!…-vN)` guard keeps the frozen `imgexam-*-vN` labels intact.
