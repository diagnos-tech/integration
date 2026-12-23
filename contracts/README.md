# Contract testing · SDK ↔ vault

**English** · [Português (Brasil)](README.pt-BR.md)

This is the contract-testing suite between the `diagnos` SDK (the consumer) and the vault (the provider). It runs
the real SDK against a local Pact mock server and records exactly the HTTP the SDK sent and expected, as
`diagnos-sdk-diagnos-vault.json` — the file the vault's own CI replays and verifies before it deploys.

## What consumer-driven contract testing is

In a consumer-driven contract, the *consumer* of an API (here, the SDK) writes tests that exercise its real client
code against a mock of the *provider* (the vault), and those tests generate a contract file describing every
interaction: the request the consumer sends and the response shape it needs back. The provider then replays that
same file against its real implementation ("provider verification") to prove it satisfies every consumer that
depends on it. The contract is generated from consumer tests, not hand-written — that is what "consumer-driven"
means, and it is why it cannot drift from what the SDK actually does: the file is a byproduct of tests that fail if
the SDK's real behaviour disagrees with it.

## What this suite proves, and what it doesn't

- **This suite proves**: the SDK sends exactly the requests `diagnos-sdk-diagnos-vault.json` describes, and reads
  successfully from exactly the responses it describes. Every test in `contracts/tests` drives real SDK code
  (`VaultTransport`, `open_token_session()`, `SessionManager.lock()`, the resources) against the Pact mock server, which fails the test if the
  SDK sends a request no interaction describes, or if an interaction is never exercised.
- **This suite does not prove**: that the vault actually behaves this way. That half — "provider verification" —
  runs in the vault's own (private) repository, which vendors this contract file and replays it against a real
  vault, with a provider state handler that seeds the data each interaction's `providerStates` name requires. If
  the vault's behaviour and this contract disagree, provider verification fails there, not here.
- There is **no Pact broker** in this setup. The contract travels as a committed JSON file
  (`contracts/diagnos-sdk-diagnos-vault.json`), not through a broker service; the vault's repository takes it by
  vendoring this one (directly, or via whatever mechanism that repository documents).

## How to run it

```sh
make contract         # runs the suite; on a full, passing run, regenerates the committed contract
make contract-check   # runs the suite and fails if the regenerated contract differs from the committed one
```

`make contract` is what you run after changing the SDK's HTTP behaviour or adding an interaction, before committing.
`make contract-check` is what CI runs (the `checks` job of `.github/workflows/ci.yml`) — it never rewrites the file, only
compares.

## How determinism works

A Pact file records the concrete *examples* each interaction was defined with, not just their shape — and several
of those examples (a sealed session, a sealed group key, a record) are real ciphertext the SDK has to
actually decrypt. If that ciphertext were produced with real randomness, the contract file would change on every
run even though nothing about the SDK's behaviour changed. Three things keep it stable:

