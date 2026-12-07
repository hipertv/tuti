// Migração 0004 — Gestor XUI v0.0.9: conta de acesso administrador.
// Seed IDEMPOTENTE da conta admin@gestorxui.local:
//   - senha NUNCA em texto plano no código: vem do secret ADMIN_SEED_PASSWORD
//     ($os.getenv) e é gravada com o hash padrão do PocketBase (setPassword);
//   - cria o tenant próprio da conta na mesma migração, quando não existir;
//   - se a conta já existir (ou o secret não estiver definido), não faz nada.
// Expansão aditiva: não altera coleções nem regras de 0001–0003.
migrate(
  (app) => {
    const ADMIN_EMAIL = 'admin@gestorxui.local'

    // Empresa (tenant) própria da conta — idempotente pelo índice único tenant_id.
    const tenantId = 'gestorxui'
    try {
      app.findFirstRecordByFilter('tenants', "tenant_id='" + tenantId + "'")
    } catch (_) {
      const tenants = app.findCollectionByNameOrId('tenants')
      const tenant = new Record(tenants)
      tenant.set('tenant_id', tenantId)
      tenant.set('name', 'Gestor XUI')
      tenant.set('owner_name', 'Administração')
      tenant.set('owner_email', ADMIN_EMAIL)
      tenant.set('active', true)
      app.save(tenant)
    }

    // Conta admin — só cria se o e-mail ainda não existir.
    let existing = null
    try {
      existing = app.findAuthRecordByEmail('_pb_users_auth_', ADMIN_EMAIL)
    } catch (_) {
      existing = null // não existe: segue para a criação
    }
    if (existing) {
      console.log('Migração 0004: conta ' + ADMIN_EMAIL + ' já existe — nada a fazer.')
      return
    }

    const password = $os.getenv('ADMIN_SEED_PASSWORD')
    if (!password) {
      console.log(
        'Migração 0004: ADMIN_SEED_PASSWORD não definido — conta ' + ADMIN_EMAIL + ' não criada.',
      )
      return
    }

    const users = app.findCollectionByNameOrId('_pb_users_auth_')
    const record = new Record(users)
    record.setEmail(ADMIN_EMAIL)
    record.setPassword(password) // hash bcrypt padrão do PocketBase
    record.setVerified(true)
    record.set('name', 'Administração')
    record.set('role', 'admin')
    record.set('tenant_id', tenantId)
    record.set('credits', 0)
    app.save(record)
    console.log('Migração 0004: conta ' + ADMIN_EMAIL + ' criada para o tenant ' + tenantId + '.')
  },
  (app) => {
    // Rollback: remove a conta e o tenant criados (se existirem).
    try {
      app.delete(app.findAuthRecordByEmail('_pb_users_auth_', 'admin@gestorxui.local'))
    } catch (_) {}
    try {
      app.delete(app.findFirstRecordByFilter('tenants', "tenant_id='gestorxui'"))
    } catch (_) {}
  },
)
