// Migração 0006 — Gestor XUI v0.0.10: garantição da conta admin@gestorxui.local.
//
// Por que existe: a migração 0004 (v0.0.9) criava a conta SÓ se o secret
// ADMIN_SEED_PASSWORD já estivesse definido — e ele não estava no backend
// quando ela rodou. Resultado: coleção users vazia, login impossível e a rota
// "/" presa no PrivateRoute (sem sessão salva o app vai para /login, mas o
// usuário não tinha conta nenhuma para entrar).
//
// Esta migração é IDEMPOTENTE e ADITIVA — nunca apaga nem sobrescreve dados:
//   - se a conta ainda não existe: cria com a senha do secret $os.getenv;
//   - se existe: NADA é alterado (senha, nome e papel de quem já usa o painel
//     permanecem intocados). Redefinição propositada de senha é feita pelo
//     dono no painel do Skip Cloud (ver docs/SENHA-PROVISORIA.md), nunca em
//     migração — migração que troca senha apagaria a alteração do dono.
// Se o secret não estiver definido, a migração loga e NÃO falha: a conta pode
// ser criada numa execução futura, redefinindo o secret e reaplicando.
migrate(
  (app) => {
    const ADMIN_EMAIL = 'admin@gestorxui.local'
    const TENANT_ID = 'gestorxui'

    // Empresa (tenant) própria da conta — idempotente pelo índice único tenant_id.
    let tenant = null
    try {
      tenant = app.findFirstRecordByFilter('tenants', "tenant_id='" + TENANT_ID + "'")
    } catch (_) {
      tenant = null
    }
    if (!tenant) {
      const tenants = app.findCollectionByNameOrId('tenants')
      tenant = new Record(tenants)
      tenant.set('tenant_id', TENANT_ID)
      tenant.set('name', 'Gestor XUI')
      tenant.set('owner_name', 'Administração')
      tenant.set('owner_email', ADMIN_EMAIL)
      tenant.set('active', true)
      app.save(tenant)
      console.log('Migração 0006: tenant ' + TENANT_ID + ' criado.')
    }

    // Conta admin — só cria se o e-mail ainda não existir.
    let existing = null
    try {
      existing = app.findAuthRecordByEmail('_pb_users_auth_', ADMIN_EMAIL)
    } catch (_) {
      existing = null
    }
    if (existing) {
      console.log('Migração 0006: conta ' + ADMIN_EMAIL + ' já existe — nada alterado.')
      return
    }

    const password = $os.getenv('ADMIN_SEED_PASSWORD')
    if (!password) {
      console.log(
        'Migração 0006: ADMIN_SEED_PASSWORD não definido — conta ' +
          ADMIN_EMAIL +
          ' não criada nesta execução.',
      )
      return
    }
    if (String(password).length < 8) {
      console.log('Migração 0006: ADMIN_SEED_PASSWORD curto demais (mín. 8) — conta não criada.')
      return
    }

    const users = app.findCollectionByNameOrId('_pb_users_auth_')
    const record = new Record(users)
    record.setEmail(ADMIN_EMAIL)
    record.setPassword(password) // hash bcrypt padrão do PocketBase
    record.setVerified(true)
    record.set('name', 'Administração')
    record.set('role', 'admin')
    record.set('tenant_id', TENANT_ID)
    record.set('credits', 0)
    app.save(record)
    console.log('Migração 0006: conta ' + ADMIN_EMAIL + ' criada para o tenant ' + TENANT_ID + '.')
  },
  (app) => {
    // Rollback: remove APENAS o que esta migração criou, se existirem.
    try {
      app.delete(app.findAuthRecordByEmail('_pb_users_auth_', 'admin@gestorxui.local'))
    } catch (_) {}
    try {
      app.delete(app.findFirstRecordByFilter('tenants', "tenant_id='gestorxui'"))
    } catch (_) {}
  },
)
