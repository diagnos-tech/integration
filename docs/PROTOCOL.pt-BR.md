# PROTOCOL — o contrato entre o SDK e o cofre

[English](PROTOCOL.md) · **Português (Brasil)**

Normativo. Todo formato abaixo é travado por `apps/sdk/tests/vectors/`,
gerados pela implementação de referência do cofre. Quando este documento e um
vetor discordam, o vetor vence e este documento tem um bug.

O que ainda está em aberto entre os dois lados está em
[COMPATIBILITY.pt-BR.md](COMPATIBILITY.pt-BR.md).

## 0. Convenções

- `b64url` = RFC 4648 §5 **sem padding**. `hex` = minúsculo. JSON é UTF-8.
  Ids são strings opacas. Tempo: o `expires_at` de uma sessão é segundo Unix
  (`_ms` = milissegundos); `created_at`/`updated_at`/`completed_at` em
  índices, nós e entradas do log são **strings** ISO-8601.
- Base: `https://api.diagnos.health`. Audiência do SDK: `/api/external/v1`.
- Toda resposta é um envelope:
  ```json
  { "success": true,  "status": "success", "status_code": 200, "result": {…}, "docs": "https://api.diagnos.health/docs" }
  { "success": false, "status": "fail",    "status_code": 4xx, "errors": [{ "code": "QuotaExceeded", "message": "…", "trace_id": null }], "docs": "…" }
  ```
  Decida pelo `code`, nunca pela `message`. `X-Request-Id` vem em toda
  resposta. `GET /time` (§2) é a única exceção: responde um `{"result": …}`
  cru, sem envelope.

## 1. Identidade: o token de conta de serviço

`DIAGNOS_TOKEN` (ou o chaveiro do sistema, ou o OpenBao em `<prefixo>/token`)
guarda uma linha, de uns 145 caracteres:

```
dgn_sk2_<b64url( key_id(16) ‖ seed(32) ‖ identity_digest(32) ‖ workspace_id(UTF-8) ‖ crc32(4) )>
```

- `key_id`: 16 bytes aleatórios, mostrados como `svc_<32 hex>`; a identidade é
  `svc_<32 hex>@<workspace_id>.diagnos.health`.
- `seed`: 32 bytes do CSPRNG do navegador do admin — o único segredo; o cofre
  nunca o vê.
- `identity_digest`: a impressão digital das chaves públicas do próprio
  workspace (§6). É a âncora contra a qual toda chave de grupo é conferida, e
  vem do navegador do admin, não do cofre.
- `workspace_id`: o id do workspace em UTF-8, para o cofre ler as públicas com
  uma busca direta. O SDK de referência aceita `[A-Za-z0-9_-]{1,64}` e recusa
  qualquer outra coisa antes de qualquer chamada de rede.
- `crc32`: CRC-32 (IEEE), big-endian, sobre UTF-8(`"dgn_sk2_"`) e todo campo
  antes dele. Pega um token cortado ou colado errado antes de qualquer chamada
  de rede; não é integridade criptográfica — a assinatura é. O payload precisa
  ser base64url canônico (sem padding, sem bits sobrando); espaço em volta é
  removido.

Toda chave deriva da seed:
`HKDF-SHA-256(ikm = seed, salt = UTF-8("diagnos-sa-token-v1"), info = UTF-8(rótulo), L)`.

| `rótulo` | `L` | Chave | Chave pública |
|---|---|---|---|
| `ed25519` | 32 | seed Ed25519 (RFC 8032) | 32 B |
| `ml-dsa-65` | 32 | ξ do `KeyGen_internal` do ML-DSA-65 (FIPS 204) | 1952 B |
| `x25519` | 32 | escalar X25519 (RFC 7748, com clamp) | 32 B |
| `ml-kem-768` | 64 | `d ‖ z` do `KeyGen_internal` do ML-KEM-768 (FIPS 203) | 1184 B (chave de encapsulamento) |

O SDK de referência lê o token e deriva as quatro chaves dentro do enclave de
memória; a seed e as privadas nunca saem dele. O token assina toda requisição
(§3) e abre o que é selado para ele (§5, §6). É a única credencial: um token
`dgn_sk1_` ou `apikey-` é recusado antes de qualquer chamada de rede.

Vetor: `sdk-token-v2.json`.

## 2. Relógio

As assinaturas levam um horário que o cofre confere dentro de ±120 s (o HMAC
de sessão) ou ±60 s (a assinatura do token, `401 CredentialClockSkew`) do
relógio dele. Antes da primeira requisição assinada: `GET /time`, sem
autenticação, sem envelope → `{"result": <server_ms>}`. Diferença =
`server_ms − local_ms`; use a mediana de três idas e voltas. Diante de
`401 SignatureTimestampSkew`, ressincronize e tente de novo uma vez.

## 3. Assinaturas da requisição

### A assinatura do token (RFC 9421)

