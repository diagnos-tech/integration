
# Sessions

**English** · [Português (Brasil)](sessions.pt-BR.md)

A session is what the [service account token](authentication.md#opening-a-session) opens in your process: a session
id, the two keys that come with it, and the key of every security group granted to the token — all of it in locked
memory, valid until the vault's `expires_at`. This page is about its life: when it starts and how it ends.

## The lifecycle

```mermaid
stateDiagram-v2
    [*] --> Locked: Diagnos()
    Locked --> Unlocked: unlock() — opened with the token
    Unlocked --> Unlocked: signed requests
    Unlocked --> Expired: 60 s before expires_at
    Expired --> Unlocked: next resource access opens a new one
    Unlocked --> Locked: lock()
```

- **`Diagnos()`** only finds and parses the token. It makes no request to the vault.
- **`unlock()`** opens a session with a few signed requests and no person involved. It is idempotent, and you rarely
  call it: `with Diagnos() as vault:` unlocks on entry, and the first touch of `vault.patients`, `vault.exams` or
  `vault.drives` unlocks lazily.
- **Unlocking hardens the process** first — core dumps off, debugger attach denied — because this is the moment it
  starts holding clinical keys. [The enclave](../../apps/sdk/native/README.md) lists exactly what that does.

```python
from diagnos import Diagnos

vault = Diagnos()
print(vault.security_groups)  # [] — nothing unlocked yet
vault.patients.list()  # unlocks on first use
print(vault.security_groups)  # the granted groups
```

## Closing is not locking

Leaving a `with` block — or calling `close()` — closes the HTTP connections and nothing else. The session stays valid
on the vault until it expires. Ending it is a separate, explicit act:

```python
from diagnos import Diagnos

with Diagnos() as vault:
    vault.patients.list()
    vault.lock()  # ends the session on the vault and wipes every key in this process
```

`lock()` is best-effort towards the vault — a network error or an already-expired session does not stop it — and
unconditional locally: every key is zeroed whether or not the vault answered.

## Expiry

The vault sets `expires_at` when it opens the session. The SDK treats a session as over **60 seconds early**, so no
request starts signing with a session that could expire mid-flight. What happens next depends on how you reach the
vault:

| You call | With an expired or lost session |
|---|---|
| `vault.patients` / `vault.exams` / `vault.drives` | opens a new session with the token |
| `unlock()` | the same |
| any call the vault answers with `SessionNotFound` (it restarted, or dropped the session) | the SDK opens a new session and retries the call once |
| a signed request with no live session at all | `SessionExpiredError` |

None of this needs a person: a long-running process just opens a new session.

## One process, one session

A session is never written to disk and never shared between processes:

- **Every process opens its own session.** Two workers are two sessions, from the same token. Each CLI command opens
  its own, too.
- **Threads share one `Diagnos`.** Unlock it once before handing it to worker threads — the REST API does exactly
  that at startup — so two threads never race to open a session.
- **A `fork()` child starts empty.** Key pages are wiped in a forked child, and using one raises. With `gunicorn`,
  `multiprocessing` or Celery prefork, build the `Diagnos` inside each worker, after the fork.

## Restarts

A restart needs nothing saved: the process reads its token again and opens a new session. Session keys and group keys
live only in the memory of the process that opened them, so revoking the token cuts it off at its next request and
leaves no copy behind.

What a server does need is a safe place for the token itself. [OpenBao](https://openbao.org/) is that place: the process
gets read access to one path, and nobody has to type anything on a restart. [Configuration](configuration.md#openbao)
has the variables, and the [deploy manifests](../../apps/api/deploy/README.md) ship it ready, with the policy that lets
the process read the token and nothing more.

### Choosing

| You run | Use |
|---|---|
| a script on your laptop | `diagnos login` once: the token in the system keyring, a session per run |
| the CLI at your terminal | the same; every command opens its own session, with no prompt |
| CI, or an ephemeral container | `DIAGNOS_TOKEN` from the secret store |
| the CLI from cron, a long-running worker or pod | the token in OpenBao, read with a token scoped to read it; one service account per replica |
| the REST API | OpenBao — the [deploy manifests](../../apps/api/deploy/README.md) ship it, with KMS auto-unseal for OpenBao itself |
