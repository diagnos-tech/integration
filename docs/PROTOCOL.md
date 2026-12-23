# PROTOCOL — the contract between the SDK and the vault

**English** · [Português (Brasil)](PROTOCOL.pt-BR.md)

Normative. Every format below is pinned by `apps/sdk/tests/vectors/`,
generated from the vault's reference implementation. When this document and
a vector disagree, the vector wins and this document has a bug.

What is still open between the two sides is tracked in
[COMPATIBILITY.md](COMPATIBILITY.md).

## 0. Conventions

- `b64url` = RFC 4648 §5 **without padding**. `hex` = lowercase. JSON is
  UTF-8. Ids are opaque strings. Time: `expires_at` in a session is Unix
  seconds (`_ms` = milliseconds); `created_at`/`updated_at`/`completed_at` on
  indexes, nodes and log entries are ISO-8601 **strings**.
- Base URL: `https://api.diagnos.health`. SDK audience: `/api/external/v1`.
- Every response is an envelope:
  ```json
  { "success": true,  "status": "success", "status_code": 200, "result": {…}, "docs": "https://api.diagnos.health/docs" }
  { "success": false, "status": "fail",    "status_code": 4xx, "errors": [{ "code": "QuotaExceeded", "message": "…", "trace_id": null }], "docs": "…" }
  ```
  Decide by `code`, never by `message`. `X-Request-Id` is on every response.
  `GET /time` (§2) is the one exception: it answers a raw `{"result": …}`,
  with no envelope.

## 1. Identity: the service account token

`DIAGNOS_TOKEN` (or the system keyring, or OpenBao `<prefix>/token`) holds
one line, about 145 characters:

```
dgn_sk2_<b64url( key_id(16) ‖ seed(32) ‖ identity_digest(32) ‖ workspace_id(UTF-8) ‖ crc32(4) )>
```

- `key_id`: 16 random bytes, shown as `svc_<32 hex>`; the identity is
  `svc_<32 hex>@<workspace_id>.diagnos.health`.
- `seed`: 32 bytes from the CSPRNG of the machine that uses it — the only secret; the
  vault never sees it.
- `identity_digest`: the fingerprint of the workspace's own public keys (§6).
  It is the anchor every group key is checked against, and it comes from the
  workspace's link, not from the vault.
- `workspace_id`: the workspace's id in UTF-8, so the vault reads the public
  keys with one direct lookup. The reference SDK accepts
  `[A-Za-z0-9_-]{1,64}` and refuses anything else before any network call.
- `crc32`: CRC-32 (IEEE), big-endian, over UTF-8(`"dgn_sk2_"`) and every
  field before it. It catches a token cut short or pasted wrong before any
  network call; it is not cryptographic integrity — the signature is. The
  payload must be canonical base64url (no padding, no stray bits);
  surrounding whitespace is trimmed.

Every key derives from the seed:
`HKDF-SHA-256(ikm = seed, salt = UTF-8("diagnos-sa-token-v1"), info = UTF-8(label), L)`.

| `label` | `L` | Key | Public key |
|---|---|---|---|
| `ed25519` | 32 | Ed25519 seed (RFC 8032) | 32 B |
| `ml-dsa-65` | 32 | ξ of ML-DSA-65 `KeyGen_internal` (FIPS 204) | 1952 B |
| `x25519` | 32 | X25519 scalar (RFC 7748, clamped) | 32 B |
| `ml-kem-768` | 64 | `d ‖ z` of ML-KEM-768 `KeyGen_internal` (FIPS 203) | 1184 B (encapsulation key) |

The reference SDK parses the token and derives all four keys inside its
memory enclave; the seed and the private keys never leave it. The token signs
every request (§3) and opens what is sealed to it (§5, §6). It is the only
credential: a `dgn_sk1_` or `apikey-` token is refused before any network
call.

Vector: `sdk-token-v2.json`.

## 2. Clock

