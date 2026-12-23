# Security model

**English** · [Português (Brasil)](security.pt-BR.md)

What diagnos protects, from whom, and where the protection ends. The short version: clinical content is encrypted
and decrypted only in processes you run, the vault stores ciphertext and the metadata it needs to route and
authorize, and every key your process holds lives in locked memory that never becomes a Python object. To report a
vulnerability, follow [SECURITY.md](../../SECURITY.md) — never a public issue.

## Trust boundaries

```mermaid
flowchart LR
    subgraph trusted["Trusted: you run it"]
        P["Your process<br/>SDK · CLI · API<br/>keys in locked memory"]
        B[("OpenBao<br/>the token, on a server")]
    end
    subgraph honest["Sees metadata, never content"]
        V["api.diagnos.health"]
    end
    subgraph blind["Sees ciphertext only"]
        R2[("Object storage")]
    end
    W["diagnos web app<br/>in your people's browsers"]

    P <-- "signed requests: ids, sizes, clear metadata" --> V
    P <-- "sealed bytes over presigned URLs" --> R2
    B -. "the token, at startup" .-> P
    W <-- "the same protocol" --> V
```

Your process and the web app are the only places plaintext exists. The vault is trusted to route, authorize, bill
and keep history — not to read. Object storage is trusted with nothing but availability.

## What the vault sees

| The vault sees | The vault never sees |
|---|---|
| the service account and the key behind each request | the content of any record — names, birth dates, addresses, notes, reports |
| document ids, their security group, resource type, version ids, sizes, timestamps and who created each | the sealed summaries — names, tags, external ids, exam titles and modalities |
| clear metadata: an exam's `patient_id`, a patient's assigned specialists, whether a report is published, the archived and deleted flags | file names, types and contents |
| file node ids, their group, patient, exam and folder, sizes, status and timestamps, and whether an exam's file is a PDF, a DICOM or an image | group keys, patient, exam and file keys, the token's seed, and your process's private keys |
| wrapped keys it cannot unwrap, and which ids you read and write, when | anything your process decrypts |

Two nuances matter. **Identity documents** (`identifiers`, such as a CPF) are sealed by the vault's own
sensitive-data route, so the vault *can* open them — each opening is audited, and the SDK never writes a new one.
**Session keys** are shared with the vault by design: they sign requests; they never encrypt data.

Object storage receives, per object, a server-side encryption key derived from the record's or the file's own key (SSE-C) — a second
layer the web app uses too. It is defense in depth, not the protection: beneath it the bytes are already end-to-end
encrypted.

## What your process protects

- **Keys never become Python objects.** The token's seed and the keys derived from it, session keys, and group,
  patient, exam and file keys live in a Rust enclave: locked in RAM (never swapped), fenced by guard pages, excluded from core dumps, wiped in a `fork()`
  child and zeroed the moment they are dropped. Signing, sealing and opening all happen inside it.
  [The enclave](../../apps/sdk/native/README.md) lists every mechanism.
- **The process hardens itself at unlock**: core dumps off and debugger attach denied, the moment it starts holding
  clinical keys.
- **The token is classic and post-quantum together.** It signs with Ed25519 *and* ML-DSA-65, and the vault accepts a
  request only when both verify; keys reach the process sealed to X25519 *and* ML-KEM-768, and a seal opens only with
  both secrets. Breaking one algorithm — a flaw found tomorrow, or a quantum computer one day — is not enough, and a
  recording of today's traffic stays safe against a future quantum adversary.
- **Every request is signed** by the token over the method, the host, the path, the query and the body, with a
  timestamp and a single-use nonce, and again by the session. It cannot be altered, replayed, or carried to another
  host: what a look-alike server captures is worthless at the vault.
- **The vault cannot slip in a key.** The keys of each group are named in a log your workspace's admins sign, and the
  SDK checks it from the workspace fingerprint inside the token. A key the log does not name, an older log, or a log
  signed by someone who is not an admin raises `TrustError` before anything is opened or written.
- **A ciphertext only opens in its own place.** Each one is bound to its workspace, patient, version or file: moved
  anywhere else, it does not open.
- **Every ciphertext is authenticated.** A wrong key and a tampered byte raise the same `CryptoError`, deliberately:
  distinguishing them would hand an oracle to whoever is probing.
- **Nothing sensitive is printed.** Every `repr` of a token, settings object, key or client is redacted, a token
  refuses to be pickled, no error carries its text, and the REST API never logs a request body or a file name.
- **The token is never written to a text file.** `diagnos login` keeps it in a system keyring that encrypts at rest,
  or in OpenBao, and refuses when there is neither.
- **Randomness comes from the operating system**, drawn inside the enclave. Nothing the vault answers can weaken it.

## What it does not protect against

- **Root, or `CAP_SYS_PTRACE`, on the host.** Kernel-level access reads any page; the enclave narrows the attack
  surface to that, it is not a hardware enclave.
- **Code running inside the same process.** A malicious dependency shares the address space. What it cannot do is find
  a key by walking the Python heap.
- **What you do with plaintext.** Decrypted records and file bytes are returned to your code; logging them, writing
  them to disk or sending them elsewhere is outside the SDK's reach. (Uploading a stream that is not a path or `bytes`
  copies it to a temporary file first — see [Files](files.md#upload).)
- **A stolen token.** Whoever holds the token has the access it gives, like a private key: no one approves a session.
  Keep it in the keyring or OpenBao, give it the fewest groups that work, and revoke it in the web app the moment it
  may have leaked — the next request with it fails.
- **Metadata and access patterns.** The vault sees what the left column above lists, including which documents you
  touch and when.
- **Windows' weaker primitives.** Locked memory and zero-on-drop only: no guard pages, no fork semantics, no dump
  exclusion. `memory_status()` says so on the machine itself.

## Choices that change the model

| Choice | What changes |
|---|---|
| the token in `DIAGNOS_TOKEN` | whatever can read the process environment (`/proc/<pid>/environ`, `docker inspect`) can read the token — fine for CI and ephemeral containers; prefer the keyring or OpenBao |
| [the token in OpenBao](configuration.md#openbao) | whoever can read that one path has the token: scope OpenBao's own token to it, and nothing wider |
| `DIAGNOS_MEMORY_LOCK=best-effort` (the default) | if the OS refuses to lock memory, keys may reach swap; you get one `MemoryLockWarning` — `require` refuses to run instead |
| `DIAGNOS_HARDEN_PROCESS=0` | core dumps and debuggers can read keys from the process |
| running the REST API | plaintext crosses your network between callers and the API, inside mutual TLS — see below |

## The REST API's boundary

`diagnos-api` holds one session and serves it to every caller with a valid client certificate, so **the client CA is
the access control**: any system holding a certificate it signed reads everything the API's token can. Issue
one certificate per calling system, restrict names with `DIAGNOS_API_ALLOWED_CLIENT_CN`, keep the CA's private key
offline, and treat the API process as part of the trusted zone above. Lists are anonymous unless a caller asks for
`?summary=true`. The [REST API guide](api.md#why-mutual-tls) explains why nothing but mutual TLS is accepted.
