
# Concepts

**English** · [Português (Brasil)](concepts.pt-BR.md)

The model behind every call, on one page. Each guide after this one assumes these words mean exactly what they mean
here.

## The pieces

```mermaid
flowchart LR
    subgraph yours["Your infrastructure"]
        P["Your process<br/>diagnos SDK · CLI · API"]
    end
    subgraph diagnos["diagnos"]
        V["api.diagnos.health<br/>index, keys (wrapped), signed URLs"]
        W["diagnos web app"]
    end
    R2[("Object storage<br/>ciphertext only")]
    A(["Workspace admin"])

    P -- "signed requests" --> V
    P -- "presigned PUT / GET" --> R2
    A --> W
    W -- "creates service account tokens" --> V
```

Your process encrypts and decrypts. The vault keeps an **index** (who owns what, which versions exist, keys wrapped
under other keys) and hands out short-lived signed URLs; the bytes themselves go straight between your process and
object storage, already sealed. The web app is where people work — and where an admin creates your process's token.

## Workspace and service account

A **workspace** is one organization's space in diagnos: its people, its patients, its files. A **service account** is
a non-human member of a workspace, approved by an admin for one integration. Its **token** (`dgn_sk2_…`) is both how
your process says *which* service account it is and the key that opens the vault's keys for it.
[Authentication](authentication.md) covers the token in full.

## Token and session

When an admin approves a service account, the admin's browser seals the keys of the chosen security groups to the
token's public keys. Each process then opens a **session** with one request signed by the token — Ed25519 and ML-DSA-65
together — receives the keys that sign its requests, and fetches those sealed group keys, which only the token can
open. No person approves anything at that moment: the admin's decision was made before. A session belongs to the
process that opened it, lives only in its memory and expires; [Sessions](sessions.md) covers its lifecycle.

## Security groups and keys

A **security group** is the unit of access inside a workspace — typically a team or a department (`sg_oncology`).
Each group has a 32-byte **group key**. A session hands your process the keys of the groups granted to its token, and
nothing else: data of any other group stays unreadable to it, even though the vault would happily list its metadata.

Keys nest, so that each one opens only what is below it:

```mermaid
flowchart TD
    G["Group key<br/>one per security group"] -->|wraps| P["Patient key<br/>one per patient"]
    P -->|wraps| E["Exam key<br/>one per exam"]
    P -->|wraps| F["File key<br/>a file of the patient or of an exam"]
    G -->|wraps| N["File key<br/>a file of the group"]
    P -->|seals| R["Record and summary<br/>names, tags"]
    E -->|seals| X["Report and summary<br/>title, modality, date"]
    F -->|seals| B["Name and content"]
```

The wrapped keys are stored in the vault next to the data they protect, so anyone holding the group key — the web app,
or your process with its token — can open them, and nobody else can. Every ciphertext is also tied to its place: one
moved to another patient, version or group does not open. The exact derivations are in
[PROTOCOL.md](../PROTOCOL.md#7-the-data-envelope).

**Who says which key a group has?** Not the vault. The workspace's admins sign a log of the keys in use, and the SDK
checks it before trusting any of them — see [Opening a session](authentication.md#opening-a-session). When someone
leaves a team, an admin rotates the group's key; the SDK follows on its own, and older records stay readable.

> [!IMPORTANT]
> A patient belongs to **exactly one** security group, and its exams live in the same one. Sharing a patient with
> another team means copying it into that team's group, never sharing its key.

## Documents: patients and exams

Patients and exams are **versioned documents**. The SDK models their content as records — `PatientRecord` and
`ExamRecord` — and every write seals a complete record as a new version.

### Versions

A change is always a new, complete version; there are no partial updates. Versions are never rewritten or removed,
so the history of a document is its list of versions (`index.versions`). One version at a time may be *pending*
(reserved but not committed) per document; the SDK reserves, uploads and commits in one call.

### Drafts

The web editor autosaves a **draft head** next to the versions — overwritten in place, never a version. When the
draft is newer than the latest version, it *is* the newest content, and `get()` returns it (`from_draft` is
`True`). The SDK reads drafts; it never writes them.

### The sealed summary

Every write also seals a short **summary** of the record under the record's key — a patient's names, external id,
birth date and tags; an exam's title, modality and date. Lists open these summaries without downloading any version,
which is what makes `vault.patients.list()` cheap. Identity documents never go into a summary.

### Clear metadata and flags

A few fields are deliberately **not** encrypted, because the vault itself must read them to route and authorize:

| Field | On | Why it is clear |
|---|---|---|
| `security_group_id` | every document and file | access control is decided by group |
| `patient_id` | exams | the vault links an exam to its patient without opening either |
| `assigned_specialist_ids` | patients (optional) | the vault filters by assigned specialist |
| `report.status` | exams, when set | `draft` or `published`, a workflow state |
| `is_archived`, `is_deleted` | every document | flags, set without a new version |

Archive and delete are flags, not versions. **Delete is never a hard delete**: it moves the document to the trash,
`restore` brings it back, and its encrypted history stays. The complete list of what the vault can observe is in the
[security model](security.md#what-the-vault-sees).

## Files and folders: nodes

Every file — DICOM, image, video, PDF — and every folder is a **node**. A node belongs to one security group, may
belong to a patient or one of its exams (`patient_id`, `exam_id`) and may live in a folder (`parent_id`). Each file gets
its own key, and its name and type are sealed too; reading one needs only its `node_id`. Nodes are not versioned: an upload is a new node.

A file is `pending` from its reservation until its bytes reach storage and the upload is confirmed, then `ready`.
Lists show ready nodes unless asked for pending ones.

## Lists and cursors

Every list is **cursor-paginated**. `list()` returns one `Page` — its `items` and a `next_cursor` that is `None` on
the last page — and `iter_all()` follows the cursors for you:

```python
from diagnos import Diagnos

with Diagnos() as vault:
    page = vault.patients.list(limit=50)
    while True:
        for row in page:  # iterating a Page iterates its items
            print(row.id)
        if page.next_cursor is None:
            break
        page = vault.patients.list(limit=50, cursor=page.next_cursor)

    total = sum(1 for _ in vault.patients.iter_all())  # the same walk, done for you
```

A page holds at most 200 items. The CLI prints the cursor under each page, and the REST API returns it as
`next_cursor`.
