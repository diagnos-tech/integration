# 🇺🇸 Policy `diagnos-sdk`: the *only* thing the diagnos-api process's
# OpenBao token may do. Whoever can read this one path has the diagnos
# token, and with it everything the API can decrypt — so this policy is the
# enforcement of that boundary, not a formality. Session keys and group keys
# are never stored: they live only in the API's memory.
# 🇧🇷 Política `diagnos-sdk`: a *única* coisa que o token de OpenBao do
# processo diagnos-api pode fazer. Quem consegue ler este único path tem o
# token do diagnos, e com ele tudo o que a API decifra — então esta política
# é a aplicação prática dessa fronteira, não uma formalidade. Chaves de
# sessão e de grupo nunca são guardadas: só vivem na memória da API.

# 🇺🇸 The diagnos service account token itself, which `diagnos login --store
# openbao` (the `login` service, with the writer token of
# `token-writer-policy.hcl`) stored: the API reads it at startup
# (`diagnos.Settings.from_env`, OpenBao after `DIAGNOS_TOKEN`). `read` only —
# no `create`/`update`/`delete`, so a compromised API cannot replace the
# token with another account's or erase it.
# 🇧🇷 O token da conta de serviço do diagnos em si, que o `diagnos login
# --store openbao` (o serviço `login`, com o token de escrita de
# `token-writer-policy.hcl`) guardou: a API o lê na subida
# (`diagnos.Settings.from_env`, o OpenBao depois do `DIAGNOS_TOKEN`). Só
# `read` — sem `create`/`update`/`delete`, então uma API comprometida não
# consegue trocar o token pelo de outra conta nem apagá-lo.
path "secret/data/diagnos/token" {
  capabilities = ["read"]
}
