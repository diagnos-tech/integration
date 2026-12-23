
# Conceitos

[English](concepts.md) · **Português (Brasil)**

O modelo por trás de toda chamada, numa página. Todo guia depois deste supõe que estas palavras significam
exatamente o que significam aqui.

## As peças

```mermaid
flowchart LR
    subgraph yours["Sua infraestrutura"]
        P["Seu processo<br/>SDK · CLI · API do diagnos"]
    end
    subgraph diagnos["diagnos"]
        V["api.diagnos.health<br/>índice, chaves (embrulhadas), URLs assinadas"]
        W["app web do diagnos"]
    end
    R2[("Armazenamento de objetos<br/>só ciphertext")]
    A(["Admin do workspace"])

    P -- "requisições assinadas" --> V
    P -- "PUT / GET pré-assinados" --> R2
    A --> W
    W -- "cria tokens de service account" --> V
```

O seu processo cifra e decifra. O cofre guarda um **índice** (quem é dono do quê, quais versões existem, chaves
embrulhadas sob outras chaves) e entrega URLs assinadas de vida curta; os bytes em si vão direto entre o seu processo
e o armazenamento de objetos, já selados. O app web é onde as pessoas trabalham — e onde um admin cria o token do seu
processo.

## Workspace e service account

Um **workspace** é o espaço de uma organização no diagnos: as pessoas, os pacientes, os arquivos. Uma **service
account** é um membro não humano de um workspace, aprovado por um admin para uma integração. O **token** dela
(`dgn_sk2_…`) é ao mesmo tempo como o seu processo diz *qual* service account ele é e a chave que abre para ele as
chaves do cofre. [Autenticação](authentication.pt-BR.md) cobre o token por inteiro.

## Token e sessão

Quando um admin aprova uma conta de serviço, o navegador dele sela as chaves dos security groups escolhidos para as
chaves públicas do token. Cada processo então abre uma **sessão** com uma requisição assinada pelo token — Ed25519 e ML-DSA-65 juntos —,
recebe as chaves que assinam as requisições dele e busca aquelas chaves de grupo seladas, que só o token abre. Ninguém
aprova nada nesse momento: a decisão do admin foi tomada antes. Uma sessão pertence ao processo que a abriu, vive só na
memória dele e expira; [Sessões](sessions.pt-BR.md) cobre o ciclo de vida dela.

## Security groups e chaves

Um **security group** é a unidade de acesso dentro de um workspace — em geral uma equipe ou um departamento
(`sg_oncology`). Cada grupo tem uma **chave de grupo** de 32 bytes. Uma sessão entrega ao seu processo as chaves dos
grupos concedidos ao token, e nada mais: os dados de qualquer outro grupo continuam ilegíveis para ele, mesmo que o
cofre liste o metadado deles sem problema.

As chaves se aninham, para cada uma abrir só o que está abaixo dela:

```mermaid
flowchart TD
    G["Chave do grupo<br/>uma por security group"] -->|embrulha| P["Chave do paciente<br/>uma por paciente"]
    P -->|embrulha| E["Chave do exame<br/>uma por exame"]
    P -->|embrulha| F["Chave do arquivo<br/>arquivo do paciente ou de um exame"]
    G -->|embrulha| N["Chave do arquivo<br/>arquivo do grupo"]
    P -->|sela| R["Ficha e resumo<br/>nomes, tags"]
    E -->|sela| X["Laudo e resumo<br/>título, modalidade, data"]
    F -->|sela| B["Nome e conteúdo"]
```