1. **Fixed-label crypto oracles** (`contracts/tests/_crypto.py`). Every random input the protocol normally draws
   (ephemeral X25519 secret, ML-KEM encapsulation coin, AEAD nonces) is derived deterministically from
   a fixed string label with SHA-256 (`fixed_bytes(label)`), using independent implementations (`pynacl`,
   `kyber-py`, `cryptography` — not the SDK's own Rust enclave) so a passing contract test also cross-checks the
   enclave against a second implementation of the wire format. **This is a test oracle, never a pattern to copy**:
   reusing a nonce under a real key in production code is exactly what the SDK is built to never do.
2. **Normalization** (`contracts/tests/conftest.py::normalize`). The raw Pact output includes tool metadata
   (`metadata.pactRust`, which `pact_ffi` build wrote the file) and interactions in whatever order tests happened to
   run. Normalization drops the tool metadata and sorts interactions by `(description, providerStates)`, so the
   committed file is a pure function of the interactions themselves — a dependency bump or a reordered test file
   never produces a diff.
3. **Partial runs never rewrite the file.** `pytest_sessionfinish` only writes (or, under `--contract-check`,
   compares) when the run was the full suite and every test passed (`_is_partial_run` checks for `-k`, `-m`,
   `--lf`, or a narrowed path). Run one file or one `-k` expression while developing without fear of clobbering the
   committed contract with a partial view of it.

## Matchers vs. literals: the two rules

Straight from `_wire.py`'s module docstring, because they are the whole point of a consumer-driven contract:

1. **Only what the SDK reads goes into a response.** The vault may send more — Pact allows extra keys in a response
   body — but the contract pins exactly what the SDK would break without, nothing it merely tolerates.
2. **A value is literal when the SDK branches on it, a matcher when only its shape matters.** `"status": "approved"`,
   `"mode": "single"`, `"success": true` are literal — a renamed enum value is a broken SDK. Ids, timestamps and
   ciphertext are matchers (regex/type) — a different id from the real vault is not a broken SDK.

## Identity: the service account token

Every interaction but the clock authenticates with a service account token (`dgn_sk2_…`) signing each request with
HTTP Message Signatures (RFC 9421) — `Signature-Input`, `Signature` and, with a body, `Content-Digest` (RFC 9530) —
and **no `Authorization` header**. The token is built from fixed labels in `contracts/tests/_identity.py` (key id
`svc_<hex>`, workspace `ws-contract`), never stored. The headers are pinned by shape: the exact covered components of
that request (`"@method" "@authority" "@path"`, plus `"@query"` with a query string and `"content-digest"` with a
body), the parameter order `created`, `keyid="svc_<32 hex>"`, `nonce`, `alg="ed25519+ml-dsa-65"`, and a 3373-byte
signature (Ed25519 ‖ ML-DSA-65) in standard base64. Because `created`, `nonce` and the host are the replay's own, the
vault's provider verification must **re-sign each replayed request** with a token it created for the provider state,
exactly as it already re-signs the session HMAC (`X-Signature-*`), which stays on every session route.

The session itself is real ciphertext: `POST …/session` answers with the session sealed to the contract token's own
X25519 + ML-KEM-768 keys, by the independent oracles of `_crypto.py`. The group key is another call, `member-keys`: a
seal to the same keys, plus the signed trust log the SDK verifies from the anchor inside the token
(`contracts/tests/_trust.py` writes that log). On the provider side the state creates a real token, so the vault seals
to that one instead; only the shapes are pinned. One interaction pins a credential failure:
`401 CredentialKeyRevoked` on `POST …/session`.

## Provider states and path generators

Every interaction that needs the vault in a specific condition declares a `providerStates` entry: a name plus
parameters. The vault's provider verification runs a state handler keyed by that exact name before replaying the
interaction, and is responsible for seeding whatever that state requires. `workspace_state()` (`_wire.py`) always
adds `workspace_id`, since almost every path is scoped to a workspace.

Request paths that embed those same values use `path(example, pattern=..., expression=...)` (`_wire.py`): `pattern`
is the regex matcher the consumer side checks the path against, and `expression` is a Pact `ProviderState`
generator — a template with `${name}` placeholders that the vault's state handler fills in with the *real* ids it
just seeded, so verification exercises the vault's own workspace and patient rather than guessing the
consumer's fixed ones (`ws-contract`, `patient-contract-0001`). The placeholders currently in use:

- `${workspace_id}` — every path under `/api/external/v1/workspaces/{workspace_id}/...`.
- `${document_id}` — the id of the patient or the exam in its own routes; `${patient_id}` and `${exam_id}` where an
  interaction needs both.
- `${version_id}` — the commit path, `…/versions/{version_id}/commit`, and the version a guarded reservation expects.
- `${node_id}` and `${parent_id}` — a file, and the folder that holds it.
- `${security_group_id}` — everywhere a group is named: bodies, wrapped keys, the folder listing.
- `${upload_id}`, `${etag}`, `${last_etag}` — what storage answered about a multipart upload.
- `${security_context_value}` — the context the vault recomputes and compares on a creation.
- `${roster_digest}` — the path of the roster, `…/trust/roster/{roster_digest}`.

A value outside the path (a body field, a query parameter) is marked with `from_state(example, name)` (`_wire.py`).

Every provider state name in the current contract, and what the vault must seed for it:

| Provider state | Params | The vault must seed |
|---|---|---|
| `a service account token can open a session` | `workspace_id` | A service account with an active `dgn_sk2_` token — `POST …/session` answers `201` with the session sealed to the token's keys. |
| `the service account's key was revoked` | `workspace_id` | A service account token whose key was revoked — `POST …/session` answers `401 CredentialKeyRevoked`. |
| `an SDK session is active` | `workspace_id` | An active session of a service account token, which the vault will accept `session/lock` for. |
| `a security group key was sealed for the service account's key` | `workspace_id`, `security_group_id`, `roster_digest` | The group's current key sealed to the service account's key, the workspace's trust log with its genesis entry, and the roster that entry points at, served under `roster_digest`. The roster lists the owner first, then the service account's key. |
| `the SDK session holds the key of a security group` | `workspace_id`, `security_group_id`, `patient_id`, `node_id`, `security_context_value` | An active session whose service account belongs to `security_group_id` and may create patients and files in it, with storage budget. `security_context_value` is the context the vault recomputes for `patient_id`. |
| `a patient can receive a new exam` | `workspace_id`, `security_group_id`, `patient_id`, `exam_id`, `security_context_value` | A committed patient of that group; `exam_id` is an id nobody uses yet, and `security_context_value` the context the vault recomputes for it. |
| `an exam can receive a file` | `workspace_id`, `security_group_id`, `patient_id`, `exam_id`, `node_id` | A committed exam of a committed patient of that group; `node_id` is an id nobody uses yet. |
| `a patient has an uploaded version waiting to be committed` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | A patient with `version_id` reserved on its `data` stream and the object already uploaded, so the commit finds it. |
| `an exam has an uploaded version waiting to be committed` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | The same for an exam (no stream segment in its routes). |
| `a patient has one committed version` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | A patient with one committed `data` version, no pending version and no draft; the only live patient the service account can list. |
| `a patient has a draft newer than its latest version` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | As above, plus a `data` draft head whose `updated_at` is later than the latest version's `created_at`. |
| `a patient has a committed version and another one pending` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | One committed `data` version plus an unexpired reservation made by **another** account (the vault lets an account replace its own), so a new reservation answers `409 DocumentVersionPending`. |
| `an exam has one committed version` | `workspace_id`, `security_group_id`, `document_id`, `version_id`, `patient_id` | An exam with one committed version, and the patient it belongs to. |
| `a file was uploaded and awaits confirmation` | `workspace_id`, `security_group_id`, `node_id` | A file of the group, sent in one piece by the service account, still `pending`, whose object is already in storage. |
| `a file of an exam was uploaded and awaits confirmation` | `workspace_id`, `security_group_id`, `patient_id`, `node_id` | The same for a file whose owner is an exam's patient. |
| `a folder holds one ready file` | `workspace_id`, `security_group_id`, `node_id`, `parent_id` | A folder (`parent_id`) of the group holding exactly one node: a ready file sent in one piece. |
| `a large file was reserved and its upload created in storage` | `workspace_id`, `security_group_id`, `node_id`, `upload_id` | A multipart file reserved by the service account, and the multipart upload `upload_id` already open in storage on its key. |
| `a multipart upload is registered` | `workspace_id`, `security_group_id`, `node_id` | As above, with the upload already registered at the vault and no part sent. |
| `a multipart upload received all its parts` | `workspace_id`, `security_group_id`, `node_id`, `etag`, `last_etag` | As above, with every part in storage; `etag` and `last_etag` are the ETags storage answered. |

## How to add an interaction, step by step

1. **Pick or add a test file** in `contracts/tests/` for the area of behaviour (`test_clock.py`, `test_session.py`,
   or a new `test_<area>.py` for a new surface).
2. **Declare the interaction** on the `pact` fixture: `pact.upon_receiving("a description in plain English")`, then
   `.given(state_name, params)` if it needs a provider state (use `workspace_state()` from `_wire.py` to always
   carry `workspace_id`), `.with_request(...)`, `.with_headers(...)` (reuse `identity_headers(query=…, body=…)`
   from `_identity.py`, or `signed_headers(query=…, body=…)` from `_wire.py` on a session route),
   `.with_body(...)`, `.will_respond_with(status)`, `.with_body(...)` for the
   response.
3. **Apply the matcher/literal rules above** to every field of the response body: `match.regex`/`match.str`/
   `match.int`/`match.each_like` for shape-only fields, a bare value or `literal(...)` (`_wire.py`) for anything the
   SDK branches on.
4. **Exercise real SDK code** against `pact.serve()`'s mock server — build a transport with `make_transport()`
   (`conftest.py`) or call the higher-level function/method under test (`open_token_session()`,
   `SessionManager.lock()`, a new resource method) — never hand-written HTTP via `httpx` directly against the mock server.
5. **Assert on the SDK's return value**, not on the raw HTTP — the point is that the SDK correctly parsed what the
   contract says the vault sends.
6. **Run `make contract`.** If the test passes and the whole suite passes, `contracts/diagnos-sdk-diagnos-vault.json`
   is regenerated with your interaction included, normalized and sorted in with the rest.
7. **Commit the regenerated file together with the test.** CI's `make contract-check` fails a PR that changes SDK
   HTTP behaviour without a matching contract change (see [`../CONTRIBUTING.md`](../CONTRIBUTING.md)).

## Reading a contract diff in a pull request

The file is sorted and normalized, so a diff is meaningful, not noise from reordering. When reviewing one, check:

- **A new interaction** (new `description`/`providerStates` block): does the PR's test justify it, and does the
  provider-state name read like something the vault's state handler can plausibly seed? If it is a genuinely new
  state name, the vault side needs a matching handler before verification can pass there — call that out in the PR.
- **A changed `matchingRules` regex or a changed literal value**: this is the signal that the SDK now requires a
  different shape or branches on a different literal than before — it should trace to a corresponding SDK code
  change in the same PR, not appear on its own.
- **A response body field disappearing**: the SDK stopped reading it. Confirm that's intentional (dead code removed)
  and not a field the SDK still needs but the test no longer asserts.
- **A `pactRust`/tool-version-shaped diff**: should not happen — normalization strips `metadata.pactRust`
  specifically to prevent this. If you see one, something bypassed `normalize()`/`render()`.

## Current scope, and what is not here

The contract covers: the vault's clock (`GET /time`); the token's session (opening it, a revoked token, ending it with
`POST workspaces/{workspace_id}/session/lock`); the group keys (`member-keys`, the trust log and its roster);
versioned documents — creating a patient or an exam (context, creation, commit), opening the latest version,
preferring a newer draft, reserving the next version under the conflict guard, archiving without a new version,
listing, and backing off on a pending version; and files — of a group and of an exam: context, reservation,
confirmation, reading a ready file, listing a folder, creating a folder, and the whole multipart route (register, ask
for parts, complete, abort).

Two things are not here, and the SDK's unit tests cover them against a double of the vault
(`apps/sdk/tests/resources/vault_double/`):

- **Earlier generations of a group key** (`security-groups/{id}/generations`), which the SDK asks for when a record was
  written before the group's key was rotated.
- **The exchange with object storage**, including the signed request that opens a multipart upload: presigned storage
  URLs are not the vault's API. The signature is checked byte for byte against a vector the vault's own signer produced.

See [`../docs/COMPATIBILITY.md`](../docs/COMPATIBILITY.md).
