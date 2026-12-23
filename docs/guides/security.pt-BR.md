# Modelo de segurança

[English](security.md) · **Português (Brasil)**

O que o diagnos protege, de quem, e onde a proteção termina. A versão curta: conteúdo clínico é cifrado e decifrado
só em processos que você roda, o cofre guarda ciphertext e o metadado de que precisa para rotear e autorizar, e toda
chave que o seu processo guarda vive em memória travada que nunca vira um objeto Python. Para reportar uma
vulnerabilidade, siga o [SECURITY.pt-BR.md](../../SECURITY.pt-BR.md) — nunca uma issue pública.

## Fronteiras de confiança

```mermaid
flowchart LR
    subgraph trusted["Confiável: você roda"]
        P["Seu processo<br/>SDK · CLI · API<br/>chaves em memória travada"]
        B[("OpenBao<br/>o token, num servidor")]
    end
    subgraph honest["Vê metadado, nunca conteúdo"]
        V["api.diagnos.health"]
    end
    subgraph blind["Vê só ciphertext"]
        R2[("Armazenamento de objetos")]
    end
    W["app web do diagnos<br/>nos navegadores da sua equipe"]

    P <-- "requisições assinadas: ids, tamanhos, metadado em claro" --> V
    P <-- "bytes selados por URLs pré-assinadas" --> R2
    B -. "o token, na subida" .-> P
    W <-- "o mesmo protocolo" --> V
```

O seu processo e o app web são os únicos lugares em que existe texto claro. O cofre é confiável para rotear,
autorizar, cobrar e guardar histórico — não para ler. O armazenamento de objetos é confiável para nada além de
disponibilidade.

## O que o cofre vê

| O cofre vê | O cofre nunca vê |
|---|---|
| a service account e a chave por trás de cada requisição | o conteúdo de nenhum registro — nomes, datas de nascimento, endereços, notas, laudos |
| ids de documento, o security group, o tipo de recurso, ids de versão, tamanhos, horários e quem criou cada uma | os resumos selados — nomes, tags, ids externos, títulos e modalidades de exame |
| metadado em claro: o `patient_id` de um exame, os especialistas atribuídos a um paciente, se um laudo está publicado, as flags de arquivado e apagado | nomes, tipos e conteúdo de arquivo |
| ids de nó de arquivo, o grupo, paciente, exame e pasta, tamanhos, status e horários, e se o arquivo de um exame é PDF, DICOM ou imagem | chaves de grupo, de paciente, de exame, de arquivo, a semente do token, e as chaves privadas do seu processo |
| chaves embrulhadas que ele não consegue desembrulhar, e quais ids você lê e grava, quando | nada do que o seu processo decifra |

Duas nuances importam. **Documentos de identidade** (`identifiers`, como um CPF) são selados pela rota de dado
sensível do próprio cofre, então o cofre *consegue* abri-los — cada abertura é auditada, e o SDK nunca grava um novo.
**Chaves de sessão** são compartilhadas com o cofre por desenho: assinam requisições; nunca cifram dado.

O armazenamento de objetos recebe, por objeto, uma chave de cifragem do lado do servidor derivada da chave do próprio
registro ou arquivo (SSE-C) — uma segunda camada que o app web também usa. É defesa em profundidade, não a proteção: por baixo
dela os bytes já estão cifrados ponta a ponta.

## O que o seu processo protege

- **Chaves nunca viram objetos Python.** A semente do token e as chaves derivadas dela, as chaves de sessão e as
  chaves de grupo, de paciente, de exame e de arquivo vivem num enclave Rust: travadas na RAM (nunca vão para o swap), cercadas por guard pages, fora de core dumps,
  zeradas num filho de `fork()` e zeradas no instante em que são descartadas. Assinar, selar e abrir acontecem todos
  lá dentro. [O enclave](../../apps/sdk/native/README.pt-BR.md) lista todo mecanismo.
- **O processo se endurece no unlock**: core dumps desligados e attach de debugger negado, no instante em que começa
  a guardar chaves clínicas.
- **O token é clássico e pós-quântico juntos.** Ele assina com Ed25519 *e* ML-DSA-65, e o cofre só aceita uma
  requisição quando as duas verificam; as chaves chegam ao processo seladas para X25519 *e* ML-KEM-768, e um selo só
  abre com os dois segredos. Quebrar um algoritmo — um defeito achado amanhã, ou um computador quântico um dia — não
  basta, e uma gravação do tráfego de hoje continua segura contra um adversário quântico no futuro.
