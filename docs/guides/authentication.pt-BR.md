
# Autenticação

[English](authentication.md) · **Português (Brasil)**

Um processo do diagnos precisa de uma coisa antes de ler um único registro: um **token de conta de serviço**. O token
é ao mesmo tempo a identidade — qual conta de serviço, qual workspace — e a chave que abre as chaves do cofre para os
grupos que o token recebeu. Não há etapa de pareamento nem código de aprovação: um processo que tem o token assina uma
requisição, e a sessão está aberta.

## O token de conta de serviço

O token nasce na máquina que vai usá-lo — nunca num navegador, nunca no cofre. Essa máquina sorteia 32 bytes aleatórios
(a *semente*), deriva deles as chaves públicas do token e pede uma conta de serviço com o link do workspace, mandando só
as chaves públicas. Um admin do workspace vê o pedido no app web, compara o código dele e o aprova, escolhendo as
permissões e os security groups; o navegador do admin então sela as chaves desses grupos para as chaves públicas do
token. O token leva também a impressão digital do seu workspace, para o SDK distinguir as chaves que os seus admins
assinaram de qualquer outra. Ele é uma linha de cerca de 145 caracteres:

```text
dgn_sk2_<key id, semente, impressão digital do workspace, workspace e um checksum, em base64url>
```

