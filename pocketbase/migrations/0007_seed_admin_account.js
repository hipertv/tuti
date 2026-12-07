// Migração 0007 — Gestor XUI v0.0.10: garantição da conta admin@gestorxui.local.
//
// Por que existe DEPOIS da 0006: a 0006 foi registrada como aplicada numa
// execução em que o secret ADMIN_SEED_PASSWORD ainda não estava carregado no
// processo do backend — o Skip Cloud não re-executa migração já registrada.
// Esta 0007 repete a mesma lógica IDEMPOTENTE e ADITIVA:
//   - se a conta ainda não existe: cria com a senha do secret $os.getenv;
//   - se existe: NADA é alterado (senha/papel/nome preservados).
// Nunca destrutiva: nenhum registro é apagado ou sobrescrito no caminho normal.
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
      console.log('Migração 0007: tenant ' + TENANT_ID + ' criado.')
    }

    // Conta admin — só cria se o e-mail ainda não existir.
    let existing = null
    try {
      existing = app.findAuthRecordByEmail('_pb_users_auth_', ADMIN_EMAIL)
    } catch (_) {
      existing = null
    }
    if (existing) {
      console.log('Migração 0007: conta ' + ADMIN_EMAIL + ' já existe — nada alterado.')
      return
    }

    const password = $os.getenv('ADMIN_SEED_PASSWORD')
    if (!password) {
      console.log(
        'Migração 0007: ADMIN_SEED_PASSWORD não definido — conta ' +
          ADMIN_EMAIL +
          ' não criada nesta execução.',
      )
      return
    }
    if (String(password).length < 8) {
      console.log('Migração 0007: ADMIN_SEED_PASSWORD curto demais (mín. 8) — conta não criada.')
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
    console.log('Migração 0007: conta ' + ADMIN_EMAIL + ' criada para o tenant ' + TENANT_ID + '.')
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
