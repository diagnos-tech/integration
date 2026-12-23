# Testes de contrato · SDK ↔ cofre

[English](README.md) · **Português (Brasil)**

Esta é a suíte de testes de contrato entre o SDK `diagnos` (o consumidor) e o cofre (o provider). Ela roda o SDK de
verdade contra um mock server local do Pact e registra exatamente o HTTP que o SDK mandou e esperou, como
`diagnos-sdk-diagnos-vault.json` — o arquivo que a própria CI do cofre reproduz e verifica antes de implantar.

## O que é teste de contrato guiado pelo consumidor

Num contrato guiado pelo consumidor, o *consumidor* de uma API (aqui, o SDK) escreve testes que exercitam o próprio
código de cliente contra um mock do *provider* (o cofre), e esses testes geram um arquivo de contrato descrevendo
cada interação: a requisição que o consumidor manda e a forma de resposta de que ele precisa de volta. O provider
então reproduz esse mesmo arquivo contra a implementação de verdade dele ("verificação do provider") para provar que
atende a todo consumidor que depende dele. O contrato é gerado a partir dos testes do consumidor, não escrito à mão
— é isso que "guiado pelo consumidor" significa, e é por isso que ele não pode divergir do que o SDK de fato faz: o
arquivo é subproduto de testes que falham se o comportamento real do SDK discordar dele.

## O que esta suíte prova, e o que ela não prova

- **Esta suíte prova**: que o SDK manda exatamente as requisições que `diagnos-sdk-diagnos-vault.json` descreve, e lê
  com sucesso exatamente as respostas que ele descreve. Todo teste em `contracts/tests` exercita código real do SDK
  (`VaultTransport`, `open_token_session()`, `SessionManager.lock()`, os recursos) contra o mock server do Pact, que reprova o teste se o SDK
  mandar uma requisição que nenhuma interação descreve, ou se uma interação nunca for exercitada.
- **Esta suíte não prova**: que o cofre de fato se comporta assim. Essa metade — a "verificação do provider" — roda
  no próprio repositório (privado) do cofre, que vendoriza este arquivo de contrato e o reproduz contra um cofre de
  verdade, com um manipulador de provider state que semeia o dado que o `providerStates` de cada interação exige. Se
  o comportamento do cofre e este contrato discordarem, a verificação do provider falha lá, não aqui.
- **Não há broker do Pact** nesta configuração. O contrato viaja como um arquivo JSON commitado
  (`contracts/diagnos-sdk-diagnos-vault.json`), não por um serviço de broker; o repositório do cofre o obtém
  vendorizando este aqui (diretamente, ou por qualquer mecanismo que aquele repositório documenta).

## Como rodar

```sh
make contract         # roda a suíte; numa rodada completa e aprovada, regera o contrato commitado
make contract-check   # roda a suíte e falha se o contrato regenerado diferir do commitado
```

`make contract` é o que você roda depois de mudar o comportamento HTTP do SDK ou adicionar uma interação, antes de
commitar. `make contract-check` é o que a CI roda (o job `checks` do `.github/workflows/ci.yml`) — nunca reescreve o
arquivo, só compara.

## Como funciona o determinismo

Um arquivo Pact registra os *exemplos* concretos com que cada interação foi definida, não só a forma deles — e
vários desses exemplos (uma sessão selada, uma chave de grupo selada, um registro) são ciphertext de verdade
que o SDK precisa de fato decifrar. Se esse ciphertext fosse produzido com aleatoriedade real, o arquivo de contrato
mudaria a cada rodada mesmo sem nada no comportamento do SDK ter mudado. Três coisas mantêm isso estável:

1. **Oráculos de cripto com rótulo fixo** (`contracts/tests/_crypto.py`). Toda entrada aleatória que o protocolo
   normalmente sorteia (secreta X25519 efêmera, moeda do encapsulamento ML-KEM, nonces de AEAD) é
   derivada deterministicamente de um rótulo de string fixo com SHA-256 (`fixed_bytes(label)`), usando
   implementações independentes (`pynacl`, `kyber-py`, `cryptography` — não o próprio enclave Rust do SDK), então um
   teste de contrato que passa também confere o enclave contra uma segunda implementação do formato de fio. **Isto é
   um oráculo de teste, nunca um padrão a copiar**: reusar um nonce sob uma chave de verdade em código de produção é
   exatamente o que o SDK foi feito para nunca fazer.
2. **Normalização** (`contracts/tests/conftest.py::normalize`). A saída crua do Pact inclui metadados de ferramenta
   (`metadata.pactRust`, qual build do `pact_ffi` gravou o arquivo) e interações na ordem em que os testes rodaram.
   A normalização descarta os metadados de ferramenta e ordena as interações por `(description, providerStates)`,
   então o arquivo commitado é uma função pura das interações em si — uma atualização de dependência ou um arquivo
   de teste reordenado nunca produz diff.