> [!IMPORTANT]
> O comando que faz o pedido, `diagnos connect --link '…'`, **não está nesta versão**: o app web já o mostra em
> *Configurações → Contas de serviço*, mas o cofre ainda não consegue resolver um link para uma máquina sem conta.
> O [COMPATIBILITY.pt-BR.md](../COMPATIBILITY.pt-BR.md#token-e-sessão) acompanha isso. Tudo abaixo funciona com um token
> que você já tenha.

O prefixo `dgn_sk2_` o torna reconhecível por scanners de segredo (gitleaks, secret scanning do GitHub) e pela CLI. Os
últimos quatro bytes são um CRC-32: um token cortado ou colado errado é pego **antes de qualquer chamada de rede**, com
uma mensagem que diz exatamente isso. O SDK move a semente para o enclave em Rust no momento em que lê a linha; tudo o
que o token faz é derivado da semente ali, e nem a semente nem nenhuma chave privada sai de lá.

| Exposto como | Significado |
|---|---|
| `vault.workspace_id` | o workspace para o qual toda URL é montada |
| `vault.identity` | `svc_<hex>@<workspace_id>.diagnos.health` |
| `vault.key_id` | `svc_<hex>` — a chave que um admin gira ou revoga |
| `vault.token_source` | de onde o token foi lido — `DIAGNOS_TOKEN`, `keyring`, `OpenBao …` |

```python
from diagnos import Diagnos

vault = Diagnos()  # acha o token e confere o CRC; nada toca a rede ainda
print(vault.workspace_id, vault.key_id, vault.token_source)
print(repr(vault))  # só a identidade — o token nunca aparece
```

> [!WARNING]
> Quem tem o token tem o acesso que ele dá, como uma chave privada: ele abre os grupos que recebeu, sem ninguém para
> aprovar. Por isso a CLI o guarda no chaveiro do sistema ou no OpenBao e nunca num arquivo de
> texto, uma revogação vale na próxima requisição, e o escopo dele deve ser o menor que funciona. O SDK nunca o
> registra em log: `repr` e `str` mostram só a identidade, um token se recusa a ser serializado com pickle, e um erro
> nunca carrega o texto dele.

## Por que duas assinaturas — clássica e pós-quântica

Toda requisição é assinada duas vezes, e o cofre só a aceita quando **as duas** assinaturas são válidas: uma com
Ed25519, o algoritmo clássico em uso há anos, e outra com ML-DSA-65 (FIPS 204), um algoritmo pós-quântico. As chaves do
cofre são seladas do mesmo jeito, para X25519 e ML-KEM-768 (FIPS 203) juntos, e um selo só abre com os dois segredos.

O motivo é simples: os algoritmos clássicos são bem testados, mas um computador quântico grande o bastante os
quebraria; os pós-quânticos resistem a esse computador, mas são novos. Usar os dois significa que um atacante precisa
quebrar **os dois** — um defeito achado em um deles, ou um computador quântico no futuro, não basta. Um dado gravado
hoje continua protegido amanhã. O custo é uma assinatura maior (3.373 bytes por requisição), que você nunca manipula.

A assinatura segue o [HTTP Message Signatures, RFC 9421](https://www.rfc-editor.org/rfc/rfc9421): não existe segredo
bearer para roubar do tráfego, e cada requisição leva um horário e um nonce novos, então uma requisição copiada é
recusada. A
assinatura cobre também o **host** para o qual a requisição foi mandada: se um `DIAGNOS_VAULT_URL` errado ou um nome
sequestrado levar o seu processo a outro servidor, nada do que ele capturar vale no cofre. Um proxy entre você e o cofre
precisa manter o header `Host` original.

## Onde o token mora

O SDK procura nesta ordem, e o primeiro encontrado vence:

| Onde | Quando |
|---|---|
| `Diagnos(token=…)` / `--token` | um processo que fala como duas contas de serviço |
| `DIAGNOS_TOKEN` no ambiente | CI e containers efêmeros, onde um segredo chega como variável |
| o chaveiro do sistema | uma estação de trabalho: o `diagnos login` o guarda ali — Keychain do macOS, Credential Locker do Windows, Secret Service ou KWallet |
| OpenBao, `secret/diagnos/token` | um servidor: o `diagnos login --store openbao` o guarda ali, e o `diagnos-api` o lê na subida |

**Recomendado:** o chaveiro numa estação de trabalho e o OpenBao num servidor. O `diagnos login` escolhe o primeiro
lugar seguro: o chaveiro do sistema quando há um que cifra em repouso (um backend de chaveiro em texto puro ou "null"
não conta), senão o OpenBao quando o `OPENBAO_ADDR` está configurado, senão recusa e explica as duas opções. Ele
**nunca** grava o token num arquivo de texto. O `DIAGNOS_TOKEN` fica para CI e containers de vida curta; quando a CLI
percebe que o token veio do ambiente num terminal interativo, ela avisa uma vez.

O mesmo está disponível em Python, para um instalador ou um script de provisionamento:

```python no-run
from diagnos import Settings, forget_token, save_token

where = save_token(token_text, settings=Settings.without_token())  # "keyring (…)" ou "OpenBao …"
removed = forget_token(settings=Settings.without_token())  # de onde foi removido
```

`Diagnos(settings=Settings(token=…))` o recebe sem ambiente nenhum — veja [Configuração](configuration.pt-BR.md).

## Abrindo uma sessão

```mermaid
sequenceDiagram
    autonumber
    participant P as Seu processo (SDK)
    participant V as api.diagnos.health

    P->>P: deriva as chaves da semente, dentro do enclave
    P->>V: POST /workspaces/{ws}/session, assinado com Ed25519 + ML-DSA-65
    V->>V: as duas assinaturas valem? chave não revogada?
    V-->>P: chaves de sessão, seladas para X25519 + ML-KEM-768
    P->>V: GET /workspaces/{ws}/member-keys
    V-->>P: o log assinado do workspace + as chaves de grupo seladas para este token
    Note over P: confere o log a partir da impressão digital do token, abre os selos no enclave → destravado
```

1. O SDK deriva os quatro pares de chaves do token a partir da semente (HKDF-SHA-256): Ed25519 e ML-DSA-65 para
   assinar, X25519 e ML-KEM-768 para abrir selos.
2. Ele manda um `POST …/session` assinado, sem corpo. O cofre confere as duas assinaturas e se a chave ainda vale.
3. A resposta traz as chaves de sessão, seladas para as chaves públicas do token. O enclave as abre; nada é gravado em
   disco.
4. Ele pede as chaves de grupo. Elas vêm seladas pelo navegador de um admin, ao lado de um **log que os seus admins
   assinam**: quem é admin, que chave cada grupo usa, quem recebe chave. O SDK confere toda assinatura desse log, a
   partir da impressão digital do workspace dentro do token, e só aceita uma chave de grupo se ela for a que o log
   nomeia. Se o cofre algum dia entregasse uma chave feita por ele, o SDK lançaria `TrustError` e não abriria nada.

Você raramente faz isso à mão: o primeiro toque em `vault.patients`, `vault.exams` ou `vault.drives` abre a sessão, e
`with Diagnos() as vault:` a abre na entrada. Se o cofre perde a sessão (um reinício, uma expiração), o SDK abre outra
e repete a chamada uma vez — sem pessoa, sem prompt. O `whoami()` abre uma sessão e informa o que ela recebeu:

```python
with Diagnos() as vault:
    me = vault.whoami()
    print(me.identity, me.security_groups, me.session_expires_at)
```

## Quais grupos um processo recebe

O admin decide: só as chaves dos grupos concedidos ao token são seladas para ele, e `vault.security_groups` os lista
depois que a sessão abre. Tocar dados de qualquer outro grupo lança `GroupKeyUnavailable` — uma lacuna de permissão,
não uma falha de criptografia — e linhas de listagem desses grupos voltam com `summary=None` em vez de derrubar a
página:

```python
from diagnos import Diagnos, GroupKeyUnavailable

with Diagnos() as vault:
    print("concedidos:", vault.security_groups)
    try:
        vault.patients.create({"legal_name": "Maria Silva", "display_name": "Maria"}, security_group="sg_cardiology")
    except GroupKeyUnavailable as error:
        print("não concedido:", error)
```

A correção é do lado do admin. Quando a mensagem diz que a chave ainda não foi entregue, basta um admin entregá-la, e a
próxima sessão já a tem. Um acesso que o token nunca recebeu é um pedido novo, de um token novo.

## Girando e revogando

- **Gire** com um pedido novo que substitui a chave antiga: depois de aprovado, as duas valem até a antiga ser revogada,
  então não há janela sem acesso. Guarde o token novo (`diagnos login` de novo, ou atualize o segredo), reinicie, e
  então revogue a chave antiga.
- **Revogue** no app web. A próxima requisição assinada com essa chave falha com `CredentialRevokedError`, e uma
  sessão que ela abriu cai no próximo uso (veja [Erros](errors.pt-BR.md#falhas-de-credencial)). Os selos de uma chave
  revogada são apagados.

## Boas práticas

- **Uma conta de serviço por integração**, e uma por réplica se ela roda como vários processos: um admin consegue
  então revogar exatamente uma delas.
- **Os menos grupos que funcionam.** Um token decifra tudo nos grupos que tem.
- **O chaveiro numa estação de trabalho, o OpenBao num servidor**, o `DIAGNOS_TOKEN` só para CI e containers
  efêmeros, direto de um cofre de segredos. Nunca num repositório, num arquivo `.env` ou numa linha de log.
- **Gire com sobreposição.** Consiga a aprovação do token novo, faça o deploy, e então revogue a chave antiga.
