# Compatibilidade com o cofre

[English](COMPATIBILITY.md) · **Português (Brasil)**

O que neste repositório funciona contra o cofre de hoje (`https://api.diagnos.health`), o que ainda não funciona, e
por quê. Quem o mantém honesto são os [testes de contrato](../contracts/README.pt-BR.md): uma interação só entra no
contrato quando o SDK fala o protocolo atual do cofre para ela.

## Num relance

| Área | Superfície no SDK | Estado | Verificado por |
|---|---|---|---|
| Relógio | `GET /time`, correção de desvio | ✅ Compatível | contrato |
| Identidade | o token de conta de serviço (`dgn_sk2_…`): RFC 9421 sobre método, host, caminho, query e corpo, Ed25519 + ML-DSA-65 | ✅ Compatível | contrato + vetores |
| Sessão | `POST /workspaces/{ws}/session`, selada para o token; `session/lock` | ✅ Compatível | contrato + vetores |
| Assinatura da requisição | `X-Signature-Timestamp` / `-Nonce` / `-Hmac`, formato `diagnos-request-v2` | ✅ Compatível | contrato + vetores |
| Chaves de grupo | `member-keys`, o log de confiança assinado e o rol dele, gerações anteriores | ✅ Compatível | contrato + vetores |
| Pacientes, exames | `vault.patients`, `vault.exams` (documentos versionados) | ✅ Compatível | contrato + vetores |
| Arquivos e pastas | `vault.drives` (`/nodes`: contexto, reserva, `PUT`, confirmação, multipart, lista, leitura, pastas) | ✅ Compatível | contrato + vetores |
| Tokens antigos | `dgn_sk1_…`, `apikey-<jwt>` | ❌ Recusados | testes de unidade |

A CLI (`diagnos[cli]`) e a API (`diagnos[api]`) são cascas finas sobre o SDK: cada comando e cada rota herdam a linha
dele.

"Verificado por contrato" quer dizer que o lado do SDK está travado em
[`contracts/diagnos-sdk-diagnos-vault.json`](../contracts/diagnos-sdk-diagnos-vault.json) e o cofre o repete no próprio
repositório (verificação do provider). "Vetores" são bytes feitos pelo código do próprio cofre e do app web
([`envelope/`](../apps/sdk/tests/vectors/envelope), [`node_object.json`](../apps/sdk/tests/vectors/node_object.json) e
os outros ao lado): o que o SDK grava é o que o app web abre, e vice-versa.

## Pacientes e exames

- Um paciente pertence a exatamente um security group, e a chave dele é embrulhada sob a chave desse grupo. A chave de
  um exame é embrulhada sob a do **paciente** dele, então exames sempre moram no grupo do paciente: `exams.create`
  aceita `security_group` só como conferência.
- Gravar é contexto → reserva → `PUT` assinado → commit. Toda versão é selada para o próprio lugar, então um corpo que
  o cofre movesse para outro paciente ou versão não abre.
- Toda gravação leva o resumo selado, então as listas abrem sem baixar nenhuma versão — `vault.patients.list()` os
  devolve já decifrados.
- A leitura segue a regra do app web: o rascunho do editor vence quando é mais novo que a última versão
  (`include_draft=False` lê só versões confirmadas).
- Arquivar e apagar são trocas de flag sem versão nova (`restore` desfaz um apagar).
- `expected_latest_version_id` faz o cofre recusar uma gravação se alguém salvou no meio-tempo; uma reserva que
  encontra a versão pendente de outro escritor é tentada de novo por pouco tempo, depois lançada como erro.
- Um exame publicado fica congelado. `exams.update(..., revision=True)` abre uma retificação de propósito.
- Quando um admin gira a chave de um grupo durante uma criação, o SDK lê o log de novo e tenta mais uma vez.

### Limites conhecidos

- **A trilha `file` do paciente** (o documento rico do editor web) não é exposta; o SDK lê e escreve a trilha
  estruturada `data`.
- **Documentos de identidade** (`identifiers[].value`, ex.: CPF) são selados pela rota de dado sensível do cofre, que a
  API externa não oferece. O SDK carrega os valores existentes intactos num ler-alterar-gravar e recusa um valor em
  texto claro.
- **Precisão de anonimização**: o app web trunca toda data na `time_precision` do workspace antes de cifrar. A API
  externa não expõe essa configuração; ponha em `DIAGNOS_TIME_PRECISION` o valor do workspace e o SDK aplica o mesmo
  corte.
- **Rascunhos** são lidos, nunca escritos: o que o SDK grava são versões confirmadas.
- **Modelos de laudo** não têm rota externa; só existem no app web.

## Arquivos e pastas

- Todo arquivo e toda pasta é um nó com chave própria, embrulhada sob a do dono: a do grupo, ou a do paciente quando é
  de um paciente ou de um exame dele. O nome e o tipo são selados sob essa chave.
- O objeto é uma sequência de segmentos de 5 MiB, cada um com chave própria. Um arquivo de até 5 MiB sobe num `PUT`
  assinado; um maior é multipart, um segmento por parte, com as partes assinadas em ondas de até 200 conforme o envio
  avança, e abortado em caso de falha para o cofre liberar os bytes reservados na hora.
- O próprio SDK abre o envio multipart, com uma credencial temporária que o cofre prende àquele objeto só. A chave de
  SSE-C faz parte dessa assinatura, e o cofre nunca a vê.
- Até 100 arquivos por reserva. Pastas: `create_folder`, e `parent_id` no envio e na lista.
- Ler só precisa do id do nó.

### Limites conhecidos

- **Arquivos de um exame são anexos privados.** O SDK não pede processamento de mídia, então miniaturas e versões leves
  do que ele sobe não são produzidas. No app web é uma pessoa que concede isso, exame por exame.
- **Um exame aceita arquivos PDF, DICOM, de imagem e de vídeo.** Outro tipo é recusado antes de ser cifrado; suba-o no
  paciente, sem `exam_id`.
- **Apagar, mover e renomear** ainda não têm rota externa.
- **Listar por paciente** ainda não tem filtro: liste por grupo, exame ou pasta.
- **Progresso do envio**: `upload_many` bloqueia por lote de 100; ainda não há callback de progresso por byte.
- **Nomes são caminhos**: o app web pode selar um caminho relativo como nome de um arquivo. A CLI e a API só usam o
  último segmento como nome local.
- **Fechar um envio multipart contra o armazenamento real** ainda não foi exercitado a partir deste repositório. O
  contrato trava as rotas do cofre e os vetores travam a assinatura, mas um cofre local não tem um endereço de R2 onde
  fechar o envio.

## Token e sessão

- **Conseguir um token.** O app web não emite tokens: ele mostra `diagnos connect --link '…'`, que criaria o token na sua
  máquina e pediria a aprovação de um admin. Esse comando ainda não está aqui, e nem pode estar: para pedir, ele precisa
  do workspace, dos termos do link e do log dos admins, e o cofre só responde isso a uma pessoa logada no app web.
  Enquanto o cofre não abrir essa rota a uma máquina sem conta, **não há um jeito público de conseguir um token
  `dgn_sk2_`**. O `diagnos login` guarda um que você já tenha.
- **Uma máquina clonada**: toda chave sai do gerador do sistema operacional. O cofre não manda entropia extra a contas
  de serviço, então uma máquina virtual restaurada de um snapshot precisa deixar o sistema se re-semear antes de gravar.

Acompanhe o andamento no [issue tracker](https://github.com/diagnos-tech/integration/issues).
