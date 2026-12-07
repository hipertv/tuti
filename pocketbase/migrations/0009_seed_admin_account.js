// 0009 — Seed corretivo FINAL do usuário admin de homologação (Gestor XUI).
//
// Por que existe DEPOIS da 0008: as migrações 0004/0006/0007/0008 usam apenas
// $os.getenv('ADMIN_SEED_PASSWORD'), que neste backend não enxerga o secret
// definido no Skip Cloud — a conta nunca chegou a ser criada e todo login
// falhava com 400. Esta migração lê a senha do secret pelas DUAS fontes
// ($secrets.get e $os.getenv), mantendo a regra permanente: a senha NUNCA
// aparece em texto plano no código, em log ou em commit.
//
// IDEMPOTENTE e NÃO DESTRUTIVA:
// - se o secret estiver ausente em ambas as fontes, registra no log e sai sem falhar;
// - cria admin@gestorxui.local APENAS se o e-mail ainda não existir;
// - reusa o tenant "gestorxui" já existente (nunca cria tenant duplicado);
// - hash de senha padrão PocketBase via record.setPassword().
// Nenhuma edição em 0001–0008, nenhum rollback, nenhuma exclusão de registros.

migrate(
  (app) => {
    const ADMIN_EMAIL = 'admin@gestorxui.local'
    const TENANT_ID = 'gestorxui'

    // Idempotência: se o usuário já existe, nada é alterado.
    try {
      const existing = app.findAuthRecordByEmail('_pb_users_auth_', ADMIN_EMAIL)
      console.log(
        'Migração 0009: ' + ADMIN_EMAIL + ' já existe (id=' + existing.id + ') — nada alterado.',
      )
      return
    } catch (_) {
      // não existe — seguir
    }

    // Senha SEMPRE do secret: primeiro $secrets, depois $os.getenv.
    let password = ''
    try {
      if ($secrets.has('ADMIN_SEED_PASSWORD')) {
        password = $secrets.get('ADMIN_SEED_PASSWORD')
      }
    } catch (_) {
      password = ''
    }
    if (!password) {
      try {
        password = $os.getenv('ADMIN_SEED_PASSWORD') || ''
      } catch (_) {
        password = ''
      }
    }
    if (!password) {
      console.log(
        'Migração 0009: ADMIN_SEED_PASSWORD ausente em $secrets e $os.getenv — seed pulado sem falhar.',
      )
      return
    }
    if (String(password).length < 8) {
      console.log('Migração 0009: ADMIN_SEED_PASSWORD curto demais (mín. 8) — seed pulado.')
      return
    }

    // Localizar o tenant existente (campo de identificação: tenant_id, não slug).
    let tenantId = ''
    try {
      const tenant = app.findFirstRecordByFilter('tenants', "tenant_id='" + TENANT_ID + "'")
      tenantId = tenant.id
      console.log('Migração 0009: tenant existente localizado (id=' + tenantId + ').')
    } catch (e) {
      console.log(
        'Migração 0009: tenant ' +
          TENANT_ID +
          ' não encontrado — usuário será criado sem vínculo de tenant. Erro: ' +
          e,
      )
    }

    const users = app.findCollectionByNameOrId('_pb_users_auth_')
    const record = new Record(users)
    record.setEmail(ADMIN_EMAIL)
    record.setPassword(password) // hash bcrypt padrão do PocketBase
    record.setVerified(true)
    record.set('name', 'Administração')
    record.set('role', 'admin')
    record.set('tenant_id', tenantId || TENANT_ID)
    record.set('credits', 0)
    app.save(record)
    console.log(
      'Migração 0009: conta ' +
        ADMIN_EMAIL +
        ' criada (tenant=' +
        (tenantId || TENANT_ID) +
        ', role=admin).',
    )
  },
  (app) => {
    // Rollback: remove APENAS o que esta migração criou, se existir.
    try {
      app.delete(app.findAuthRecordByEmail('_pb_users_auth_', 'admin@gestorxui.local'))
    } catch (_) {}
  },
)