Signatures carry a timestamp the vault checks within ±120 s (the session
HMAC) or ±60 s (the token's signature, `401 CredentialClockSkew`) of its own
clock. Before the first signed request: `GET /time`, no auth, no envelope →
`{"result": <server_ms>}`. Offset = `server_ms − local_ms`; take the median
of three round trips. On `401 SignatureTimestampSkew`, resync and retry
once.

## 3. Request signatures

### The token's signature (RFC 9421)

Every request except `GET /time` carries an
[RFC 9421](https://www.rfc-editor.org/rfc/rfc9421) signature under one
label, `diagnos`, and no `Authorization` header:

```
Signature-Input: diagnos=("@method" "@authority" "@path" ["@query"] ["content-digest"]);created=<unix s>;keyid="svc_<32 hex>";nonce="<16 B b64url>";alg="ed25519+ml-dsa-65"
Signature:       diagnos=:<base64( ed25519_sig(64) ‖ ml_dsa_65_sig(3309) )>:
Content-Digest:  sha-256=:<base64(SHA-256(body))>:        (only with a body)
```

- Components, in this order: `@method`, `@authority`, `@path`, `@query` only
  when there is a query, `content-digest` only when there is a body.
  Parameters, in this order: `created`, `keyid`, `nonce`, `alg`. The
  signature base is RFC 9421 §2.5's.
- `@authority` is the host the client sent the request to: lowercase, with
  the port only when it is not the scheme's default (RFC 9421 §2.2.3). **A
  request signed for one host is refused by any other**
  (`401 CredentialSignatureInvalid`), so a signature captured by a look-alike
  host is worthless at the vault. A proxy in front of the vault must pass the
  original `Host` on.
- `@path` and `@query` are the bytes on the wire, percent-encoded, never
  decoded or sorted.
- `keyid` is the key id alone; the workspace comes from the route, so the
  token authenticates only on routes under `/workspaces/{workspace_id}/`.
- The signature is the concatenation of Ed25519 (pure) and ML-DSA-65 (pure
  mode, FIPS 204 context `ctx = UTF-8("diagnos-sa-request-v1")`), both over
  the same signature base: 3373 bytes, standard base64. The vault verifies
  both, and both must pass; any other length, any other `alg`, or one
  failing half is `401 CredentialSignatureInvalid`. The reference SDK signs
  ML-DSA-65 hedged (fresh randomness).
- `created` within ±60 s; `nonce` is single-use (`401 CredentialReplayed`).

### The session HMAC

Every request made with a live session also carries three headers. Only
`GET /time` and the request that opens the session (§5) go without them:

```
X-Signature-Timestamp: <unix seconds, decimal, server clock>
X-Signature-Nonce:     <≥16 random bytes, b64url; unique per request>
X-Signature-Hmac:      <hex(HMAC-SHA512(sign_key, canonical))>
```

`canonical` is eight lines joined by `\n` (0x0A), encoded as UTF-8:

```
diagnos-request-v2 \n vault \n METHOD \n PATH \n QUERY \n TIMESTAMP \n NONCE \n sha256hex(BODY)
```

1. `diagnos-request-v2`, the format's version, and `vault`, the service the
   signature is for: one made for another service never passes here.
2. `METHOD` uppercase ASCII.
3. `PATH` exactly as sent on the wire, percent-encoded, **never decoded**
   (`/api/external/v1/workspaces/ws%201/patients`).
4. `QUERY` without `?`; split on `&`, sort the raw `k=v` pairs by code
   point, join with `&`; empty string when there is no query.
5. `TIMESTAMP` and `NONCE`, the exact header texts.
6. SHA-256 hex of the raw body bytes; an empty body hashes the empty string
   (`e3b0c442…b855`).

A `(timestamp, nonce)` pair is single-use: the vault answers
`409 ReplayDetected` to a byte-identical resend. Retries generate a new pair.

Vector: `request_signature.json`.

## 4. Session keys

A session is `session_id`, `sign_key` (32 B, HMAC) and `enc_key` (32 B),
valid until `expires_at`. This SDK signs with `sign_key`; it uses `enc_key`
for nothing today.

Every key the SDK creates is drawn inside the enclave as
`SHA-256(os_random(32) ‖ state ‖ counter)`. `os_random(32)` always dominates
each block. `state` exists to mix in a seed from outside, which helps a
machine cloned from a snapshot; the vault sends service accounts no such
seed, so today the randomness is the operating system's.

## 5. Opening a session

```
POST /api/external/v1/workspaces/{workspace_id}/session          (the token's signature, no body, no HMAC)
→ 201 { "session_id", "expires_at", "sealed_session": <HybridSeal> }
```

- The seal is made to the token's own X25519 + ML-KEM-768 public keys (§1)
  with the construction of §6.
- `sealed_session` opens (AAD = UTF-8(`diagnos-sa-session-v1:<workspace_id>:<key_id>`))
  to the JSON `{"session_id","sign_key":"<32 B b64url>","enc_key":"<32 B b64url>","expires_at"}`.
- The vault may hand back the account's live session instead of a new one.
- `POST /api/external/v1/workspaces/{workspace_id}/session/lock` (the
  token's signature + HMAC, no body) ends it.
- A data request answered `401 SessionNotFound` means the vault lost the
  session: the reference SDK opens a new one and retries the request once.
- `401 CredentialKeyRevoked`: the key was revoked; its seals are gone.

No person takes part: there is no code and no approval. The session carries
no group key; those are the next request (§6).

## 6. Seals, the trust log and group keys

### HybridSeal — X25519 + ML-KEM-768

The same construction seals the session (vault → SDK) and the group keys
(an admin's browser → SDK).

```
eph            = X25519.keygen()
ss1            = X25519(eph.secret, recipient.x25519)                 32 B
(kem_ct, ss2)  = ML-KEM-768.encaps(recipient.mlkem768)                1088 B, 32 B
encapsulation  = eph.public ‖ kem_ct                                  1120 B
key            = HKDF-SHA256(ikm = ss1 ‖ ss2, salt = ∅, info = utf8(info) ‖ encapsulation, L = 32)
nonce          = random(12)
ct             = AES-256-GCM(key, nonce, plaintext, aad)              (tag appended, 16 B)
wire           = { "salt": b64url(encapsulation), "nonce": b64url(nonce), "ciphertext": b64url(ct) }
```

`info` is `imgexam-sdk-hybrid-seal-v1` for the session and
`diagnos/v1/group-key-seal/<bundle_digest>` for a group key, so a seal made
for one purpose, or for another recipient's keys, never opens as the other.
Both secrets must be present: the design survives either primitive being
broken alone.

Vectors: `hybrid_seal.json`, `envelope/group-key-seal.json`.

### The canonical encoding

Everything that is hashed, signed or bound to a ciphertext goes through one
injective encoding:

```
canonical(purpose, f1, …, fn) = 0x01 ‖ lp("diagnos") ‖ lp(purpose) ‖ lp(f1) ‖ … ‖ lp(fn)
lp(text)                      = len_u16_be(utf8(NFC(text))) ‖ utf8(NFC(text))
digest(purpose, …)            = b64url(BLAKE2b-256(canonical(purpose, …)))
ad(purpose, …)                = canonical("ad/" + purpose, "v1", …)
```

A JSON body enters as its JCS text (RFC 8785, integers only), in one field,
or — above 65535 characters — as the number of pieces and the pieces.

Vector: `envelope/canonical.json`.

### The trust log

The workspace's admins keep a signed, append-only log of who rules and which
key each group uses. The vault stores and relays it; it cannot write it. The
SDK reads it from the entry its token points at:

```
GET /api/external/v1/workspaces/{workspace_id}/member-keys[?after_seq=<last checked seq>]
→ { "log": [<entry>…], "groups": [{ "group_id", "member_key": { "key_id", "recipient_id", "bundle_digest", "sealed": <HybridSeal> } }] }
GET /api/external/v1/workspaces/{workspace_id}/trust/roster/{digest}
→ { "entries": [{ "recipient_id", "member_id", "kind", "role", "bundle_digest", "groups", "capabilities"? }…], … }
```

An entry has `seq`, `prev_hash`, `kind` (`genesis`, `checkpoint`, `rotation`,
`owner`), `epoch`, `reason`, `created_at`, `owner`, `roster: { digest }`,
`signatures` and, by kind, `actor`, `admins`, `identity`, `groups`, `links`,
`rotate`. The reader must:

1. refuse an unknown field, a missing one, or a set of signatures that is not
   exactly the kind's own;
2. start at an entry that carries the workspace identity whose digest is the
   token's `identity_digest`, signed by that identity:
   `identity_digest = digest("workspace-identity", "v1", workspace_id, ed25519, ml_dsa_65, x25519, ml_kem_768)`;
3. chain every next entry: `seq` + 1, and `prev_hash` equal to
   `digest("trust-log-entry", "v1", workspace_id, seq, prev_hash or "", body without signatures)`
   of the one before;
4. verify every signature — Ed25519 and ML-DSA-65, both, context
   `diagnos-vault-transcript-v1` — over
   `canonical("trust-log-entry", "v1", workspace_id, seq, entry_hash)`. The
   author of a `checkpoint` or a `rotation` must be an admin **in the state
   before the entry**; a rotation also needs the old and the new identity;
5. refuse any step back: owner, epoch, group generations and links only move
   forward, and nothing a full-state entry omits disappears in silence.

The roster is believed only as far as `digest("roster", "v1", workspace_id, roster)`
equals the digest in the newest entry. It must list the owner, and exactly
one line for this `key_id`, of kind `service_account_key`, with this token's
own `bundle_digest = digest("key-bundle", "v1", key_id, x25519, ed25519, ml_kem_768, ml_dsa_65, "1")`.
That line's `groups` are the ones the token receives.

The state checked once is kept for the life of the process and later reads
continue from it, so a vault that answers with an older log cannot take the
SDK back. Any failure is `TrustError`, and nothing is opened.

### Group keys

A group key is 32 random bytes with a `generation` (from 1) and a `key_id`.
The seal's AAD is
`ad("group-key-seal", workspace_id, group_id, generation, key_id, recipient_id, bundle_digest)`.
The generation comes from the log, never from the answer that carries the
seal, and the opened key must match the log's commitment:

```
commitment = b64url(BLAKE2b-256(key = group_key, canonical("group-key-commitment", workspace_id, group_id, key_id)))
```

Rotating a group makes a new generation. Records written before stay under
the old key, which is wrapped under the new one:

```
GET …/security-groups/{group_id}/generations?below=<n>
→ { "generations": [{ "generation", "key_id", "chain_wrap"?, "gap"?, "bridge_wraps"? }…] }
```

`chain_wrap` holds the previous generation (`group-key-chain-wrap`, §7). After
an owner recovery a `gap: { after, upto }` may exist: `chain_wrap` then holds
generation `after`, and what is inside the gap is reachable only through a
`bridge_wraps` entry. A creation made with an old generation is answered
`409 StaleGroupGeneration`: read the log again, wrap under the new key, retry
once.

Vectors: `envelope/trust-log.json`, `envelope/transcripts.json`,
`ed25519-strict.json`.

## 7. The data envelope

Every record, name and wrapped key uses one envelope, described by the place
it belongs to: which key is derived, which ids it is bound to, and the block
that hides the plaintext's exact size.

```
derived    = BLAKE2b-256(key = parent, canonical("kdf/" + label, kdf ids…))
nonce      = random(24)
padded     = plaintext ‖ 0x80 ‖ 0x00…          (to the next multiple of the block; no block = no padding)
ct         = XChaCha20-Poly1305(derived, nonce, padded, ad = ad(label, ad ids…))        (tag appended, 16 B)
JSON form  = { "version": 1, "nonce": b64url(nonce), "ciphertext": b64url(ct) }         keys, summaries, names
object     = 0x01 ‖ nonce(24) ‖ ct                                                      bodies in storage
```

| `label` | Parent | Derived-key ids | Associated-data ids | Block |
|---|---|---|---|---|
| `group-key-chain-wrap` | newer group key | workspace, group, generation | the same, `key_id` (of the older key) | — |
| `patient-key-wrap` | group key | workspace, group, patient | the same, generation, context | — |
| `patient-summary` | patient key | workspace, patient | the same, context | 256 |
| `patient-record-content` | patient key | workspace, patient, stream, version | the same, context | 1024 |
| `patient-record-draft` | patient key | workspace, patient, stream | the same, context | 1024 |
| `document-key-wrap` | patient key | workspace, patient, exam | the same, context | — |
| `media-output-key-wrap` | exam key | workspace, exam | the same, context | — |
| `document-summary` | exam key | workspace, exam | workspace, patient, exam, context | 256 |
| `document-content` | exam key | workspace, exam, version | the same, context | 1024 |
| `document-draft` | exam key | workspace, exam | the same, context | 1024 |
| `file-key-wrap` (group file) | group key | workspace, group, node | workspace, `group`, group, node, generation, context | — |
| `file-key-wrap` (patient file) | patient key | workspace, patient, node | workspace, `patient`, patient, node, context | — |
| `file-metadata` | file key | workspace, node | the same, context | 64 |
| `file-content-stream` (§9) | file key | workspace, node, version | the same, context | — |
| `record-sse-c` (§10) | patient or exam key | workspace, record, stream, version | — | — |
| `file-sse-c` (§10) | file key | workspace, node, version | — | — |

`context` is a `security_context.value`: 32 bytes the vault computes for that
record or object, opaque to the client. Because the ids and the context are
associated data, an envelope moved to another patient, version, group or
workspace does not open. The parents form one chain, group → patient → exam or
file, so a patient's key opens everything of that patient and nothing else.

Vectors: `envelope/derivations.json` pins every row; `envelope/aead.json` the
primitive.

## Frozen labels

These strings are wire constants: each is inside ciphertext or signatures
that already exist. Never repurpose one; a changed derivation gets a new
string.

| Label | Purpose | Section |
|---|---|---|
| `diagnos-sa-token-v1` | HKDF `salt` deriving the token's four keys from its seed | §1 |
| `diagnos-sa-request-v1` | FIPS 204 context of the token's request signature | §3 |
| `diagnos-request-v2`, `vault` | the first two lines of the session HMAC's canonical string | §3 |
| `diagnos-sa-session-v1` | AAD prefix of the sealed session | §5 |
| `imgexam-sdk-hybrid-seal-v1` | HKDF `info` of the sealed session; the prefix is historical | §6 |
| `diagnos/v1/group-key-seal/` | HKDF `info` prefix of a sealed group key | §6 |
| `diagnos-vault-transcript-v1` | FIPS 204 context of the trust log's signatures | §6 |
| `workspace-identity`, `key-bundle`, `trust-log-entry`, `roster`, `group-key-commitment`, `group-key-seal` | purposes of the canonical encoding | §6 |
| every `label` of the table above | derivation and associated data of the envelope | §7 |
| `diagnos-node-segment-v1` | HKDF `info` prefix of a file segment's key | §9 |

## 8. Versioned documents

Patients and exams share one model: an **index** the API exposes (streams of
versions, the wrapped key, a sealed summary) and, per version, a sealed object
in storage the SDK reads and writes through signed URLs. Only clients ever see
plaintext.

**Streams.** An exam has one stream of versions, `data`, which its routes
leave out. A patient has two: `data` (the structured record) and `file` (the
web editor's rich document, not exposed by the SDK), so its routes carry
`/streams/{stream}`.

Index (`result.document`, the same shape in every response):
```json
{ "workspace_id", "resource": "patients" | "exams", "security_group_id", "patient_id", "exam_id"?,
  "wrapped_patient_key"?: <envelope>, "key_generation"?: 3,
  "wrapped_document_key"?: <envelope>, "wrapped_media_output_key"?: <envelope>,
  "encrypted_summary": <envelope>, "security_context": { "value", "kid" },
  "streams": { "data": { "latest_version_id", "versions": [{ "version_id", "size_bytes", "created_at", "created_by" }],
                         "pending_version_id", "draft"?: { "revision", "size_bytes", "updated_at", "updated_by" } } },
  "lifecycle": { "is_archived", "is_deleted", "archived_at"?, "deleted_at"? },
  "report"?: { "status": "draft" | "published", "published_at"?, "published_by"?, "published_version_id"? },
  "assigned_specialist_ids"?: […], "created_at", "created_by", "updated_at", "updated_by"? }
```

A patient belongs to **exactly one** security group, and its exams live in
the same one.

Keys, one per record:
- `wrapped_patient_key` — the patient's key under the group key of
  `key_generation`.
- `wrapped_document_key` — the exam's key under its **patient's** key.
- `wrapped_media_output_key` — a second key, under the exam's, for media the
  platform processes when someone allows it. The SDK creates it and never
  uses it.

Records (JSON before sealing; absent fields are left out):
- patient (`data` stream) — `legal_name`, `display_name`,
  `identifiers?: [{ name, value, category?, country? }]` (each `value` is
  `secret:v1:…`, sealed by the vault's sensitive-data route; opening one is
  audited), `external_id?`, `birth_date?`, `biological_sex?`,
  `gender_identity?`, `race_identity?`, `email?`, `phone?`, `address?`,
  `internal_notes?: string[]`, `custom_attributes?: object`.
- exam — `title?`, `modality?`, `exam_date?`, `report_lexical?` (the editor's
  state, the source of truth), `report_html?` (derived from it),
  `custom_attributes?: object`.

Summaries (the plaintext of `encrypted_summary`), rewritten with every
version so lists open without downloading one: patient
`{ display_name, legal_name, external_id?, birth_date?, biological_sex?, gender_identity?, race_identity?, tags: string[] }`
— never identity documents; exam `{ title?, modality?, exam_date? }`.

Dates are UTC ISO 8601 instants (`Date.toISOString()`), truncated to the
workspace's anonymization precision (`month|day|hour|minute|second`) before
sealing.

Routes (`{base}` = `/api/external/v1/workspaces/{workspace_id}/{patients|exams}`,
`{s}` = `/streams/{stream}` on patients, empty on exams):
```
GET  {base}?limit=&cursor=&security_group_id=&include_deleted=true    → { items: [index…], next_cursor }
GET  {base}/{id}/index                                                → { document }
POST {base}/reserve   { security_group_id, patient_id }  (patients)
                      { patient_id, exam_id }            (exams)      → { security_context }     (records nothing)
POST {base}   patients: { security_group_id, patient_id, security_context, wrapped_patient_key, key_generation,
                          encrypted_summary, content_length, stream: "data", assigned_specialist_ids? }
              exams:    { security_group_id, exam_id, patient_id, security_context, wrapped_document_key,
                          wrapped_media_output_key, encrypted_summary, content_length, stream: "data" }
              → 201 { version_id, security_context, upload: { url, headers, … } }
PUT  upload.url   with upload.headers + SSE-C (§10)                   (body = sealed object)
POST {base}/{id}{s}/versions/{version_id}/commit                      → { document }        (idempotent on replay)
GET  {base}/{id}?stream=&version_id=                                  → { document, version, security_context, download }
POST {base}/{id}{s}/versions   { content_length, encrypted_summary, expected_latest_version_id?, assigned_specialist_ids?, revision? }
              → 201 { staged: true, version_id, security_context, upload }   then PUT, then commit
POST {base}/{id}{s}/versions   { is_archived?, is_deleted? }          → 200 { staged: false, document }
GET  {base}/{id}{s}/draft                                             → { download, security_context, draft_revision, … } | null
```

Rules:
- **Ids are the client's.** The SDK draws the record's id (16 random bytes,
  b64url), asks for its context with `reserve`, and binds both into the keys
  before the vault stores anything. The vault recomputes the context and
  refuses one that is not its own.
- Three contexts are at play: the record's (keys and summary), each
  version's (its body) and the draft's. The answer that carries a URL
  carries the context of that object.
- `content_length` is the sealed object's exact size, declared before
  sealing: `1 + 24 + padded + 16`. The signed `PUT` locks it, and
  `if-none-match: *` means a version is only ever created, never overwritten.
- A change is always a new, complete version; there is no partial update.
  Archive and delete are flags set without a version, and delete is never a
  hard delete.
- One pending version per stream: a second reservation answers
  `409 DocumentVersionPending` until the first is committed or expires (retry
  briefly). `expected_latest_version_id` answers `409 DocumentVersionMismatch`
  when another version was committed since.
- A published exam is frozen: new content answers `409 DocumentPublished`
  unless the reservation says `revision: true`, which takes it back to draft.
- Reading: the draft wins when it exists and its `updated_at` is later than
  the latest version's `created_at`; otherwise the latest version wins.

## 9. Files and folders (nodes)

Every file (DICOM, image, video, PDF) and every folder of a workspace is a
**node** under `{base}` = `/api/external/v1/workspaces/{workspace_id}/nodes`.
A node belongs to a group or to a patient, and its key is wrapped under that
owner's key; an exam's file belongs to the exam's patient.

```
file_key           = random(32)                                   (one per node, file or folder)
wrapped_file_key   = envelope(owner key, file-key-wrap)           (+ key_generation, for a group's)
encrypted_metadata = envelope(file_key, file-metadata, utf8(json({ name, mime_type, exam_id? })))
stream_key, ad     = file-content-stream(file_key, workspace, node, version, context)
```

`version` is the node's own id until its content is replaced, then
`storage.replacement_id`. The name is whatever the uploader chose: a reader
must never use it as a local path as-is.

**The object.** The plaintext is cut in segments of 5 MiB (`5242880`); an
empty file has one empty segment. Each segment is a libsodium
`crypto_secretstream_xchacha20poly1305` of its own:

```
segment_key = HKDF-SHA256(ikm = stream_key, salt = ∅, info = "diagnos-node-segment-v1|" + b64url(ad) + "|" + index + "|" + count, L = 32)
segment     = header(24) ‖ (len_u32_be ‖ frame)*
```

Inside it, frames of 64 KiB (`65536`) of plaintext, and the tail — **empty
when the size is an exact multiple** — always last, as `TAG_FINAL`. For `n`
bytes in a segment: `size = 24 + (⌊n / 65536⌋ + 1) × (4 + 17) + n`, so a full
segment is `5244605` bytes. A segment moved, dropped,
repeated or taken from another object does not open. One segment is one part
of a multipart upload.

Routes:
```
POST {base}/reserve   { security_group_id, node_ids (≤ 100) } → { items: [{ node_id, security_context }] }     (records nothing)
POST {base}/uploads   { security_group_id, patient_id?, exam_id?, parent_id?, files: [entry] (≤ 100) }
     entry = { node_id, wrapped_file_key, key_generation?, encrypted_metadata, size, file_kind?, media_kind? }     a file
           | { kind: "folder", node_id, wrapped_file_key, key_generation?, encrypted_metadata }                    a folder
  → 201 { items: [{ node_id, version_id, kind, wrapped_file_key, security_context,
                    mode?: "single" | "multipart", upload?, part_size?, part_count?, upload_id?, create? }] }
PUT  upload.url   with upload.headers + SSE-C (§10)                                                   single
POST {base}/uploads/complete             { node_ids (≤ 200) } → { ready: [node…], missing: [id…], rejected: [id…] }
POST create.url   signed by the client, with create.headers + SSE-C → the storage's UploadId          multipart
POST {base}/{node_id}/multipart          { upload_id }        → registers it
POST {base}/{node_id}/multipart/credential                    → { create }        (a new one, when the first expired)
POST {base}/{node_id}/multipart/parts    { part_numbers (≤ 200) } → { parts: [{ part_number, url, expires_at }] }
PUT  part.url     with SSE-C (§10); the ETag comes back as a response header
POST {base}/{node_id}/multipart/complete { parts: [{ part_number, etag }] } → { node }
POST {base}/{node_id}/multipart/abort
GET  {base}?security_group_id=&exam_id=&parent_id=&include_pending=&limit=&cursor=   → { items: [node…], next_cursor }
GET  {base}/{node_id}                                         → { node, security_context, download }
```

- **Idempotent staging.** The vault deduplicates by `node_id`. The answer
  carries the `wrapped_file_key` it recorded: on a repeated reservation that
  is the first one's, and it is the key to encrypt under.
- **One segment, one `PUT`.** A file of up to 5 MiB goes up in one signed
  `PUT` and is confirmed with others of its batch; a larger one is multipart.
  `missing` names nodes whose object never arrived, `rejected` those whose
  object had another size.
- **Opening a multipart upload.** `create` is a temporary credential for that
  one action on that one object: `{ url, region, access_key_id, secret_access_key, session_token, headers }`.
  The client signs the request itself with AWS Signature Version 4 (over the
  hash of the empty body), so the SSE-C key is part of the signature and the
  vault never sees it. A client must
  refuse a `create.url` outside its storage hosts (§10).
- **Files of an exam** need `file_kind`: `pdf`, `dicom` or `images` (images
  and videos). A DICOM file also declares `media_kind: "dicom"` and repeats
  `exam_id` in its sealed metadata. Everything else the SDK uploads is a
  private attachment that the platform does not process.
- **Folders** are ready at once. `parent_id` must be a ready folder of the
  same owner.
- **Reads.** `GET {base}/{node_id}` answers `404` for a folder or an
  unfinished upload. Two contexts come back: the record's
  (`security_context`, for the key and the metadata) and the object's
  (`node.storage.security_context`, for the content). `node.storage.size_bytes`
  gives the segment count; a wrong one changes every key and opens nothing.

Vectors: `node_object.json`, `secretstream.json`, `multipart_open.json`.

## 10. SSE-C and storage hosts

R2's server-side encryption with a customer key is a second layer on top of
the end-to-end encryption; the vault never sees the key. Document versions,
drafts and files all use it, on every `PUT`, on the request that opens a
multipart upload, on every part and on every `GET`:

```
key = record-sse-c(patient or exam key; workspace, record, stream, version)       patients: stream = "data"; exams: "report"
    | file-sse-c(file_key; workspace, node, version)                              a draft: version = "draft"
x-amz-server-side-encryption-customer-algorithm: AES256
x-amz-server-side-encryption-customer-key:       base64(key)            (standard base64, with padding)
x-amz-server-side-encryption-customer-key-md5:   base64(MD5(key))
```

`upload.headers` and `download.headers` carry the values the vault fixed in
the signature and must be sent as they came.

**Storage hosts.** A presigned URL — for documents and files alike — is
followed only when it is HTTPS on an allowed host or one of its subdomains:
by default the user-content domain `diagnosusercontent.com` and R2's
`r2.cloudflarestorage.com`. `DIAGNOS_STORAGE_HOSTS` (comma-separated) replaces
the list. Anything else is refused before a byte leaves (`ProtocolError`):
ciphertext and SSE-C keys only go where the deployment chose.

## 11. The token in OpenBao

Optional. For a server, the service account token itself can live in OpenBao
(`diagnos login --store openbao`), KV v2, mount `OPENBAO_MOUNT` (default
`secret`), path `{OPENBAO_PATH_PREFIX}/token` (default prefix `diagnos`):
```json
{ "v": 1, "token": "dgn_sk2_…", "saved_at": 1780000000 }
```
The process that reads it needs `read` on that path and nothing else; storing
it takes a separate writer token (`apps/api/deploy/compose/openbao/`).
`OPENBAO_TOKEN_FILE` may name a file holding OpenBao's own token instead of
`OPENBAO_TOKEN` (the form container orchestrators prefer).

Nothing else is ever saved: a restart opens a new session with one signed
request (§5), so session keys and group keys live only in memory.

## 12. Errors

| `code` | HTTP | SDK exception |
|---|---|---|
| `ValidationError` and every other 400, `RequestBodyTooLarge` (413) | 400/413 | `ValidationError` |
| `Unauthorized`, `SessionNotFound`, `SignatureInvalid`, `SignatureMissing` | 401 | `AuthenticationError` (`SessionNotFound`: a new session, the request retried once) |
| `CredentialSignatureInvalid`, `CredentialReplayed`, `CredentialClockSkew`, `CredentialKeyRevoked`, `CredentialKeyExpired`, `CredentialKeyUnknown` | 401 | `CredentialSignatureError`, `CredentialReplayError`, `ClockSkewError` (after one clock resync), `CredentialRevokedError`, `CredentialExpiredError`, `CredentialUnknownError` — each also an `AuthenticationError` |
| `CredentialWorkspaceMismatch`, `CredentialScopeMissing` | 403 | `WorkspaceMismatchError`, `ScopeMissingError` — each also a `DiagnosPermissionError` |
| `SignatureTimestampSkew` | 401 | resync clock, retry once, then `AuthenticationError` |
| `QuotaExceeded`, `BudgetNotProvisioned` | 402 | `QuotaError` |
| any other 403 | 403 | `DiagnosPermissionError` |
| any 404 | 404 | `NotFoundError` |
| `StaleGroupGeneration`, `DocumentVersionPending`, `DocumentVersionMismatch`, `DocumentPublished`, `ReplayDetected` and every other 409 | 409 | `ConflictError` (`ReplayDetected` is retried once with a new nonce; `StaleGroupGeneration` once, after reading the log again; `DocumentVersionPending` on a reservation after 1.5 s and 3 s) |
| `RateLimitExceeded` | 429 | `RateLimitError` (honour `Retry-After` if present; else a jittered backoff, up to 3 retries) |
| 5xx | 5xx | `VaultError` (carries `trace_id`; one retry after a fixed backoff) |

Errors the SDK raises by itself, with no vault response behind them:

- `TokenError` — the text is not a `dgn_sk2_` token; found before any network
  call.
- `TrustError` — the trust log, the roster or a sealed key does not check out
  (§6). Never a network glitch: do not retry.
- `InputError` — what was asked cannot be done as asked (an exam's group that
  is not its patient's, a file type an exam does not take).
- `CryptoError` — an envelope did not open. One error for every cause.
- `ProtocolError` — a well-formed answer breaks the protocol (a signed size
  that is not the sealed body's, a storage part without an ETag).
- `SessionExpiredError` — there is no live session to sign with.
- `VaultError` with the synthetic code `InvalidResponse` — the answer is not
  JSON at all (a proxy's error page).
- `ConflictError` with the code `UploadIncomplete` — `uploads/complete` listed
  a node as `missing` or `rejected`: upload that file again.

A commit that fails on the network or with a 5xx is replayed with backoff
(0.5 s, 1 s): commits are idempotent. A multipart upload that fails midway is
aborted before the error is raised.

## 13. Limits

API body 1 MiB · document version ≤ 64 MiB · file ≤ 50 GiB · ≤ 100 files per reservation · ≤ 200 node ids per confirmation · single `PUT` = one segment (5 MiB) · multipart part = one segment, ≤ 200 part URLs per call · list page ≤ 200 · a pending upload expires after 6 h, extended while parts are signed up to 48 h; its signed URLs after 1 h · a trust log entry names ≤ 100 admins, ≤ 100 groups and ≤ 500 links.
