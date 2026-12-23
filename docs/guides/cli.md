
# CLI guide

**English** · [Português (Brasil)](cli.pt-BR.md)

`diagnos` is the SDK in your terminal: the same token, the same encryption, the same errors, with human-readable
tables by default and JSON for scripts. Every command is listed with all its options in the
[CLI reference](../reference/cli.json); this guide is about using them together.

```sh
diagnos --help                  # every command
diagnos patients create --help  # one command, with examples at the bottom
```

## Global options

Global options go **anywhere** on the line — `diagnos patients list --json` is `diagnos --json patients list`. Only
what comes after `--` is left alone.

| Option | What it does |
|---|---|
| `--json` | machine-readable output: plain JSON on `stdout`, no tables, panels or spinners |
| `--quiet`, `-q` | no spinners or progress bars |
| `--token TOKEN` | the token for this one invocation (`dgn_sk2_…`), overriding every other source; never echoed anywhere. Prefer `diagnos login`: a token on the command line ends up in `ps` and in shell history |
| `--vault-url URL` | overrides `DIAGNOS_VAULT_URL` for this invocation |
| `--no-color` | no ANSI escapes at all — colors, bold and dim (so does the `NO_COLOR` environment variable) |
| `--version` | prints the CLI version and exits |

Everything else — timeouts, time precision, OpenBao — comes from the environment, exactly as for the SDK
([Configuration](configuration.md)).

## Signing in

Paste the service account token once:

```sh
diagnos login
```

```text
Token (dgn_sk2_…):
Logged in · Sessão iniciada
  identity · identidade: svc_3f2a…@ws_….diagnos.health
  groups · grupos:       sg_oncology, sg_radiology
  stored in · guardado:  keyring (keyring.backends.macOS.Keyring)
```

`login` reads the token with hidden input (pasting works, and so does a pipe), checks its CRC **before any network
call** — a token cut short says "truncated or pasted wrong", not a confusing 401 — then proves it: it opens a session,
which only happens when the vault verifies both the Ed25519 and the ML-DSA-65 signature. Only then is it stored:

1. in the **system keyring** when there is one that encrypts at rest — macOS Keychain, Windows Credential Locker,
   Secret Service or KWallet on Linux. A plain-text or "null" keyring backend (such as `keyrings.alt`'s file
   backends) counts as no keyring;
2. else in **OpenBao**, at `secret/diagnos/token`, when `OPENBAO_ADDR` and an OpenBao token are set — the place for a
   server;
3. else nowhere: the command refuses and explains both options.

It never writes the token to a text file. `--store keyring` or `--store openbao` narrows the choice to one place. After
that, every command finds the token on its own:

```sh
diagnos whoami                   # which token, from where, and the groups the vault gave it
diagnos patients list            # opens its own session with one signed request
diagnos logout                   # removes the token from the keyring (and OpenBao, when configured)
```

`whoami` proves the token against the vault and prints the identity, the workspace, where the token came from and the
groups of its session. `status` reports the same identity, OpenBao, the memory enclave without
touching the network; `status --check` also opens a session and lists the groups, and `groups` lists them one per line.

### `DIAGNOS_TOKEN` in CI and containers

In CI and short-lived containers there is no keyring and no one to type: put the token in `DIAGNOS_TOKEN`, straight
from the secret store. It wins over what `login` stored. When the token came from the environment in an interactive
terminal, the CLI says so once, and recommends `diagnos login`.

```sh
DIAGNOS_TOKEN="$(cat /run/secrets/diagnos-token)" diagnos --quiet patients list --all
```

No command asks a person for anything: every invocation opens its own session with one signed request, and opens a new
one if the vault drops it.

## Patients

Lists are **anonymous by default** — ids, versions, groups and flags — so a list never prints names you did not ask
for. `--summary` decrypts each row's names and tags; `get` prints the whole record.

```sh
diagnos patients list --group sg_oncology            # one page, anonymous
diagnos patients list --group sg_oncology --summary  # names and tags too
diagnos patients list --all                          # every page
diagnos patients list --limit 20 --cursor CURSOR     # the next page; the cursor is printed under each page
diagnos patients list --include-deleted              # the trash too
diagnos patients get PATIENT_ID                      # the newest content: a newer web-editor draft wins
diagnos patients get PATIENT_ID --committed          # saved versions only
diagnos patients get PATIENT_ID --version VERSION_ID # one exact version
```

Create from inline flags, or from a JSON file with the complete record:

```sh
diagnos patients create --group sg_oncology --legal-name "Jane Doe" --display-name Jane \
  --birth-date 1990-01-31 --external-id MRN-0042 --tag diabetes --tag follow-up
diagnos patients create --group sg_oncology --file patient.json
```

```json
{
  "legal_name": "Jane Doe",
  "display_name": "Jane",
  "birth_date": "1990-01-31",
  "biological_sex": "FEMALE",
  "address": { "city": "São Paulo", "state": "SP", "country": "BR" }
}
```

A record comes from `--file` or from the inline flags, never both — mixing them is refused, naming the flags.
`--file -` reads it from stdin, as in `jq '.patient' export.json | diagnos patients create --file -`.

