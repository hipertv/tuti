// 0010 — Correção do vínculo do admin com a empresa (Gestor XUI).
//
// O isolamento multiempresa usa SEMPRE o campo `tenant_id` como a CHAVE DE
// NEGÓCIO da empresa (o slug, ex.: 'gestorxui') — tanto nas regras de API
// (`tenant_id = @request.auth.tenant_id`) quanto nos hooks
// (`findFirstRecordByFilter('tenants', "tenant_id='" + tenantId + "'")`).
// O usuário admin@gestorxui.local, porém, foi criado com `tenant_id` igual ao
// ID INTERNO do registro da tenant (1l96gvqskeowh1f), o que fazia
// tenantMatch=false e quebrava o isolamento (usuário "sem empresa").
//
// Correção IDEMPOTENTE e NÃO DESTRUTIVA: alinha o tenant_id do usuário com o
// slug real da tenant apontada. Nenhuma edição em 0001–0009, nenhum DELETE de
// registros existentes, nenhum rollback destrutivo.
migrate(
  (app) => {
    const ADMIN_EMAIL = 'admin@gestorxui.local'

    let user
    try {
      user = app.findAuthRecordByEmail('_pb_users_auth_', ADMIN_EMAIL)
    } catch (_) {
      console.log('Migração 0010: ' + ADMIN_EMAIL + ' não existe — nada a corrigir.')
      return
    }

    const current = user.getString('tenant_id')
    if (!current) {
      console.log('Migração 0010: usuário sem tenant_id — nada a corrigir aqui.')
      return
    }

    // Idempotência: se o valor atual já bate com o slug da própria tenant, pronto.
    try {
      const t = app.findFirstRecordByFilter('tenants', "tenant_id='" + current + "'")
      console.log(
        'Migração 0010: tenant_id do admin já é a chave de negócio "' +
          t.getString('tenant_id') +
          '" — nada alterado.',
      )
      return
    } catch (_) {
      // valor atual não é um slug válido — seguir com a correção
    }

    // Resolve a tenant cujo ID INTERNO é o valor atual (ou a única existente).
    let target = null
    try {
      target = app.findFirstRecordByData('tenants', 'id', current)
    } catch (_) {
      const all = app.findRecordsByFilter('tenants', 'tenant_id != ""', 'created', 1, 0)
      if (all.length > 0) target = all[0]
    }
    if (!target || !target.getString('tenant_id')) {
      console.log('Migração 0010: nenhuma tenant resolvida — usuário mantém tenant_id atual.')
      return
    }

    const slug = target.getString('tenant_id')
    user.set('tenant_id', slug)
    app.save(user)
    console.log('Migração 0010: tenant_id do admin alinhado ao slug da empresa ("' + slug + '").')
  },
  (app) => {
    // Rollback: devolve o tenant_id ao valor original, sem apagar nada.
    try {
      const user = app.findAuthRecordByEmail('_pb_users_auth_', 'admin@gestorxui.local')
      user.set('tenant_id', '1l96gvqskeowh1f')
      app.save(user)
    } catch (_) {}
  },
)