3. **Rodadas parciais nunca reescrevem o arquivo.** `pytest_sessionfinish` só grava (ou, com `--contract-check`,
   compara) quando a rodada foi a suíte completa e todo teste passou (`_is_partial_run` verifica `-k`, `-m`, `--lf`,
   ou um path restrito). Rode um arquivo só, ou uma expressão `-k`, durante o desenvolvimento sem medo de sobrescrever
   o contrato commitado com uma visão parcial dele.

## Matchers vs. literais: as duas regras

Direto da docstring de módulo de `_wire.py`, porque são o ponto inteiro de um contrato guiado pelo consumidor:

1. **Só o que o SDK lê entra numa resposta.** O cofre pode mandar mais — o Pact aceita chave a mais num corpo de
   resposta — mas o contrato trava exatamente o que quebraria o SDK, nada que ele só tolera.
2. **Um valor é literal quando o SDK decide com base nele, matcher quando só a forma importa.**
   `"status": "approved"`, `"mode": "single"`, `"success": true` são literais — um valor de enum renomeado é um SDK
   quebrado. Ids, timestamps e ciphertext são matchers (regex/tipo) — um id diferente vindo do cofre de verdade não
   é um SDK quebrado.

## Identidade: o token de conta de serviço

Toda interação, menos o relógio, se autentica com um token de conta de serviço (`dgn_sk2_…`) assinando cada requisição
com HTTP Message Signatures (RFC 9421) — `Signature-Input`, `Signature` e, com corpo, `Content-Digest` (RFC 9530) — e
**sem header `Authorization`**. O token é montado de rótulos fixos em `contracts/tests/_identity.py` (key id
`svc_<hex>`, workspace `ws-contract`), nunca guardado. Os headers são travados pela forma: os componentes cobertos
exatos daquela requisição (`"@method" "@authority" "@path"`, mais `"@query"` com query string e `"content-digest"` com
corpo), a ordem dos parâmetros `created`, `keyid="svc_<32 hex>"`, `nonce`, `alg="ed25519+ml-dsa-65"`, e uma assinatura
de 3373 bytes (Ed25519 ‖ ML-DSA-65) em base64 padrão. Como `created`, `nonce` e o host são os da repetição, a
verificação do provider no cofre precisa **reassinar cada requisição repetida** com um token que ela criou para o
provider state, exatamente como já reassina o HMAC de sessão (`X-Signature-*`), que continua em toda rota de sessão.

A sessão em si é ciphertext de verdade: o `POST …/session` responde com a sessão selada para as próprias chaves
X25519 + ML-KEM-768 do token do contrato, pelos oráculos independentes de `_crypto.py`. A chave do grupo é outra
chamada, `member-keys`: um selo para as mesmas chaves, mais o log de confiança assinado que o SDK confere a partir da
âncora dentro do token (`contracts/tests/_trust.py` escreve esse log). Do lado do provider o state cria um token de
verdade, então o cofre sela para ele; só as formas são travadas. Uma interação trava uma falha de credencial:
`401 CredentialKeyRevoked` no `POST …/session`.

## Provider states e geradores de path

Toda interação que precisa do cofre numa condição específica declara uma entrada `providerStates`: um nome mais
parâmetros. A verificação do provider, do lado do cofre, roda um manipulador de state associado a esse nome exato
antes de reproduzir a interação, e é responsável por semear o que aquele state exige. `workspace_state()`
(`_wire.py`) sempre acrescenta `workspace_id`, já que quase todo path é restrito a um workspace.

Paths de requisição que embutem esses mesmos valores usam `path(example, pattern=..., expression=...)`
(`_wire.py`): `pattern` é o matcher regex que o lado consumidor confere contra o path, e `expression` é um gerador
`ProviderState` do Pact — um template com marcadores `${nome}` que o manipulador de state do cofre preenche com os
ids *reais* que acabou de semear, para a verificação exercitar o próprio workspace e paciente do cofre em vez de
adivinhar os fixos do consumidor (`ws-contract`, `patient-contract-0001`). Os marcadores em uso atualmente:

- `${workspace_id}` — todo path sob `/api/external/v1/workspaces/{workspace_id}/...`.
- `${document_id}` — o id do paciente ou do exame nas rotas dele; `${patient_id}` e `${exam_id}` onde uma interação
  precisa dos dois.
- `${version_id}` — o path de commit, `…/versions/{version_id}/commit`, e a versão que uma reserva sob trava espera.
- `${node_id}` e `${parent_id}` — um arquivo, e a pasta que o guarda.
- `${security_group_id}` — onde quer que um grupo seja citado: corpos, chaves embrulhadas, a listagem da pasta.
- `${upload_id}`, `${etag}`, `${last_etag}` — o que o armazenamento respondeu sobre um envio multipart.
- `${security_context_value}` — o contexto que o cofre recalcula e compara numa criação.
- `${roster_digest}` — o path do rol, `…/trust/roster/{roster_digest}`.