Toda requisição, menos o `GET /time`, leva uma assinatura
[RFC 9421](https://www.rfc-editor.org/rfc/rfc9421) sob um rótulo só,
`diagnos`, e nenhum header `Authorization`:

```
Signature-Input: diagnos=("@method" "@authority" "@path" ["@query"] ["content-digest"]);created=<s unix>;keyid="svc_<32 hex>";nonce="<16 B b64url>";alg="ed25519+ml-dsa-65"
Signature:       diagnos=:<base64( ed25519_sig(64) ‖ ml_dsa_65_sig(3309) )>:
Content-Digest:  sha-256=:<base64(SHA-256(corpo))>:        (só com corpo)
```

- Componentes, nesta ordem: `@method`, `@authority`, `@path`, `@query` só
  quando há query, `content-digest` só quando há corpo. Parâmetros, nesta
  ordem: `created`, `keyid`, `nonce`, `alg`. A base da assinatura é a da RFC
  9421 §2.5.
- `@authority` é o host para o qual o cliente mandou a requisição: em
  minúsculas, com a porta só quando não é a padrão do esquema (RFC 9421
  §2.2.3). **Uma requisição assinada para um host é recusada por qualquer
  outro** (`401 CredentialSignatureInvalid`), então uma assinatura capturada
  por um host que se passa pelo cofre não vale nada no cofre. Um proxy na
  frente do cofre precisa repassar o `Host` original.
- `@path` e `@query` são os bytes do fio, percent-encoded, nunca decodificados
  nem ordenados.
- `keyid` é só o id da chave; o workspace vem da rota, então o token só
  autentica em rotas sob `/workspaces/{workspace_id}/`.
- A assinatura é a concatenação de Ed25519 (puro) e ML-DSA-65 (modo puro,
  contexto FIPS 204 `ctx = UTF-8("diagnos-sa-request-v1")`), as duas sobre a
  mesma base: 3373 bytes, base64 padrão. O cofre verifica as duas, e as duas
  precisam passar; outro tamanho, outro `alg` ou uma metade que falhe é
  `401 CredentialSignatureInvalid`. O SDK de referência assina o ML-DSA-65 no
  modo hedged (aleatoriedade nova).
- `created` dentro de ±60 s; o `nonce` vale uma vez só
  (`401 CredentialReplayed`).

### O HMAC de sessão

Toda requisição feita com uma sessão viva leva também três headers. Só o
`GET /time` e a requisição que abre a sessão (§5) vão sem eles:

```
X-Signature-Timestamp: <segundos unix, decimal, relógio do servidor>
X-Signature-Nonce:     <≥16 bytes aleatórios, b64url; único por requisição>
X-Signature-Hmac:      <hex(HMAC-SHA512(sign_key, canonical))>
```

`canonical` são oito linhas unidas por `\n` (0x0A), codificadas em UTF-8:

```
diagnos-request-v2 \n vault \n METHOD \n PATH \n QUERY \n TIMESTAMP \n NONCE \n sha256hex(BODY)
```

1. `diagnos-request-v2`, a versão do formato, e `vault`, o serviço para o qual
   a assinatura vale: uma feita para outro serviço nunca passa aqui.
2. `METHOD` em ASCII maiúsculo.
3. `PATH` exatamente como vai no fio, percent-encoded, **nunca decodificado**
   (`/api/external/v1/workspaces/ws%201/patients`).
4. `QUERY` sem o `?`; divida em `&`, ordene os pares `k=v` crus por ponto de
   código, una com `&`; string vazia quando não há query.
5. `TIMESTAMP` e `NONCE`, os textos exatos dos headers.
6. SHA-256 em hex dos bytes crus do corpo; um corpo vazio resume a string
   vazia (`e3b0c442…b855`).

Um par `(timestamp, nonce)` vale uma vez só: o cofre responde
`409 ReplayDetected` a um reenvio idêntico byte a byte. Retentativas geram um
par novo.

Vetor: `request_signature.json`.

## 4. Chaves de sessão

Uma sessão é `session_id`, `sign_key` (32 B, HMAC) e `enc_key` (32 B), válida
até `expires_at`. Este SDK assina com `sign_key`; hoje não usa `enc_key` para
nada.

Toda chave que o SDK cria é sorteada dentro do enclave como
`SHA-256(os_random(32) ‖ estado ‖ contador)`. O `os_random(32)` sempre domina
cada bloco. O `estado` existe para misturar uma semente de fora, o que ajuda
uma máquina clonada de um snapshot; o cofre não manda essa semente a contas de
serviço, então hoje a aleatoriedade é a do sistema operacional.

## 5. Abrir uma sessão

```
POST /api/external/v1/workspaces/{workspace_id}/session          (a assinatura do token, sem corpo, sem HMAC)
→ 201 { "session_id", "expires_at", "sealed_session": <HybridSeal> }
```

- O selo é feito para as próprias públicas X25519 + ML-KEM-768 do token (§1),
  com a construção da §6.
- `sealed_session` abre (AAD = UTF-8(`diagnos-sa-session-v1:<workspace_id>:<key_id>`))
  no JSON `{"session_id","sign_key":"<32 B b64url>","enc_key":"<32 B b64url>","expires_at"}`.
- O cofre pode devolver a sessão viva da conta em vez de uma nova.
- `POST /api/external/v1/workspaces/{workspace_id}/session/lock` (a assinatura
  do token + HMAC, sem corpo) a encerra.
- Uma requisição de dado respondida com `401 SessionNotFound` significa que o
  cofre perdeu a sessão: o SDK de referência abre outra e tenta de novo uma
  vez.
- `401 CredentialKeyRevoked`: a chave foi revogada; os selos dela sumiram.

Nenhuma pessoa participa: não há código nem aprovação. A sessão não leva chave
de grupo; elas são a requisição seguinte (§6).

## 6. Selos, o log de confiança e as chaves de grupo

### HybridSeal — X25519 + ML-KEM-768

A mesma construção sela a sessão (cofre → SDK) e as chaves de grupo (navegador
de um admin → SDK).

```
eph            = X25519.keygen()
ss1            = X25519(eph.secret, recipient.x25519)                 32 B
(kem_ct, ss2)  = ML-KEM-768.encaps(recipient.mlkem768)                1088 B, 32 B
encapsulation  = eph.public ‖ kem_ct                                  1120 B
key            = HKDF-SHA256(ikm = ss1 ‖ ss2, salt = ∅, info = utf8(info) ‖ encapsulation, L = 32)
nonce          = random(12)
ct             = AES-256-GCM(key, nonce, plaintext, aad)              (tag no fim, 16 B)
wire           = { "salt": b64url(encapsulation), "nonce": b64url(nonce), "ciphertext": b64url(ct) }
```

`info` é `imgexam-sdk-hybrid-seal-v1` para a sessão e
`diagnos/v1/group-key-seal/<bundle_digest>` para uma chave de grupo, então um
selo feito para um propósito, ou para as chaves de outro destinatário, nunca
abre como o outro. Os dois segredos precisam estar presentes: o desenho
sobrevive a qualquer uma das primitivas quebrada sozinha.

Vetores: `hybrid_seal.json`, `envelope/group-key-seal.json`.

### A codificação canônica

Tudo que é resumido, assinado ou preso a um cifrado passa por uma codificação
injetiva só:

```
canonical(propósito, f1, …, fn) = 0x01 ‖ lp("diagnos") ‖ lp(propósito) ‖ lp(f1) ‖ … ‖ lp(fn)
lp(texto)                       = len_u16_be(utf8(NFC(texto))) ‖ utf8(NFC(texto))
digest(propósito, …)            = b64url(BLAKE2b-256(canonical(propósito, …)))
ad(propósito, …)                = canonical("ad/" + propósito, "v1", …)
```

Um corpo JSON entra como o texto JCS dele (RFC 8785, só inteiros), em um campo,
ou — acima de 65535 caracteres — como a quantidade de pedaços e os pedaços.

Vetor: `envelope/canonical.json`.

### O log de confiança

Os admins do workspace mantêm um log assinado, só de acréscimo, de quem manda e
de que chave cada grupo usa. O cofre o guarda e repassa; não consegue
escrevê-lo. O SDK o lê a partir da entrada para a qual o token dele aponta:

```
GET /api/external/v1/workspaces/{workspace_id}/member-keys[?after_seq=<última seq conferida>]
→ { "log": [<entrada>…], "groups": [{ "group_id", "member_key": { "key_id", "recipient_id", "bundle_digest", "sealed": <HybridSeal> } }] }
GET /api/external/v1/workspaces/{workspace_id}/trust/roster/{digest}
→ { "entries": [{ "recipient_id", "member_id", "kind", "role", "bundle_digest", "groups", "capabilities"? }…], … }
```

Uma entrada tem `seq`, `prev_hash`, `kind` (`genesis`, `checkpoint`,
`rotation`, `owner`), `epoch`, `reason`, `created_at`, `owner`,
`roster: { digest }`, `signatures` e, conforme o tipo, `actor`, `admins`,
`identity`, `groups`, `links`, `rotate`. Quem lê precisa:

1. recusar um campo desconhecido, um faltando, ou um conjunto de assinaturas
   que não seja exatamente o do tipo;
2. partir de uma entrada que traga a identidade do workspace cujo digest é o
   `identity_digest` do token, assinada por essa identidade:
   `identity_digest = digest("workspace-identity", "v1", workspace_id, ed25519, ml_dsa_65, x25519, ml_kem_768)`;
3. encadear cada entrada seguinte: `seq` + 1, e `prev_hash` igual a
   `digest("trust-log-entry", "v1", workspace_id, seq, prev_hash ou "", corpo sem signatures)`
   da anterior;
4. verificar toda assinatura — Ed25519 e ML-DSA-65, as duas, contexto
   `diagnos-vault-transcript-v1` — sobre
   `canonical("trust-log-entry", "v1", workspace_id, seq, hash_da_entrada)`. O
   autor de um `checkpoint` ou de uma `rotation` precisa ser admin **no estado
   anterior à entrada**; uma rotação pede também a identidade antiga e a nova;
5. recusar qualquer passo para trás: dono, época, gerações de grupo e links só
   andam para a frente, e nada que uma entrada de estado inteiro omita some em
   silêncio.

O rol só é acreditado até onde `digest("roster", "v1", workspace_id, rol)` for
igual ao digest da entrada mais nova. Ele precisa listar o dono, e exatamente
uma linha para este `key_id`, do tipo `service_account_key`, com o próprio
`bundle_digest = digest("key-bundle", "v1", key_id, x25519, ed25519, ml_kem_768, ml_dsa_65, "1")`
deste token. Os `groups` dessa linha são os que o token recebe.

O estado conferido uma vez fica pela vida do processo e as leituras seguintes
continuam dele, então um cofre que responde com um log mais velho não leva o
SDK de volta. Qualquer falha é `TrustError`, e nada é aberto.

### Chaves de grupo

Uma chave de grupo são 32 bytes aleatórios com uma `generation` (a partir de
1) e um `key_id`. A AAD do selo é
`ad("group-key-seal", workspace_id, group_id, generation, key_id, recipient_id, bundle_digest)`.
A geração vem do log, nunca da resposta que traz o selo, e a chave aberta
precisa bater com o compromisso do log:

```
compromisso = b64url(BLAKE2b-256(key = chave_do_grupo, canonical("group-key-commitment", workspace_id, group_id, key_id)))
```

Girar um grupo cria uma geração nova. Os registros gravados antes seguem sob a
chave antiga, que fica embrulhada sob a nova:

```
GET …/security-groups/{group_id}/generations?below=<n>
→ { "generations": [{ "generation", "key_id", "chain_wrap"?, "gap"?, "bridge_wraps"? }…] }
```

`chain_wrap` guarda a geração anterior (`group-key-chain-wrap`, §7). Depois de
uma recuperação do dono pode existir um `gap: { after, upto }`: o `chain_wrap`
guarda então a geração `after`, e o que está dentro da lacuna só se alcança
por uma entrada de `bridge_wraps`. Uma criação feita com uma geração antiga
recebe `409 StaleGroupGeneration`: leia o log de novo, embrulhe sob a chave
nova, tente mais uma vez.

Vetores: `envelope/trust-log.json`, `envelope/transcripts.json`,
`ed25519-strict.json`.

## 7. O envelope de dado

Todo registro, nome e chave embrulhada usa um envelope só, descrito pelo lugar
a que pertence: que chave se deriva, a que ids ele fica preso, e o bloco que
esconde o tamanho exato do texto claro.

```
derivada   = BLAKE2b-256(key = chave-pai, canonical("kdf/" + rótulo, ids da kdf…))
nonce      = random(24)
preenchido = texto ‖ 0x80 ‖ 0x00…              (até o próximo múltiplo do bloco; sem bloco = sem preenchimento)
ct         = XChaCha20-Poly1305(derivada, nonce, preenchido, ad = ad(rótulo, ids da AD…))      (tag no fim, 16 B)
forma JSON = { "version": 1, "nonce": b64url(nonce), "ciphertext": b64url(ct) }         chaves, resumos, nomes
objeto     = 0x01 ‖ nonce(24) ‖ ct                                                      corpos no armazenamento
```

| `rótulo` | Chave-pai | Ids da chave derivada | Ids da AD | Bloco |
|---|---|---|---|---|
| `group-key-chain-wrap` | chave de grupo mais nova | workspace, grupo, geração | os mesmos, `key_id` (da chave antiga) | — |
| `patient-key-wrap` | chave do grupo | workspace, grupo, paciente | os mesmos, geração, contexto | — |
| `patient-summary` | chave do paciente | workspace, paciente | os mesmos, contexto | 256 |
| `patient-record-content` | chave do paciente | workspace, paciente, trilha, versão | os mesmos, contexto | 1024 |
| `patient-record-draft` | chave do paciente | workspace, paciente, trilha | os mesmos, contexto | 1024 |
| `document-key-wrap` | chave do paciente | workspace, paciente, exame | os mesmos, contexto | — |
| `media-output-key-wrap` | chave do exame | workspace, exame | os mesmos, contexto | — |
| `document-summary` | chave do exame | workspace, exame | workspace, paciente, exame, contexto | 256 |
| `document-content` | chave do exame | workspace, exame, versão | os mesmos, contexto | 1024 |
| `document-draft` | chave do exame | workspace, exame | os mesmos, contexto | 1024 |
| `file-key-wrap` (arquivo do grupo) | chave do grupo | workspace, grupo, nó | workspace, `group`, grupo, nó, geração, contexto | — |
| `file-key-wrap` (arquivo do paciente) | chave do paciente | workspace, paciente, nó | workspace, `patient`, paciente, nó, contexto | — |
| `file-metadata` | chave do arquivo | workspace, nó | os mesmos, contexto | 64 |
| `file-content-stream` (§9) | chave do arquivo | workspace, nó, versão | os mesmos, contexto | — |
| `record-sse-c` (§10) | chave do paciente ou do exame | workspace, registro, trilha, versão | — | — |
| `file-sse-c` (§10) | chave do arquivo | workspace, nó, versão | — | — |

O `contexto` é um `security_context.value`: 32 bytes que o cofre calcula para
aquele registro ou objeto, opacos para o cliente. Como os ids e o contexto são
AD, um envelope levado para outro paciente, versão, grupo ou workspace não
abre. As chaves-pai formam uma cadeia só, grupo → paciente → exame ou arquivo,
então a chave de um paciente abre tudo daquele paciente e nada mais.

Vetores: `envelope/derivations.json` trava cada linha; `envelope/aead.json`, a
primitiva.

## Rótulos congelados

Estas strings são constantes de fio: cada uma está dentro de cifrados ou
assinaturas que já existem. Nunca reaproveite uma; uma derivação que muda
ganha uma string nova.

| Rótulo | Propósito | Seção |
|---|---|---|
| `diagnos-sa-token-v1` | `salt` do HKDF que deriva as quatro chaves do token a partir da seed | §1 |
| `diagnos-sa-request-v1` | contexto FIPS 204 da assinatura de requisição do token | §3 |
| `diagnos-request-v2`, `vault` | as duas primeiras linhas da string canônica do HMAC de sessão | §3 |
| `diagnos-sa-session-v1` | prefixo da AAD da sessão selada | §5 |
| `imgexam-sdk-hybrid-seal-v1` | `info` do HKDF da sessão selada; o prefixo é histórico | §6 |
| `diagnos/v1/group-key-seal/` | prefixo do `info` do HKDF de uma chave de grupo selada | §6 |
| `diagnos-vault-transcript-v1` | contexto FIPS 204 das assinaturas do log de confiança | §6 |
| `workspace-identity`, `key-bundle`, `trust-log-entry`, `roster`, `group-key-commitment`, `group-key-seal` | propósitos da codificação canônica | §6 |
| todo `rótulo` da tabela acima | derivação e AD do envelope | §7 |
| `diagnos-node-segment-v1` | prefixo do `info` do HKDF da chave de um segmento de arquivo | §9 |

## 8. Documentos versionados

Pacientes e exames dividem um modelo só: um **índice** que a API expõe (trilhas
de versões, a chave embrulhada, um resumo selado) e, por versão, um objeto
selado no armazenamento, que o SDK lê e escreve por URLs assinadas. Só os
clientes veem texto claro.

**Trilhas.** Um exame tem uma trilha de versões, `data`, que as rotas dele
omitem. Um paciente tem duas: `data` (o registro estruturado) e `file` (o
documento rico do editor web, não exposto pelo SDK), então as rotas dele levam
`/streams/{stream}`.

Índice (`result.document`, a mesma forma em toda resposta):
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

Um paciente pertence a **exatamente um** security group, e os exames dele moram
no mesmo.

Chaves, uma por registro:
- `wrapped_patient_key` — a chave do paciente sob a chave de grupo da
  `key_generation`.
- `wrapped_document_key` — a chave do exame sob a do **paciente** dele.
- `wrapped_media_output_key` — uma segunda chave, sob a do exame, para a mídia
  que a plataforma processa quando alguém permite. O SDK a cria e nunca a usa.

Registros (JSON antes de selar; campos ausentes ficam de fora):
- paciente (trilha `data`) — `legal_name`, `display_name`,
  `identifiers?: [{ name, value, category?, country? }]` (cada `value` é
  `secret:v1:…`, selado pela rota de dado sensível do cofre; abrir um é
  auditado), `external_id?`, `birth_date?`, `biological_sex?`,
  `gender_identity?`, `race_identity?`, `email?`, `phone?`, `address?`,
  `internal_notes?: string[]`, `custom_attributes?: object`.
- exame — `title?`, `modality?`, `exam_date?`, `report_lexical?` (o estado do
  editor, a fonte da verdade), `report_html?` (derivado dele),
  `custom_attributes?: object`.

Resumos (o texto claro do `encrypted_summary`), regravados a cada versão para
as listas abrirem sem baixar nenhuma: paciente
`{ display_name, legal_name, external_id?, birth_date?, biological_sex?, gender_identity?, race_identity?, tags: string[] }`
— nunca documentos de identidade; exame `{ title?, modality?, exam_date? }`.

Datas são instantes UTC ISO 8601 (`Date.toISOString()`), truncadas na precisão
de anonimização do workspace (`month|day|hour|minute|second`) antes de selar.

Rotas (`{base}` = `/api/external/v1/workspaces/{workspace_id}/{patients|exams}`,
`{s}` = `/streams/{stream}` em pacientes, vazio em exames):
```
GET  {base}?limit=&cursor=&security_group_id=&include_deleted=true    → { items: [índice…], next_cursor }
GET  {base}/{id}/index                                                → { document }
POST {base}/reserve   { security_group_id, patient_id }  (pacientes)
                      { patient_id, exam_id }            (exames)     → { security_context }     (não grava nada)
POST {base}   pacientes: { security_group_id, patient_id, security_context, wrapped_patient_key, key_generation,
                           encrypted_summary, content_length, stream: "data", assigned_specialist_ids? }
              exames:    { security_group_id, exam_id, patient_id, security_context, wrapped_document_key,
                           wrapped_media_output_key, encrypted_summary, content_length, stream: "data" }
              → 201 { version_id, security_context, upload: { url, headers, … } }
PUT  upload.url   com upload.headers + SSE-C (§10)                    (corpo = objeto selado)
POST {base}/{id}{s}/versions/{version_id}/commit                      → { document }        (idempotente ao repetir)
GET  {base}/{id}?stream=&version_id=                                  → { document, version, security_context, download }
POST {base}/{id}{s}/versions   { content_length, encrypted_summary, expected_latest_version_id?, assigned_specialist_ids?, revision? }
              → 201 { staged: true, version_id, security_context, upload }   depois PUT, depois commit
POST {base}/{id}{s}/versions   { is_archived?, is_deleted? }          → 200 { staged: false, document }
GET  {base}/{id}{s}/draft                                             → { download, security_context, draft_revision, … } | null
```

Regras:
- **Os ids são do cliente.** O SDK sorteia o id do registro (16 bytes
  aleatórios, b64url), pede o contexto dele com `reserve` e prende os dois nas
  chaves antes de o cofre guardar qualquer coisa. O cofre recalcula o contexto
  e recusa um que não seja o dele.
- Três contextos estão em jogo: o do registro (chaves e resumo), o de cada
  versão (o corpo dela) e o do rascunho. A resposta que traz uma URL traz o
  contexto daquele objeto.
- `content_length` é o tamanho exato do objeto selado, declarado antes de
  selar: `1 + 24 + preenchido + 16`. O `PUT` assinado o trava, e
  `if-none-match: *` quer dizer que uma versão só é criada, nunca regravada.
- Uma mudança é sempre uma versão nova e completa; não há atualização parcial.
  Arquivar e apagar são flags trocadas sem versão, e apagar nunca é um apagar
  de verdade.
- Uma versão pendente por trilha: uma segunda reserva recebe
  `409 DocumentVersionPending` até a primeira ser confirmada ou expirar (tente
  de novo por pouco tempo). `expected_latest_version_id` recebe
  `409 DocumentVersionMismatch` quando outra versão foi confirmada desde então.
- Um exame publicado fica congelado: conteúdo novo recebe
  `409 DocumentPublished`, a não ser que a reserva diga `revision: true`, o que
  o leva de volta a rascunho.
- Leitura: o rascunho vence quando existe e o `updated_at` dele é posterior ao
  `created_at` da última versão; senão, vence a última versão.

## 9. Arquivos e pastas (nós)

Todo arquivo (DICOM, imagem, vídeo, PDF) e toda pasta de um workspace é um
**nó** sob `{base}` = `/api/external/v1/workspaces/{workspace_id}/nodes`. Um nó
é de um grupo ou de um paciente, e a chave dele é embrulhada sob a chave desse
dono; o arquivo de um exame é do paciente do exame.

```
file_key           = random(32)                                   (uma por nó, arquivo ou pasta)
wrapped_file_key   = envelope(chave do dono, file-key-wrap)       (+ key_generation, quando o dono é um grupo)
encrypted_metadata = envelope(file_key, file-metadata, utf8(json({ name, mime_type, exam_id? })))
stream_key, ad     = file-content-stream(file_key, workspace, nó, versão, contexto)
```

A `versão` é o próprio id do nó até o conteúdo ser trocado, e depois o
`storage.replacement_id`. O nome é o que quem subiu escolheu: quem lê nunca
deve usá-lo como caminho local do jeito que veio.

**O objeto.** O texto claro é cortado em segmentos de 5 MiB (`5242880`); um
arquivo vazio tem um segmento vazio. Cada segmento é um
`crypto_secretstream_xchacha20poly1305` da libsodium só dele:

```
chave_do_segmento = HKDF-SHA256(ikm = stream_key, salt = ∅, info = "diagnos-node-segment-v1|" + b64url(ad) + "|" + índice + "|" + total, L = 32)
segmento          = header(24) ‖ (len_u32_be ‖ frame)*
```

Dentro dele, frames de 64 KiB (`65536`) de texto claro, e a sobra — **vazia
quando o tamanho é múltiplo exato** — sempre por último, como `TAG_FINAL`. Para
`n` bytes num segmento: `tamanho = 24 + (⌊n / 65536⌋ + 1) × (4 + 17) + n`,
então um segmento cheio tem `5244605` bytes. Um segmento movido, tirado,
repetido ou de outro objeto não abre. Um segmento é uma parte de um envio
multipart.

Rotas:
```
POST {base}/reserve   { security_group_id, node_ids (≤ 100) } → { items: [{ node_id, security_context }] }     (não grava nada)
POST {base}/uploads   { security_group_id, patient_id?, exam_id?, parent_id?, files: [entrada] (≤ 100) }
     entrada = { node_id, wrapped_file_key, key_generation?, encrypted_metadata, size, file_kind?, media_kind? }   um arquivo
             | { kind: "folder", node_id, wrapped_file_key, key_generation?, encrypted_metadata }                  uma pasta
  → 201 { items: [{ node_id, version_id, kind, wrapped_file_key, security_context,
                    mode?: "single" | "multipart", upload?, part_size?, part_count?, upload_id?, create? }] }
PUT  upload.url   com upload.headers + SSE-C (§10)                                                    single
POST {base}/uploads/complete             { node_ids (≤ 200) } → { ready: [nó…], missing: [id…], rejected: [id…] }
POST create.url   assinado pelo cliente, com create.headers + SSE-C → o UploadId do armazenamento     multipart
POST {base}/{node_id}/multipart          { upload_id }        → registra-o
POST {base}/{node_id}/multipart/credential                    → { create }        (outra, quando a primeira expirou)
POST {base}/{node_id}/multipart/parts    { part_numbers (≤ 200) } → { parts: [{ part_number, url, expires_at }] }
PUT  part.url     com SSE-C (§10); o ETag volta como header da resposta
POST {base}/{node_id}/multipart/complete { parts: [{ part_number, etag }] } → { node }
POST {base}/{node_id}/multipart/abort
GET  {base}?security_group_id=&exam_id=&parent_id=&include_pending=&limit=&cursor=   → { items: [nó…], next_cursor }
GET  {base}/{node_id}                                         → { node, security_context, download }
```

- **Reserva idempotente.** O cofre deduplica pelo `node_id`. A resposta traz a
  `wrapped_file_key` que ele gravou: numa reserva repetida é a da primeira, e é
  sob ela que se cifra.
- **Um segmento, um `PUT`.** Um arquivo de até 5 MiB sobe num `PUT` assinado só
  e é confirmado com os outros do lote; um maior é multipart. `missing` nomeia
  os nós cujo objeto nunca chegou, `rejected` aqueles cujo objeto tinha outro
  tamanho.
- **Abrir um envio multipart.** `create` é uma credencial temporária para essa
  ação só, nesse objeto só: `{ url, region, access_key_id, secret_access_key, session_token, headers }`.
  O próprio cliente assina a requisição com AWS Signature Version 4 (sobre o
  hash do corpo vazio), então a chave de SSE-C faz parte da assinatura e o
  cofre nunca a vê. Um cliente precisa recusar uma `create.url` fora dos hosts
  de armazenamento dele (§10).
- **Arquivos de um exame** precisam de `file_kind`: `pdf`, `dicom` ou `images`
  (imagens e vídeos). Um DICOM também declara `media_kind: "dicom"` e repete o
  `exam_id` no metadado selado. Todo o resto que o SDK sobe é anexo privado,
  que a plataforma não processa.
- **Pastas** ficam prontas na hora. O `parent_id` precisa ser uma pasta pronta
  do mesmo dono.
- **Leituras.** `GET {base}/{node_id}` responde `404` para uma pasta ou um
  envio inacabado. Voltam dois contextos: o do registro (`security_context`,
  para a chave e o metadado) e o do objeto (`node.storage.security_context`,
  para o conteúdo). O `node.storage.size_bytes` dá o total de segmentos; um
  errado muda toda chave e não abre nada.

Vetores: `node_object.json`, `secretstream.json`, `multipart_open.json`.

## 10. SSE-C e hosts de armazenamento

A cifra do lado do servidor do R2 com chave do cliente é uma segunda camada
sobre a cifra ponta a ponta; o cofre nunca vê a chave. Versões de documento,
rascunhos e arquivos a usam, em todo `PUT`, na requisição que abre um envio
multipart, em toda parte e em todo `GET`:

```
chave = record-sse-c(chave do paciente ou do exame; workspace, registro, trilha, versão)    pacientes: trilha = "data"; exames: "report"
      | file-sse-c(file_key; workspace, nó, versão)                                         um rascunho: versão = "draft"
x-amz-server-side-encryption-customer-algorithm: AES256
x-amz-server-side-encryption-customer-key:       base64(chave)          (base64 padrão, com padding)
x-amz-server-side-encryption-customer-key-md5:   base64(MD5(chave))
```

`upload.headers` e `download.headers` levam os valores que o cofre fixou na
assinatura e precisam ir como vieram.

**Hosts de armazenamento.** Uma URL pré-assinada — de documento ou de arquivo —
só é seguida quando é HTTPS num host permitido ou num subdomínio dele: por
padrão, o domínio de conteúdo `diagnosusercontent.com` e o
`r2.cloudflarestorage.com` do R2. `DIAGNOS_STORAGE_HOSTS` (separado por
vírgula) troca a lista. Qualquer outro é recusado antes de um byte sair
(`ProtocolError`): cifrados e chaves de SSE-C só vão para onde o deploy
escolheu.

## 11. O token no OpenBao

Opcional. Num servidor, o próprio token de conta de serviço pode morar no
OpenBao (`diagnos login --store openbao`), KV v2, mount `OPENBAO_MOUNT` (padrão
`secret`), path `{OPENBAO_PATH_PREFIX}/token` (prefixo padrão `diagnos`):
```json
{ "v": 1, "token": "dgn_sk2_…", "saved_at": 1780000000 }
```
O processo que o lê precisa de `read` nesse path e nada mais; guardá-lo usa um
token separado, de escrita (`apps/api/deploy/compose/openbao/`).
`OPENBAO_TOKEN_FILE` pode nomear um arquivo com o token do próprio OpenBao no
lugar de `OPENBAO_TOKEN` (a forma que os orquestradores de container preferem).

Nada além disso é guardado: reiniciar abre uma sessão nova com uma requisição
assinada (§5), então chaves de sessão e de grupo só vivem na memória.

## 12. Erros

| `code` | HTTP | Exceção do SDK |
|---|---|---|
| `ValidationError` e todo outro 400, `RequestBodyTooLarge` (413) | 400/413 | `ValidationError` |
| `Unauthorized`, `SessionNotFound`, `SignatureInvalid`, `SignatureMissing` | 401 | `AuthenticationError` (`SessionNotFound`: sessão nova, a requisição tentada mais uma vez) |
| `CredentialSignatureInvalid`, `CredentialReplayed`, `CredentialClockSkew`, `CredentialKeyRevoked`, `CredentialKeyExpired`, `CredentialKeyUnknown` | 401 | `CredentialSignatureError`, `CredentialReplayError`, `ClockSkewError` (depois de uma ressincronização), `CredentialRevokedError`, `CredentialExpiredError`, `CredentialUnknownError` — cada uma também `AuthenticationError` |
| `CredentialWorkspaceMismatch`, `CredentialScopeMissing` | 403 | `WorkspaceMismatchError`, `ScopeMissingError` — cada uma também `DiagnosPermissionError` |
| `SignatureTimestampSkew` | 401 | ressincroniza o relógio, tenta uma vez, depois `AuthenticationError` |
| `QuotaExceeded`, `BudgetNotProvisioned` | 402 | `QuotaError` |
| qualquer outro 403 | 403 | `DiagnosPermissionError` |
| qualquer 404 | 404 | `NotFoundError` |
| `StaleGroupGeneration`, `DocumentVersionPending`, `DocumentVersionMismatch`, `DocumentPublished`, `ReplayDetected` e todo outro 409 | 409 | `ConflictError` (`ReplayDetected` é tentado mais uma vez com nonce novo; `StaleGroupGeneration`, uma vez, depois de ler o log de novo; `DocumentVersionPending` numa reserva, depois de 1,5 s e 3 s) |
| `RateLimitExceeded` | 429 | `RateLimitError` (respeita o `Retry-After` se vier; senão backoff com jitter, até 3 vezes) |
| 5xx | 5xx | `VaultError` (leva o `trace_id`; uma nova tentativa depois de um backoff fixo) |

Erros que o próprio SDK lança, sem resposta do cofre por trás:

- `TokenError` — o texto não é um token `dgn_sk2_`; notado antes de qualquer
  chamada de rede.
- `TrustError` — o log de confiança, o rol ou uma chave selada não confere
  (§6). Nunca é soluço de rede: não tente de novo.
- `InputError` — o que foi pedido não dá para fazer assim (um grupo que não é o
  do paciente do exame, um tipo de arquivo que um exame não aceita).
- `CryptoError` — um envelope não abriu. Um erro só para toda causa.
- `ProtocolError` — uma resposta bem formada quebra o protocolo (um tamanho
  assinado que não é o do corpo selado, uma parte sem ETag).
- `SessionExpiredError` — não há sessão viva com que assinar.
- `VaultError` com o código sintético `InvalidResponse` — a resposta nem é JSON
  (a página de erro de um proxy).
- `ConflictError` com o código `UploadIncomplete` — o `uploads/complete` listou
  um nó como `missing` ou `rejected`: suba aquele arquivo de novo.

Um commit que falha na rede ou com 5xx é repetido com backoff (0,5 s, 1 s):
commits são idempotentes. Um envio multipart que falha no meio é abortado
antes de o erro ser lançado.

## 13. Limites

Corpo da API 1 MiB · versão de documento ≤ 64 MiB · arquivo ≤ 50 GiB · ≤ 100 arquivos por reserva · ≤ 200 ids por confirmação · `PUT` único = um segmento (5 MiB) · parte multipart = um segmento, ≤ 200 URLs de parte por chamada · página de lista ≤ 200 · um envio pendente expira em 6 h, estendido enquanto partes são assinadas até 48 h; as URLs assinadas dele, em 1 h · uma entrada do log de confiança nomeia ≤ 100 admins, ≤ 100 grupos e ≤ 500 links.
