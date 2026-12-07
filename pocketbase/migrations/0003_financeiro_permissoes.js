// Migração 0003 — Gestor XUI v0.0.4: financeiro (cobranças) + permissões granulares.
// PRÉ-REQUISITO: migração 0002 aplicada (cria tenants/clients/xui_servers/plans/
// credit_packages/renewals/audit_log e os campos hidden em users).
//
// IMPORTANTE (guardrail da plataforma): campos relation exigem o ID real da
// coleção de destino — um nome não é aceito ("The relation collection doesn't
// exist."). Por isso a criação é em DUAS etapas dentro do próprio up:
//   1) criar as coleções com os campos simples e salvá-las;
//   2) reabri-las e adicionar as referências cruzadas resolvendo os IDs reais
//      das coleções de destino — para a coleção users embutida usa-se o
//      identificador de sistema "_pb_users_auth_".
// Expansão aditiva: não altera as regras definidas em 0001/0002 exceto onde a
// gestão de papéis exige (users.updateRule passa a permitir admin da mesma
// empresa editar perfis da equipe — papéis/créditos continuam ocultos e só
// mudam pela rota /backend/v1/users/{id}/role, que audita).
migrate(
  (app) => {
    // ---------- tenants: dados da empresa para a tela Configurações ----------
    const tenants = app.findCollectionByNameOrId('tenants')
    const ensureTenantField = (field) => {
      let existing = null
      try {
        existing = tenants.fields.getByName(field.name)
      } catch (_) {
        existing = null
      }
      if (!existing) tenants.fields.add(field)
    }
    ensureTenantField(new TextField({ name: 'document' }))
    ensureTenantField(new TextField({ name: 'phone' }))
    ensureTenantField(new TextField({ name: 'address' }))
    ensureTenantField(new TextField({ name: 'billing_email' }))
    app.save(tenants)

    // ---------- coleção role_permissions (escrita só pelo hook) ----------
    let rolePerms
    try {
      rolePerms = app.findCollectionByNameOrId('role_permissions')
    } catch (_) {
      rolePerms = new Collection({
        name: 'role_permissions',
        type: 'base',
        // Leitura: da própria empresa (ou superadmin). Escrita: somente hook
        // (rota /backend/v1/permissions/{role}, que valida papel e audita).
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule: null,
        updateRule: null,
        deleteRule: null,
      })
      rolePerms.fields.add(new TextField({ name: 'tenant_id', required: true }))
      rolePerms.fields.add(
        new SelectField({
          name: 'role',
          required: true,
          maxSelect: 1,
          values: ['admin', 'reseller', 'support', 'superadmin'],
        }),
      )
      rolePerms.fields.add(new JSONField({ name: 'permissions' }))
      rolePerms.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      rolePerms.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      rolePerms.indexes = [
        'CREATE UNIQUE INDEX `idx_role_permissions_tenant_role` ON `role_permissions` (`tenant_id`, `role`)',
      ]
      app.save(rolePerms)
    }

    // ---------- cobranças / faturas: etapa 1, campos simples ----------
    let invoices
    try {
      invoices = app.findCollectionByNameOrId('invoices')
    } catch (_) {
      invoices = new Collection({
        name: 'invoices',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        // Criação/edição por admin/superadmin da própria empresa (validado também no hook).
        createRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && (@request.auth.role = "admin" || @request.auth.role = "superadmin")',
        updateRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && (@request.auth.role = "admin" || @request.auth.role = "superadmin")',
        deleteRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && (@request.auth.role = "admin" || @request.auth.role = "superadmin")',
      })
      invoices.fields.add(new TextField({ name: 'tenant_id', required: true }))
      invoices.fields.add(new TextField({ name: 'description' }))
      invoices.fields.add(new NumberField({ name: 'amount', onlyInt: false }))
      invoices.fields.add(
        new SelectField({
          name: 'status',
          maxSelect: 1,
          values: ['pending', 'paid', 'overdue', 'canceled'],
        }),
      )
      invoices.fields.add(new DateField({ name: 'due_date' }))
      invoices.fields.add(new DateField({ name: 'paid_at' }))
      invoices.fields.add(new TextField({ name: 'notes' }))
      invoices.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      invoices.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      invoices.indexes = [
        'CREATE INDEX `idx_invoices_tenant` ON `invoices` (`tenant_id`)',
        'CREATE INDEX `idx_invoices_status` ON `invoices` (`status`)',
        'CREATE INDEX `idx_invoices_due` ON `invoices` (`due_date`)',
      ]
      app.save(invoices)
    }

    // ---------- invoices: etapa 2, referências cruzadas com IDs reais ----------
    const clientsId = app.findCollectionByNameOrId('clients').id
    const renewalsId = app.findCollectionByNameOrId('renewals').id
    const usersId = '_pb_users_auth_'

    invoices = app.findCollectionByNameOrId('invoices')
    const ensureRelation = (name, collectionId) => {
      let existing = null
      try {
        existing = invoices.fields.getByName(name)
      } catch (_) {
        existing = null
      }
      if (!existing) {
        invoices.fields.add(
          new RelationField({ name: name, collectionId: collectionId, maxSelect: 1 }),
        )
      }
    }
    ensureRelation('client_id', clientsId)
    ensureRelation('renewal_id', renewalsId)
    ensureRelation('created_by', usersId)
    app.save(invoices)

    // ---------- users: admin da mesma empresa edita perfis da equipe ----------
    const users = app.findCollectionByNameOrId('_pb_users_auth_')
    users.updateRule =
      '@request.auth.id != "" && (id = @request.auth.id || ((@request.auth.role = "admin" || @request.auth.role = "superadmin") && tenant_id = @request.auth.tenant_id))'
    app.save(users)
  },
  (app) => {
    // Rollback: remove cobranças/permissões, devolve campos de tenants e regra de users.
    try {
      app.delete(app.findCollectionByNameOrId('invoices'))
    } catch (_) {}
    try {
      app.delete(app.findCollectionByNameOrId('role_permissions'))
    } catch (_) {}
    try {
      const tenants = app.findCollectionByNameOrId('tenants')
      for (const f of ['document', 'phone', 'address', 'billing_email']) {
        try {
          tenants.fields.removeByName(f)
        } catch (_) {}
      }
      app.save(tenants)
    } catch (_) {}
    try {
      const users = app.findCollectionByNameOrId('_pb_users_auth_')
      users.updateRule = '@request.auth.id != "" && id = @request.auth.id'
      app.save(users)
    } catch (_) {}
  },
)