Um valor fora do path (um campo de corpo, um parâmetro de query) é marcado com `from_state(example, name)`
(`_wire.py`).

Todo nome de provider state no contrato atual, e o que o cofre precisa semear para cada um:

| Provider state | Parâmetros | O cofre precisa semear |
|---|---|---|
| `a service account token can open a session` | `workspace_id` | Uma conta de serviço com um token `dgn_sk2_` ativo — o `POST …/session` responde `201` com a sessão selada para as chaves do token. |
| `the service account's key was revoked` | `workspace_id` | Um token de conta de serviço cuja chave foi revogada — o `POST …/session` responde `401 CredentialKeyRevoked`. |
| `an SDK session is active` | `workspace_id` | Uma sessão ativa de um token de conta de serviço, para a qual o cofre aceita o `session/lock`. |
| `a security group key was sealed for the service account's key` | `workspace_id`, `security_group_id`, `roster_digest` | A chave corrente do grupo selada para a chave da conta de serviço, o log de confiança do workspace com a entrada de gênese, e o rol para o qual essa entrada aponta, servido sob `roster_digest`. O rol lista primeiro o dono, depois a chave da conta de serviço. |
| `the SDK session holds the key of a security group` | `workspace_id`, `security_group_id`, `patient_id`, `node_id`, `security_context_value` | Uma sessão ativa cuja conta de serviço pertence a `security_group_id` e pode criar pacientes e arquivos nele, com orçamento de armazenamento. `security_context_value` é o contexto que o cofre recalcula para `patient_id`. |
| `a patient can receive a new exam` | `workspace_id`, `security_group_id`, `patient_id`, `exam_id`, `security_context_value` | Um paciente confirmado daquele grupo; `exam_id` é um id que ninguém usa ainda, e `security_context_value` o contexto que o cofre recalcula para ele. |
| `an exam can receive a file` | `workspace_id`, `security_group_id`, `patient_id`, `exam_id`, `node_id` | Um exame confirmado de um paciente confirmado daquele grupo; `node_id` é um id que ninguém usa ainda. |
| `a patient has an uploaded version waiting to be committed` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | Um paciente com `version_id` reservada na trilha `data` e o objeto já enviado, para o commit encontrá-lo. |
| `an exam has an uploaded version waiting to be committed` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | O mesmo para um exame (sem segmento de trilha nas rotas). |
| `a patient has one committed version` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | Um paciente com uma versão `data` confirmada, sem versão pendente e sem rascunho; o único paciente vivo que a conta de serviço lista. |
| `a patient has a draft newer than its latest version` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | Como acima, mais uma cabeça de rascunho `data` com `updated_at` posterior ao `created_at` da última versão. |
| `a patient has a committed version and another one pending` | `workspace_id`, `security_group_id`, `document_id`, `version_id` | Uma versão `data` confirmada mais uma reserva não expirada feita por **outra** conta (o cofre deixa uma conta trocar a própria), para uma reserva nova responder `409 DocumentVersionPending`. |
| `an exam has one committed version` | `workspace_id`, `security_group_id`, `document_id`, `version_id`, `patient_id` | Um exame com uma versão confirmada, e o paciente a que ele pertence. |
| `a file was uploaded and awaits confirmation` | `workspace_id`, `security_group_id`, `node_id` | Um arquivo do grupo, enviado de uma vez pela conta de serviço, ainda `pending`, cujo objeto já está no armazenamento. |
| `a file of an exam was uploaded and awaits confirmation` | `workspace_id`, `security_group_id`, `patient_id`, `node_id` | O mesmo para um arquivo cujo dono é o paciente de um exame. |
| `a folder holds one ready file` | `workspace_id`, `security_group_id`, `node_id`, `parent_id` | Uma pasta (`parent_id`) do grupo com exatamente um nó: um arquivo pronto, enviado de uma vez. |
| `a large file was reserved and its upload created in storage` | `workspace_id`, `security_group_id`, `node_id`, `upload_id` | Um arquivo multipart reservado pela conta de serviço, e o envio multipart `upload_id` já aberto no armazenamento, na chave dele. |
| `a multipart upload is registered` | `workspace_id`, `security_group_id`, `node_id` | Como acima, com o envio já registrado no cofre e nenhuma parte enviada. |
| `a multipart upload received all its parts` | `workspace_id`, `security_group_id`, `node_id`, `etag`, `last_etag` | Como acima, com todas as partes no armazenamento; `etag` e `last_etag` são os ETags que o armazenamento respondeu. |

## Como adicionar uma interação, passo a passo