**Which security group a write goes to.** `patients create`, `exams create`, `files upload` and `files mkdir` seal
under `--group`, else `DIAGNOS_GROUP`, else — for an exam or its files — the patient's group, else the only group this
session holds (the CLI prints which one it picked). With several groups and none of those, the command stops and lists them:
it never guesses, since sealing under the wrong group hands the record to the wrong team.

An update writes a complete new version from a file. `--expect-version` makes the vault refuse it if someone saved
in between (exit code `7`); `--tag` replaces the tags, and omitting it keeps them:

```sh
diagnos --json patients get PATIENT_ID | jq '.record' > patient.json   # read
$EDITOR patient.json                                                    # change
diagnos patients update PATIENT_ID --file patient.json --expect-version VERSION_ID   # write
```

Archive and delete are flags; delete asks for confirmation unless `--yes`, and is never a hard delete:

```sh
diagnos patients archive PATIENT_ID
diagnos patients unarchive PATIENT_ID
diagnos patients delete PATIENT_ID --yes
diagnos patients restore PATIENT_ID
```

The record's fields, dates and typo protection are the SDK's — see [Patients](patients.md#the-record).

## Exams

The same verbs, with two differences: `create` needs the patient, the one field that travels in clear, and `get`
prints the report as plain text (`--json` has the full record, HTML included).

```sh
diagnos exams list --group sg_radiology --summary
diagnos exams create --patient PATIENT_ID \
  --title "Chest CT" --modality CT --exam-date 2026-09-01
diagnos exams create --patient PATIENT_ID --file exam.json
diagnos exams get EXAM_ID
diagnos exams update EXAM_ID --file exam.json --expect-version VERSION_ID
diagnos exams delete EXAM_ID --yes
```

Write both `report_lexical` and `report_html` in `exam.json` when people will open the report in the web editor —
[Exams](exams.md#the-report) explains why.

## Files

```sh
diagnos files upload --group sg_oncology --exam EXAM_ID scans/*.dcm   # many at once, 100 per reservation
FOLDER=$(diagnos --json files mkdir "CT 2026-09-01" --group sg_oncology | jq -r .node_id)
diagnos files upload --group sg_oncology --folder "$FOLDER" report.pdf
diagnos files list --group sg_oncology --folder "$FOLDER"             # names decrypted
diagnos files list --exam EXAM_ID --all
diagnos files list --include-pending                                  # unfinished uploads too
diagnos files get NODE_ID                                             # metadata and name, never content
diagnos files download NODE_ID                                        # to ./<its name>
diagnos files download NODE_ID -o scan.dcm
```

`download` without `-o` writes to the file's decrypted name in the current directory — its **last path segment
only**, because the web app seals relative paths as names and a crafted `../../.bashrc` must not escape. Reading a
file needs only its node id; `--group` on `list` is a filter, not a requirement.

## Scripting

### JSON output

With `--json`, `stdout` is exactly one JSON document — never wrapped or colored by the terminal renderer, so a long
field cannot break a line. The shapes match the REST API's:

| Command | `stdout` |
|---|---|
| `patients list`, `exams list` | `{"items": [{"index": …, "summary": null or …}], "next_cursor": …}` |
| `patients get`, `exams get`, `create`, `update` | the whole `Patient` / `Exam`: `index`, `record`, `summary`, `version_id`, `draft_rev` |
| `archive`, `unarchive`, `delete`, `restore` | the updated `index` |
| `files list`, `files upload` | `{"items": [{"node": …, "name": …}], "next_cursor": …}` |
| `files get` | `{"node": …, "name": …}` |
| `files mkdir` | `{"node_id": …}` |
| `files download` | `{"node_id": …, "saved_to": …}` |
| `login` | the `whoami` fields, plus `stored_in` and `shadowed_by` (the variables that would win over the stored token) |
| `whoami` | `identity`, `key_id`, `workspace_id`, `token_source`, `security_groups`, `session_expires_at` |
| `logout` | `{"removed_from": […], "diagnos_token_still_set": …}` |
| `groups` | `{"security_groups": […]}` |
| `status` | `workspace_id`, `key_id`, `identity`, `token_source`, `openbao_configured`, `sdk_version`, `memory` — and `security_groups` with `--check` |

```sh
diagnos --json patients list --all | jq -r '.items[].index.patient_id'
diagnos --json exams list --all | jq -r '.items[] | select(.index.patient_id == "PATIENT_ID") | .index.exam_id'
diagnos --json files list --exam EXAM_ID --all | jq -r '.items[] | "\(.node.node_id)\t\(.name)"'
```

Errors never go to `stdout`: they go to `stderr` as one line, and the exit code says what happened.

### Exit codes

`0` is success; `2` a configuration problem (no token found, a token pasted wrong, no safe place to store it); `3`
authentication, permission, session or trust log; `4` not found;
`5` quota; `6` rate limited; `7` conflict; `1` anything else, a local file problem included. The full mapping from
each SDK exception is in [Errors](errors.md#every-exception).

### Unattended jobs

```sh
#!/bin/sh
# nightly-upload.sh — run from cron; the token is in OpenBao (OPENBAO_ADDR, OPENBAO_TOKEN_FILE) or in DIAGNOS_TOKEN
set -eu
diagnos --quiet --no-color files upload --group sg_radiology --exam "$EXAM_ID" /data/outbox/*.dcm
```

Use `--quiet` so no spinner writes to the log, and the exit code — not the text — to decide what happened. With the
service account token no run ever waits for a person.
