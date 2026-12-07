# Senha provisória da conta administradora (admin@gestorxui.local)

## Como funciona

A conta administradora inicial (`admin@gestorxui.local`) é criada por migração
(`pocketbase/migrations/0006_seed_admin_account.js`) e a senha **nunca** fica no
código nem em log: vem do secret `ADMIN_SEED_PASSWORD` do backend, lido com
`$os.getenv('ADMIN_SEED_PASSWORD')` e gravado como hash bcrypt padrão do
PocketBase.

## Como o dono define a senha provisória

1. No painel do Skip Cloud, abra **Configurações → Segredos (env vars)**.
2. Crie/atualize o segredo `ADMIN_SEED_PASSWORD` com a senha desejada
   (mínimo de 8 caracteres).
3. Reaplique as migrações do projeto (deploy / `apply_migrations`). A migração
   0006 é idempotente: se a conta ainda não existir, ela é criada com a senha
   do segredo; se já existir, **nada é alterado** (a senha atual do dono é
   preservada).

## Como o dono recupera/troca a senha

- A senha **não pode ser recuperada** — só é definida no momento da criação da
  conta pelo segredo.
- Para trocar a senha de uma conta que já existe:
  - **Recomendado:** logar no painel com a senha atual e trocar em
    **Configurações → Meu perfil**, ou
  - Se a senha foi perdida: usar o painel de superusuário do PocketBase
    (Dashboard do Skip Cloud → coleção `users`) para redefinir manualmente —
    **nunca** criar migração que sobrescreva senha (destruiria a senha que o
    dono definiu).
- Nunca colocar a senha em código, commit, log ou arquivo `.env`.

## Por que este fluxo é seguro

- Nenhum valor de senha trafega em texto plano pelo repositório.
- O segredo é lido apenas no servidor (backend), nunca no navegador.
- Migrações são idempotentes e aditivas: nunca apagam nem sobrescrevem dados.
- A conta só é criada uma vez; trocas posteriores não passam por migração.