1. **Escolha ou crie um arquivo de teste** em `contracts/tests/` para a área de comportamento (`test_clock.py`,
   `test_session.py`, ou um novo `test_<area>.py` para uma superfície nova).
2. **Declare a interação** na fixture `pact`: `pact.upon_receiving("uma descrição em inglês simples")`, depois
   `.given(nome_do_state, params)` se precisar de provider state (use `workspace_state()` de `_wire.py` para sempre
   levar `workspace_id`), `.with_request(...)`, `.with_headers(...)` (reaproveite `identity_headers(query=…,
   body=…)` de `_identity.py`, ou `signed_headers(query=…, body=…)` de `_wire.py` numa rota de sessão),
   `.with_body(...)`, `.will_respond_with(status)`, `.with_body(...)` para a
   resposta.
3. **Aplique as regras de matcher/literal acima** a todo campo do corpo de resposta: `match.regex`/`match.str`/
   `match.int`/`match.each_like` para campos onde só a forma importa, um valor puro ou `literal(...)` (`_wire.py`)
   para o que o SDK decide com base nele.
4. **Exercite código real do SDK** contra o mock server do `pact.serve()` — monte um transporte com
   `make_transport()` (`conftest.py`) ou chame a função/método de nível mais alto sob teste (`open_token_session()`,
   `SessionManager.lock()`, um novo método de recurso) — nunca HTTP escrito à mão via `httpx` direto contra o mock
   server.
5. **Faça a asserção sobre o retorno do SDK**, não sobre o HTTP cru — o ponto é que o SDK interpretou corretamente
   o que o contrato diz que o cofre manda.
6. **Rode `make contract`.** Se o teste passar e a suíte inteira passar, `contracts/diagnos-sdk-diagnos-vault.json`
   é regenerado com sua interação incluída, normalizada e ordenada junto com as demais.
7. **Faça commit do arquivo regenerado junto com o teste.** O `make contract-check` da CI reprova um PR que muda o
   comportamento HTTP do SDK sem uma mudança de contrato correspondente (veja [`../CONTRIBUTING.pt-BR.md`](../CONTRIBUTING.pt-BR.md)).

## Como ler um diff de contrato num pull request

O arquivo é ordenado e normalizado, então um diff é significativo, não ruído de reordenação. Ao revisar um, confira:

- **Uma interação nova** (bloco novo de `description`/`providerStates`): o teste do PR justifica isso, e o nome do
  provider state soa como algo que o manipulador de state do cofre consegue plausivelmente semear? Se for
  genuinamente um nome de state novo, o lado do cofre precisa de um manipulador correspondente antes que a
  verificação passe lá — sinalize isso no PR.
- **Uma regex de `matchingRules` alterada, ou um valor literal alterado**: é o sinal de que o SDK agora exige uma
  forma diferente ou decide com base num literal diferente de antes — deveria remeter a uma mudança correspondente
  no código do SDK no mesmo PR, não aparecer sozinho.
- **Um campo do corpo de resposta desaparecendo**: o SDK parou de lê-lo. Confirme que isso é intencional (código
  morto removido) e não um campo de que o SDK ainda precisa mas o teste deixou de afirmar.
- **Um diff no formato de `pactRust`/versão de ferramenta**: não deveria acontecer — a normalização remove
  `metadata.pactRust` especificamente para evitar isso. Se você ver um, algo passou por cima de
  `normalize()`/`render()`.

## Escopo atual, e o que não está aqui

O contrato cobre: o relógio do cofre (`GET /time`); a sessão do token (abri-la, um token revogado, encerrá-la com
`POST workspaces/{workspace_id}/session/lock`); as chaves de grupo (`member-keys`, o log de confiança e o rol dele);
documentos versionados — criar paciente ou exame (contexto, criação, commit), abrir a versão corrente, preferir um
rascunho mais novo, reservar a próxima versão sob a trava de conflito, arquivar sem versão nova, listar, e recuar
diante de uma versão pendente; e arquivos — de um grupo e de um exame: contexto, reserva, confirmação, ler um arquivo
pronto, listar uma pasta, criar uma pasta, e a rota multipart inteira (registrar, pedir partes, concluir, abortar).

Duas coisas não estão aqui, e os testes de unidade do SDK as cobrem contra um dublê do cofre
(`apps/sdk/tests/resources/vault_double/`):

- **Gerações anteriores de uma chave de grupo** (`security-groups/{id}/generations`), que o SDK pede quando um registro
  foi escrito antes de a chave do grupo ser trocada.
- **A conversa com o armazenamento de objetos**, inclusive a requisição assinada que abre um envio multipart: URLs
  pré-assinadas do armazenamento não são a API do cofre. A assinatura é conferida byte a byte contra um vetor que o
  próprio assinador do cofre produziu.

Veja [`../docs/COMPATIBILITY.pt-BR.md`](../docs/COMPATIBILITY.pt-BR.md).
