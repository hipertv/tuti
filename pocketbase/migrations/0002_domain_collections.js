// Migração 0002 — Gestor XUI: coleções de domínio multiempresa.
// Expansão aditiva sobre a base existente (usuários + xui_panels), preservando
// as correções de segurança da migração 0001.
// Regras de API aplicam escopo por empresa (tenant) direto no banco, não só na interface.

migrate(
  (app) => {
    // ---------- tenants ----------
    let tenants
    try {
      tenants = app.findCollectionByNameOrId('tenants')
    } catch (_) {
      tenants = new Collection({
        name: 'tenants',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule: '@request.auth.id != "" && @request.auth.role = "superadmin"',
        updateRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || (tenant_id = @request.auth.tenant_id && @request.auth.role = "admin"))',
        deleteRule: '@request.auth.id != "" && @request.auth.role = "superadmin"',
      })
      tenants.fields.add(new TextField({ name: 'tenant_id', required: true }))
      tenants.fields.add(new TextField({ name: 'name', required: true }))
      tenants.fields.add(new TextField({ name: 'owner_name' }))
      tenants.fields.add(new TextField({ name: 'owner_email' }))
      tenants.fields.add(new BoolField({ name: 'active' }))
      tenants.fields.add(new TextField({ name: 'subdomain' }))
      tenants.fields.add(new TextField({ name: 'custom_domain' }))
      tenants.fields.add(new TextField({ name: 'primary_color' }))
      tenants.fields.add(new TextField({ name: 'logo_url' }))
      tenants.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      tenants.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      tenants.indexes = [
        'CREATE UNIQUE INDEX `idx_tenants_tenant_id` ON `tenants` (`tenant_id`)',
        'CREATE INDEX `idx_tenants_subdomain` ON `tenants` (`subdomain`)',
      ]
      app.save(tenants)
    }

    // Campos adicionais em users: papel, empresa, créditos, revenda superior.
    const users = app.findCollectionByNameOrId('_pb_users_auth_')
    const ensureField = (name, field) => {
      let existing = null
      try {
        existing = users.fields.getByName(name)
      } catch (_) {
        existing = null
      }
      if (!existing) {
        users.fields.add(field)
      }
    }
    ensureField(
      'role',
      new SelectField({
        name: 'role',
        maxSelect: 1,
        values: ['superadmin', 'admin', 'reseller', 'support'],
      }),
    )
    ensureField('tenant_id', new TextField({ name: 'tenant_id' }))
    ensureField('credits', new NumberField({ name: 'credits', onlyInt: true }))
    ensureField('credit_limit', new NumberField({ name: 'credit_limit', onlyInt: true }))
    ensureField('whatsapp', new TextField({ name: 'whatsapp' }))
    ensureField('telegram', new TextField({ name: 'telegram' }))
    ensureField(
      'parent_id',
      new RelationField({ name: 'parent_id', collectionId: users.id, maxSelect: 1 }),
    )
    // Um usuário autenticado pode ver colegas da MESMA empresa (necessário para
    // escolher proprietário/revenda em formulários), mas só edita o próprio perfil.
    users.listRule =
      '@request.auth.id != "" && (id = @request.auth.id || (tenant_id != "" && tenant_id = @request.auth.tenant_id))'
    users.viewRule =
      '@request.auth.id != "" && (id = @request.auth.id || (tenant_id != "" && tenant_id = @request.auth.tenant_id))'
    users.updateRule = '@request.auth.id != "" && id = @request.auth.id'
    users.deleteRule = '@request.auth.id != "" && @request.auth.role = "superadmin"'
    // Criação pública: novo usuário pode definir nome/senha, mas papel e empresa
    // vêm do backend (hook) — campos privilegiados protegidos abaixo.
    users.createRule = ''
    users.fields.getByName('role').hidden = true
    users.fields.getByName('tenant_id').hidden = true
    users.fields.getByName('credits').hidden = true
    users.fields.getByName('credit_limit').hidden = true
    users.fields.getByName('parent_id').hidden = true
    app.save(users)

    // ---------- servidores XUI ----------
    let servers
    try {
      servers = app.findCollectionByNameOrId('xui_servers')
    } catch (_) {
      servers = new Collection({
        name: 'xui_servers',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule:
          '@request.auth.id != "" && @request.auth.role != "" && @request.body.tenant_id = @request.auth.tenant_id',
        updateRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support"',
        deleteRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role = "admin"',
      })
      servers.fields.add(new TextField({ name: 'tenant_id', required: true }))
      servers.fields.add(new TextField({ name: 'name', required: true }))
      servers.fields.add(new TextField({ name: 'api_url', required: true }))
      // Credencial sensível nunca é devolvida ao navegador: campo oculto.
      const apiKey = new TextField({ name: 'api_key', required: false })
      apiKey.hidden = true
      servers.fields.add(apiKey)
      servers.fields.add(new TextField({ name: 'api_type' }))
      servers.fields.add(new TextField({ name: 'master_username' }))
      const masterPass = new TextField({ name: 'master_password' })
      masterPass.hidden = true
      servers.fields.add(masterPass)
      servers.fields.add(
        new SelectField({
          name: 'status',
          maxSelect: 1,
          values: ['online', 'offline', 'checking', 'unknown'],
        }),
      )
      servers.fields.add(
        new SelectField({
          name: 'commercial_status',
          maxSelect: 1,
          values: ['active', 'inactive', 'hidden'],
        }),
      )
      servers.fields.add(new BoolField({ name: 'enabled' }))
      servers.fields.add(new BoolField({ name: 'auto_sync_enabled' }))
      servers.fields.add(new NumberField({ name: 'display_order', onlyInt: true }))
      servers.fields.add(new TextField({ name: 'timezone' }))
      servers.fields.add(new TextField({ name: 'group_name' }))
      servers.fields.add(new TextField({ name: 'primary_dns' }))
      servers.fields.add(new TextField({ name: 'random_dns' }))
      servers.fields.add(new TextField({ name: 'trial_template' }))
      servers.fields.add(new TextField({ name: 'template_language' }))
      const lastSync = new TextField({ name: 'last_sync_at' })
      servers.fields.add(lastSync)
      const lastCheck = new TextField({ name: 'last_check_at' })
      servers.fields.add(lastCheck)
      servers.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      servers.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      servers.indexes = ['CREATE INDEX `idx_xui_servers_tenant` ON `xui_servers` (`tenant_id`)']
      app.save(servers)
    }

    // ---------- planos ----------
    let plans
    try {
      plans = app.findCollectionByNameOrId('plans')
    } catch (_) {
      plans = new Collection({
        name: 'plans',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support"',
        updateRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support"',
        deleteRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role = "admin"',
      })
      plans.fields.add(new TextField({ name: 'tenant_id', required: true }))
      plans.fields.add(new TextField({ name: 'name', required: true }))
      plans.fields.add(new TextField({ name: 'description' }))
      plans.fields.add(new NumberField({ name: 'duration_days', onlyInt: true }))
      plans.fields.add(new NumberField({ name: 'price', onlyInt: false }))
      plans.fields.add(new NumberField({ name: 'reseller_price', onlyInt: false }))
      plans.fields.add(
        new SelectField({ name: 'kind', maxSelect: 1, values: ['default', 'trial', 'monthly'] }),
      )
      plans.fields.add(
        new SelectField({ name: 'connections', maxSelect: 1, values: ['1', '2', '3', '4', '5'] }),
      )
      plans.fields.add(new BoolField({ name: 'active' }))
      plans.fields.add(new NumberField({ name: 'display_order', onlyInt: true }))
      plans.fields.add(
        new RelationField({ name: 'server_id', collectionId: servers.id, maxSelect: 1 }),
      )
      plans.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      plans.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      plans.indexes = ['CREATE INDEX `idx_plans_tenant` ON `plans` (`tenant_id`)']
      app.save(plans)
    }

    // ---------- pacotes de créditos ----------
    let packages
    try {
      packages = app.findCollectionByNameOrId('credit_packages')
    } catch (_) {
      packages = new Collection({
        name: 'credit_packages',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support"',
        updateRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support"',
        deleteRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role = "admin"',
      })
      packages.fields.add(new TextField({ name: 'tenant_id', required: true }))
      packages.fields.add(new TextField({ name: 'name', required: true }))
      packages.fields.add(new NumberField({ name: 'credits', onlyInt: true }))
      packages.fields.add(new NumberField({ name: 'price', onlyInt: false }))
      packages.fields.add(new BoolField({ name: 'active' }))
      packages.fields.add(new NumberField({ name: 'display_order', onlyInt: true }))
      packages.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      packages.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      packages.indexes = [
        'CREATE INDEX `idx_credit_packages_tenant` ON `credit_packages` (`tenant_id`)',
      ]
      app.save(packages)
    }

    // ---------- clientes ----------
    let clients
    try {
      clients = app.findCollectionByNameOrId('clients')
    } catch (_) {
      clients = new Collection({
        name: 'clients',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support" && owner_id = @request.auth.id',
        updateRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support"',
        deleteRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role != "support"',
      })
      clients.fields.add(new TextField({ name: 'tenant_id', required: true }))
      clients.fields.add(new TextField({ name: 'name', required: true }))
      clients.fields.add(new TextField({ name: 'username', required: true }))
      const clientPass = new TextField({ name: 'password' })
      clientPass.hidden = true
      clients.fields.add(clientPass)
      clients.fields.add(new TextField({ name: 'whatsapp' }))
      clients.fields.add(new TextField({ name: 'email' }))
      clients.fields.add(new TextField({ name: 'telegram' }))
      clients.fields.add(new NumberField({ name: 'price', onlyInt: false }))
      clients.fields.add(new DateField({ name: 'expires_at' }))
      clients.fields.add(
        new SelectField({
          name: 'status',
          maxSelect: 1,
          values: ['active', 'expired', 'suspended', 'trial'],
        }),
      )
      clients.fields.add(new BoolField({ name: 'is_trial' }))
      clients.fields.add(new NumberField({ name: 'max_connections', onlyInt: true }))
      clients.fields.add(new TextField({ name: 'notes' }))
      clients.fields.add(
        new RelationField({
          name: 'owner_id',
          collectionId: users.id,
          required: true,
          maxSelect: 1,
        }),
      )
      clients.fields.add(
        new RelationField({ name: 'reseller_id', collectionId: users.id, maxSelect: 1 }),
      )
      clients.fields.add(
        new RelationField({ name: 'server_id', collectionId: servers.id, maxSelect: 1 }),
      )
      clients.fields.add(
        new RelationField({ name: 'plan_id', collectionId: plans.id, maxSelect: 1 }),
      )
      clients.fields.add(new TextField({ name: 'remote_id' }))
      clients.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      clients.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      clients.indexes = [
        'CREATE INDEX `idx_clients_tenant` ON `clients` (`tenant_id`)',
        'CREATE INDEX `idx_clients_username` ON `clients` (`username`)',
        'CREATE INDEX `idx_clients_expires` ON `clients` (`expires_at`)',
      ]
      app.save(clients)
    }

    // ---------- renovações (ledger imutável) ----------
    let renewals
    try {
      renewals = app.findCollectionByNameOrId('renewals')
    } catch (_) {
      renewals = new Collection({
        name: 'renewals',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule: null, // só via hook autenticado (renovação aplica créditos)
        updateRule: null,
        deleteRule: null,
      })
      renewals.fields.add(new TextField({ name: 'tenant_id', required: true }))
      renewals.fields.add(
        new RelationField({
          name: 'client_id',
          collectionId: clients.id,
          required: true,
          maxSelect: 1,
        }),
      )
      renewals.fields.add(
        new RelationField({ name: 'plan_id', collectionId: plans.id, maxSelect: 1 }),
      )
      renewals.fields.add(
        new RelationField({
          name: 'performed_by',
          collectionId: users.id,
          required: true,
          maxSelect: 1,
        }),
      )
      renewals.fields.add(new NumberField({ name: 'credits_spent', onlyInt: true }))
      renewals.fields.add(new NumberField({ name: 'days_added', onlyInt: true }))
      renewals.fields.add(new DateField({ name: 'valid_until' }))
      renewals.fields.add(
        new TextField({ name: 'status', maxSelect: 1, values: ['applied', 'failed'] }),
      )
      renewals.fields.add(new TextField({ name: 'notes' }))
      renewals.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      renewals.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      renewals.indexes = [
        'CREATE INDEX `idx_renewals_tenant` ON `renewals` (`tenant_id`)',
        'CREATE INDEX `idx_renewals_client` ON `renewals` (`client_id`)',
      ]
      app.save(renewals)
    }

    // ---------- auditoria ----------
    let audit
    try {
      audit = app.findCollectionByNameOrId('audit_log')
    } catch (_) {
      audit = new Collection({
        name: 'audit_log',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule: null, // só o backend grava
        updateRule: null,
        deleteRule: null,
      })
      audit.fields.add(new TextField({ name: 'tenant_id', required: true }))
      audit.fields.add(
        new RelationField({ name: 'actor_id', collectionId: users.id, maxSelect: 1 }),
      )
      audit.fields.add(new TextField({ name: 'action', required: true }))
      audit.fields.add(new TextField({ name: 'entity' }))
      audit.fields.add(new TextField({ name: 'entity_id' }))
      audit.fields.add(new JSONField({ name: 'details' }))
      audit.fields.add(new TextField({ name: 'ip' }))
      audit.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      audit.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      audit.indexes = [
        'CREATE INDEX `idx_audit_tenant` ON `audit_log` (`tenant_id`)',
        'CREATE INDEX `idx_audit_action` ON `audit_log` (`action`)',
      ]
      app.save(audit)
    }

    // ---------- avisos ----------
    let notices
    try {
      notices = app.findCollectionByNameOrId('notices')
    } catch (_) {
      notices = new Collection({
        name: 'notices',
        type: 'base',
        listRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        viewRule:
          '@request.auth.id != "" && (@request.auth.role = "superadmin" || tenant_id = @request.auth.tenant_id)',
        createRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && (@request.auth.role = "admin" || @request.auth.role = "superadmin")',
        updateRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && (@request.auth.role = "admin" || @request.auth.role = "superadmin")',
        deleteRule:
          '@request.auth.id != "" && tenant_id = @request.auth.tenant_id && @request.auth.role = "admin"',
      })
      notices.fields.add(new TextField({ name: 'tenant_id', required: true }))
      notices.fields.add(new TextField({ name: 'title', required: true }))
      notices.fields.add(new TextField({ name: 'body' }))
      notices.fields.add(
        new SelectField({ name: 'kind', maxSelect: 1, values: ['info', 'warning', 'success'] }),
      )
      notices.fields.add(new AutodateField({ name: 'created', onCreate: true }))
      notices.fields.add(new AutodateField({ name: 'updated', onCreate: true, onUpdate: true }))
      notices.indexes = ['CREATE INDEX `idx_notices_tenant` ON `notices` (`tenant_id`)']
      app.save(notices)
    }
  },
  (app) => {
    // Rollback: remove coleções criadas e devolve users ao estado da 0001.
    const names = [
      'notices',
      'audit_log',
      'renewals',
      'clients',
      'credit_packages',
      'plans',
      'xui_servers',
      'tenants',
    ]
    for (const name of names) {
      try {
        app.delete(app.findCollectionByNameOrId(name))
      } catch (_) {}
    }
    try {
      const users = app.findCollectionByNameOrId('_pb_users_auth_')
      for (const f of [
        'role',
        'tenant_id',
        'credits',
        'credit_limit',
        'whatsapp',
        'telegram',
        'parent_id',
      ]) {
        try {
          users.fields.removeByName(f)
        } catch (_) {}
      }
      users.listRule = '@request.auth.id != "" && id = @request.auth.id'
      users.viewRule = '@request.auth.id != "" && id = @request.auth.id'
      users.createRule = ''
      users.updateRule = '@request.auth.id != "" && id = @request.auth.id'
      users.deleteRule = '@request.auth.id != "" && id = @request.auth.id'
      app.save(users)
    } catch (_) {}
  },
)
