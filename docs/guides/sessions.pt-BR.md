
# Sessões

[English](sessions.md) · **Português (Brasil)**

Uma sessão é o que o [token de conta de serviço](authentication.pt-BR.md#abrindo-uma-sessão) abre no seu processo:
um id de sessão, as duas chaves que vêm com ela e a chave de todo security group concedido ao token — tudo em memória
travada, válido até o `expires_at` do cofre. Esta página é sobre a vida dela: quando começa e como termina.

## O ciclo de vida

```mermaid
stateDiagram-v2
    [*] --> Travada: Diagnos()
    Travada --> Desbloqueada: unlock() — aberta com o token
    Desbloqueada --> Desbloqueada: requisições assinadas
    Desbloqueada --> Expirada: 60 s antes de expires_at
    Expirada --> Desbloqueada: o próximo acesso a um recurso abre outra
    Desbloqueada --> Travada: lock()
```

- **`Diagnos()`** só acha e lê o token. Não faz requisição ao cofre.
- **`unlock()`** abre uma sessão com poucas requisições assinadas e nenhuma pessoa envolvida. É idempotente, e você
  raramente o chama: `with Diagnos() as vault:` desbloqueia na entrada, e o primeiro toque em `vault.patients`,
  `vault.exams` ou `vault.drives` desbloqueia de forma preguiçosa.
- **Desbloquear endurece o processo** antes — core dumps desligados, anexar um debugger negado — porque este é o
  momento em que ele começa a guardar chaves clínicas. [O enclave](../../apps/sdk/native/README.pt-BR.md) lista
  exatamente o que isso faz.

```python
from diagnos import Diagnos

vault = Diagnos()
print(vault.security_groups)  # [] — nada desbloqueado ainda
vault.patients.list()  # desbloqueia no primeiro uso
print(vault.security_groups)  # os grupos concedidos
```

## Fechar não é travar

Sair de um bloco `with` — ou chamar `close()` — fecha as conexões HTTP e nada mais. A sessão continua válida no cofre
até expirar. Encerrá-la é um ato à parte, explícito:

```python
from diagnos import Diagnos

with Diagnos() as vault:
    vault.patients.list()
    vault.lock()  # encerra a sessão no cofre e zera toda chave neste processo
```

`lock()` é best-effort em relação ao cofre — um erro de rede ou uma sessão já expirada não o impedem — e
incondicional localmente: toda chave é zerada tenha o cofre respondido ou não.

## Expiração

O cofre define o `expires_at` quando abre a sessão. O SDK considera uma sessão encerrada **60 segundos antes**, para
nenhuma requisição começar a assinar com uma sessão que poderia expirar no meio do caminho. O que acontece depois
depende de como você chega ao cofre:

| Você chama | Com uma sessão expirada ou perdida |
|---|---|
| `vault.patients` / `vault.exams` / `vault.drives` | abre uma sessão nova com o token |
| `unlock()` | o mesmo |
| qualquer chamada que o cofre responde com `SessionNotFound` (ele reiniciou, ou perdeu a sessão) | o SDK abre uma sessão nova e repete a chamada uma vez |
| uma requisição assinada sem sessão viva nenhuma | `SessionExpiredError` |

Nada disso precisa de uma pessoa: um processo de longa duração só abre uma sessão nova.

## Um processo, uma sessão

Uma sessão nunca é gravada em disco e nunca é compartilhada entre processos:

- **Todo processo abre a própria sessão.** Dois workers são duas sessões, do mesmo token. Cada comando da CLI abre a
  própria também.
- **Threads compartilham um `Diagnos`.** Desbloqueie-o uma vez antes de entregá-lo às threads — a API REST faz
  exatamente isso na subida — para duas threads nunca disputarem a abertura de uma sessão.
- **Um filho de `fork()` começa vazio.** As páginas de chave são zeradas num filho de fork, e usar uma lança erro.
  Com `gunicorn`, `multiprocessing` ou Celery em prefork, construa o `Diagnos` dentro de cada worker, depois do fork.

## Reinícios

Um reinício não precisa de nada salvo: o processo lê o token de novo e abre uma sessão nova. Chaves de sessão e de
grupo só vivem na memória do processo que as abriu, então revogar o token corta o acesso dele na próxima requisição e
não deixa cópia para trás.

O que um servidor precisa é de um lugar seguro para o próprio token. O [OpenBao](https://openbao.org/) é esse lugar: o
processo ganha leitura de um path só, e ninguém precisa digitar nada num reinício. A
[Configuração](configuration.pt-BR.md#openbao) tem as variáveis, e os
[manifestos de deploy](../../apps/api/deploy/README.pt-BR.md) já o trazem pronto, com a política que deixa o processo
ler o token e nada mais.

### Escolhendo

| Você roda | Use |
|---|---|
| um script no seu notebook | `diagnos login` uma vez: o token no chaveiro do sistema, uma sessão por execução |
| a CLI no seu terminal | o mesmo; cada comando abre a própria sessão, sem prompt |
| CI, ou um container efêmero | `DIAGNOS_TOKEN` a partir do cofre de segredos |
| a CLI pelo cron, um worker ou pod de longa duração | o token no OpenBao, lido com um token que só o lê; uma conta de serviço por réplica |
| a API REST | OpenBao — os [manifestos de deploy](../../apps/api/deploy/README.pt-BR.md) o trazem, com auto-unseal por KMS para o próprio OpenBao |
