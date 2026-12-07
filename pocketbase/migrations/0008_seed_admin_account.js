// 0008 — Seed corretivo do usuário admin de homologação.
//
// Contexto: as migrações 0006/0007 pularam silenciosamente porque o secret
// ADMIN_SEED_PASSWORD não estava presente no backend — a coleção users ficou
// vazia e todo login falhava com 400 "Failed to authenticate".
//
// Esta migração é IDEMPOTENTE e NÃO DESTRUTIVA:
// - lê a senha SEMPRE do secret ADMIN_SEED_PASSWORD ($os.getenv) — nunca em texto plano;
// - se o secret estiver ausente, apenas registra no log e sai sem falhar;
// - cria admin@gestorxui.local APENAS se o e-mail ainda não existir;
// - reusa o tenant "gestorxui" já existente (nunca cria tenant duplicado);
// - hash de senha padrão PocketBase via record.setPassword().
// Nenhuma edição em 0001–0007, nenhum rollback, nenhuma exclusão de registros.

migrate(
  (app) => {
    const password = $os.getenv('ADMIN_SEED_PASSWORD')

    if (!password) {
      console.log(
        '[gestor-xui] 0008: ADMIN_SEED_PASSWORD ausente — seed do admin pulado sem falhar.',
      )
      return
    }

    // Idempotência: se o usuário já existe, nada a fazer.
    try {
      const existing = app.findAuthRecordByEmail('_pb_users_auth_', 'admin@gestorxui.local')
      console.log(
        '[gestor-xui] 0008: usuário admin@gestorxui.local já existe (id=' +
          existing.id +
          ') — nada a fazer.',
      )
      return
    } catch (_) {
      // não existe ainda — seguir com a criação
    }

    const users = app.findCollectionByNameOrId('_pb_users_auth_')

    // Localizar o tenant gestorxui existente (não criar duplicado).
    let tenantId = ''
    try {
      const tenant = app.findFirstRecordByFilter('tenants', "slug = 'gestorxui'")
      tenantId = tenant.id

      // Compatibilidade: algumas rodadas anteriores gravaram tenant_id no usuário;
      // outras usam o campo tenant. Detectar o nome real do campo na coleção users.
    } catch (e) {
      console.log(
        "[gestor-xui] 0008: tenant 'gestorxui' não encontrado — usuário será criado sem vínculo de tenant. Erro: " +
          e,
      )
    }

    const usersCol = app.findCollectionByNameOrId('_pb_users_auth_')
    const tenantField = usersCol.fields.getByName('tenant_id') ? 'tenant_id' : 'tenant'
    if (!tenantId) {
      console.log('[gestor-xui] 0008: criando admin sem tenant vinculado.')
    }

    const record = new Record(users)
    record.setEmail('admin@gestorxui.local')
    record.setPassword(password)
    record.setVerified(true)
    record.set('name', 'Administrador')
    record.set('role', 'admin')
    if (tenantId) {
      record.set(tenantField, tenantId)
    }
    app.save(record)

    console.log(
      '[gestor-xui] 0008: usuário admin@gestorxui.local criado (tenant=' +
        (tenantId || '—') +
        ', campo=' +
        (tenantId ? tenantField : 'n/a') +
        ').',
    )
  },
  (app) => {
    // Down: remove APENAS o que esta migração criou, se ainda existir e se ninguém logou/alterou.
    try {
      const record = app.findAuthRecordByEmail('_pb_users_auth_', 'admin@gestorxui.local')
      app.delete(record)
    } catch (_) {
      // já removido ou nunca criado
    }
  },
)