As chaves embrulhadas ficam no cofre ao lado dos dados que protegem, então quem tem a chave do grupo — o app web, ou o
seu processo com o token dele — consegue abri-las, e mais ninguém. Todo cifrado também fica preso ao próprio lugar: um
levado para outro paciente, versão ou grupo não abre. As derivações exatas estão no
[PROTOCOL.pt-BR.md](../PROTOCOL.pt-BR.md#7-o-envelope-de-dado).

**Quem diz que chave um grupo tem?** Não é o cofre. Os admins do workspace assinam um log das chaves em uso, e o SDK o
confere antes de confiar em qualquer uma — veja [Abrindo uma sessão](authentication.pt-BR.md#abrindo-uma-sessão).
Quando alguém sai de uma equipe, um admin gira a chave do grupo; o SDK acompanha sozinho, e os registros antigos
continuam legíveis.

> [!IMPORTANT]
> Um paciente pertence a **exatamente um** security group, e os exames dele moram no mesmo. Compartilhar um paciente
> com outra equipe é copiá-lo para o grupo dela, nunca compartilhar a chave.

## Documentos: pacientes e exames

Pacientes e exames são **documentos versionados**. O SDK modela o conteúdo deles como registros — `PatientRecord` e
`ExamRecord` — e toda gravação sela um registro completo como uma versão nova.

### Versões

Uma mudança é sempre uma versão nova e completa; não existe atualização parcial. Versões nunca são reescritas nem
removidas, então o histórico de um documento é a lista de versões dele (`index.versions`). Uma versão por vez pode
estar *pendente* (reservada mas não confirmada) por documento; o SDK reserva, sobe e confirma numa chamada só.

### Rascunhos

O editor web salva sozinho uma **cabeça de rascunho** ao lado das versões — sobrescrita no lugar, nunca uma versão.
Quando o rascunho é mais novo que a versão corrente, ele *é* o conteúdo mais novo, e `get()` o devolve (`from_draft`
é `True`). O SDK lê rascunhos; nunca os grava.

### O resumo selado

Toda gravação também sela um **resumo** curto do registro sob a chave do registro — os nomes, o id externo, a data de
nascimento e as tags de um paciente; o título, a modalidade e a data de um exame. As listas abrem esses resumos sem
baixar nenhuma versão, e é isso que torna `vault.patients.list()` barato. Documentos de identidade nunca entram num
resumo.

### Metadado em claro e flags

Alguns campos de propósito **não** são cifrados, porque o próprio cofre precisa lê-los para rotear e autorizar:

| Campo | Em | Por que fica em claro |
|---|---|---|
| `security_group_id` | todo documento e arquivo | o controle de acesso é decidido por grupo |
| `patient_id` | exames | o cofre liga um exame ao paciente sem abrir nenhum dos dois |
| `assigned_specialist_ids` | pacientes (opcional) | o cofre filtra pelo especialista atribuído |
| `report.status` | exames, quando definido | `draft` ou `published`, um estado de fluxo de trabalho |
| `is_archived`, `is_deleted` | todo documento | flags, ligadas sem versão nova |

Arquivar e apagar são flags, não versões. **Apagar nunca é apagar de verdade**: manda o documento para a lixeira,
`restore` o traz de volta, e o histórico cifrado fica. A lista completa do que o cofre consegue observar está no
[modelo de segurança](security.pt-BR.md#o-que-o-cofre-vê).

## Arquivos e pastas: nós

Todo arquivo — DICOM, imagem, vídeo, PDF — e toda pasta é um **nó**. Um nó pertence a um security group, pode ser
de um paciente ou de um exame dele (`patient_id`, `exam_id`) e pode morar numa pasta (`parent_id`). Cada arquivo ganha a
própria chave, e o nome e o tipo dele também são selados; ler um só precisa do `node_id`. Nós não são versionados: um upload é um nó novo.

Um arquivo fica `pending` desde a reserva até os bytes chegarem ao armazenamento e o upload ser confirmado, e então
`ready`. As listas mostram nós prontos, a menos que se peça os pendentes.

## Listas e cursores

Toda lista é **paginada por cursor**. `list()` devolve uma `Page` — os `items` e um `next_cursor` que é `None` na
última página — e `iter_all()` segue os cursores por você:

```python
from diagnos import Diagnos

with Diagnos() as vault:
    page = vault.patients.list(limit=50)
    while True:
        for row in page:  # iterar uma Page itera os items dela
            print(row.id)
        if page.next_cursor is None:
            break
        page = vault.patients.list(limit=50, cursor=page.next_cursor)

    total = sum(1 for _ in vault.patients.iter_all())  # o mesmo percurso, feito por você
```

Uma página tem no máximo 200 items. A CLI imprime o cursor embaixo de cada página, e a API REST o devolve como
`next_cursor`.