- **Toda requisição é assinada** pelo token sobre o método, o host, o path, a query e o corpo, com um horário e um
  nonce de uso único, e de novo pela sessão. Ela não pode ser alterada, repetida nem levada a outro host: o que um
  servidor que se passa pelo cofre captura não vale nada no cofre.
- **O cofre não consegue infiltrar uma chave.** As chaves de cada grupo são nomeadas num log que os admins do seu
  workspace assinam, e o SDK o confere a partir da impressão digital do workspace dentro do token. Uma chave que o log
  não nomeia, um log mais velho, ou um assinado por quem não é admin lança `TrustError` antes de qualquer coisa ser
  aberta ou gravada.
- **Um cifrado só abre no próprio lugar.** Cada um fica preso ao workspace, paciente, versão ou arquivo dele: levado
  para qualquer outro, não abre.
- **Todo ciphertext é autenticado.** Uma chave errada e um byte adulterado lançam o mesmo `CryptoError`, de propósito:
  distingui-los daria um oráculo a quem estiver sondando.
- **Nada sensível é impresso.** Todo `repr` de token, objeto de configuração, chave ou cliente é redigido, um token se
  recusa a ser serializado com pickle, nenhum erro carrega o texto dele, e a API REST nunca loga um corpo de requisição
  ou um nome de arquivo.
- **O token nunca é gravado num arquivo de texto.** O `diagnos login` o guarda num chaveiro do sistema que cifra em
  repouso, ou no OpenBao, e recusa quando não há nenhum dos dois.
- **A aleatoriedade vem do sistema operacional**, sorteada dentro do enclave. Nada que o cofre responda consegue
  enfraquecê-la.

## Contra o que não protege

- **Root, ou `CAP_SYS_PTRACE`, no host.** Acesso no nível do kernel lê qualquer página; o enclave estreita a superfície
  de ataque até isso, não é um enclave de hardware.
- **Código rodando dentro do mesmo processo.** Uma dependência maliciosa divide o espaço de endereçamento. O que ela
  não consegue é achar uma chave percorrendo o heap do Python.
- **O que você faz com o texto claro.** Registros e bytes de arquivo decifrados são devolvidos ao seu código; logá-los,
  gravá-los em disco ou mandá-los a outro lugar está fora do alcance do SDK. (Subir um stream que não é path nem
  `bytes` o copia antes para um arquivo temporário — veja [Arquivos](files.pt-BR.md#subir).)
- **Um token roubado.** Quem tem o token tem o acesso que ele dá, como uma chave privada: ninguém aprova uma sessão.
  Guarde-o no chaveiro ou no OpenBao, dê a ele os menos grupos que funcionam, e revogue-o no app web no instante em
  que ele pode ter vazado — a próxima requisição com ele falha.
- **Metadado e padrões de acesso.** O cofre vê o que a coluna da esquerda acima lista, inclusive quais documentos você
  toca e quando.
- **As primitivas mais fracas do Windows.** Só memória travada e zerar ao descartar: sem guard pages, sem semântica de
  fork, sem exclusão de dump. O `memory_status()` diz isso na própria máquina.

## Escolhas que mudam o modelo

| Escolha | O que muda |
|---|---|
| o token no `DIAGNOS_TOKEN` | o que consegue ler o ambiente do processo (`/proc/<pid>/environ`, `docker inspect`) consegue ler o token — serve para CI e containers efêmeros; prefira o chaveiro ou o OpenBao |
| [o token no OpenBao](configuration.pt-BR.md#openbao) | quem consegue ler aquele path tem o token: restrinja o token do próprio OpenBao a ele, e a nada mais amplo |
| `DIAGNOS_MEMORY_LOCK=best-effort` (o padrão) | se o SO recusa travar memória, chaves podem ir para o swap; você recebe um `MemoryLockWarning` — `require` se recusa a rodar |
| `DIAGNOS_HARDEN_PROCESS=0` | core dumps e debuggers conseguem ler chaves do processo |
| rodar a API REST | texto claro atravessa a sua rede entre quem chama e a API, dentro do TLS mútuo — veja abaixo |

## A fronteira da API REST

O `diagnos-api` mantém uma sessão e a serve a todo chamador com um certificado de cliente válido, então **a CA de
clientes é o controle de acesso**: qualquer sistema com um certificado que ela assinou lê tudo que o token da API
lê. Emita um certificado por sistema chamador, restrinja nomes com `DIAGNOS_API_ALLOWED_CLIENT_CN`, mantenha a chave
privada da CA offline, e trate o processo da API como parte da zona confiável acima. As listas são anônimas a menos
que quem chama peça `?summary=true`. O [guia da API REST](api.pt-BR.md#por-que-tls-mútuo) explica por que nada além de
TLS mútuo é aceito.
