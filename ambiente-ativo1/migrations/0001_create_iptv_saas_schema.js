migrate(
  (app) => {
    // 1. settings (configurações do sistema: sigma, mercadopago, última sincronização)
    const settings = new Collection({
      name: 'settings',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'sigma_api_url', type: 'text' },
        { name: 'sigma_api_key', type: 'text' },
        { name: 'sigma_panel_token', type: 'text' },
        { name: 'sigma_domain', type: 'text' },
        { name: 'sigma_master_user', type: 'text' },
        { name: 'sigma_password', type: 'text' },
        { name: 'sigma_auth_mode', type: 'select', values: ['token', 'credentials'], maxSelect: 1 },
        { name: 'mp_access_token', type: 'text' },
        { name: 'mp_public_key', type: 'text' },
        { name: 'last_sync_at', type: 'text' },
        { name: 'sync_status', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
    })
    app.save(settings)

    // 2. servers (servidores importados do Sigma)
    const servers = new Collection({
      name: 'servers',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'sigma_id', type: 'text' },
        { name: 'name', type: 'text', required: true },
        { name: 'type', type: 'text' },
        { name: 'is_online', type: 'bool' },
        { name: 'online_connections', type: 'number' },
        { name: 'notes', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
      indexes: ['CREATE INDEX idx_servers_sigma_id ON servers (sigma_id)'],
    })
    app.save(servers)

    // 3. plans (planos / pacotes importados do Sigma)
    const plans = new Collection({
      name: 'plans',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'sigma_id', type: 'text' },
        { name: 'name', type: 'text', required: true },
        { name: 'server_id', type: 'text' },
        { name: 'server_name', type: 'text' },
        { name: 'duration_days', type: 'number' },
        { name: 'connections', type: 'number' },
        { name: 'price', type: 'number' },
        { name: 'plan_price_raw', type: 'text' },
        { name: 'credits', type: 'number' },
        { name: 'is_active', type: 'bool' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
      indexes: [
        'CREATE INDEX idx_plans_sigma_id ON plans (sigma_id)',
        'CREATE INDEX idx_plans_server_id ON plans (server_id)',
      ],
    })
    app.save(plans)

    // 4. resellers (revendedores diretamente ligados à conta principal)
    const resellers = new Collection({
      name: 'resellers',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'sigma_id', type: 'text' },
        { name: 'username', type: 'text', required: true },
        { name: 'name', type: 'text' },
        { name: 'parent_username', type: 'text' },
        { name: 'role', type: 'text' },
        { name: 'status', type: 'select', values: ['ACTIVE', 'BLOCKED', 'INACTIVE'], maxSelect: 1 },
        { name: 'credits', type: 'number' },
        { name: 'is_direct', type: 'bool' },
        { name: 'is_membership', type: 'bool' },
        {
          name: 'membership_type',
          type: 'select',
          values: ['FIXED', 'PER_ACTIVE_CUSTOMER', 'NONE'],
          maxSelect: 1,
        },
        { name: 'membership_cost', type: 'number' },
        { name: 'membership_recurrence', type: 'text' },
        { name: 'membership_due_day', type: 'number' },
        { name: 'contact_email', type: 'text' },
        { name: 'contact_whatsapp', type: 'text' },
        { name: 'notes', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
      indexes: [
        'CREATE UNIQUE INDEX idx_resellers_username ON resellers (username)',
        'CREATE INDEX idx_resellers_sigma_id ON resellers (sigma_id)',
        'CREATE INDEX idx_resellers_parent ON resellers (parent_username)',
      ],
    })
    app.save(resellers)

    // 5. clients (clientes importados do Sigma)
    const clients = new Collection({
      name: 'clients',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'sigma_id', type: 'text' },
        { name: 'username', type: 'text', required: true },
        { name: 'password', type: 'text' },
        { name: 'name', type: 'text' },
        { name: 'email', type: 'text' },
        { name: 'whatsapp', type: 'text' },
        { name: 'telegram', type: 'text' },
        { name: 'notes', type: 'text' },
        { name: 'plan_id', type: 'text' },
        { name: 'plan_name', type: 'text' },
        { name: 'server_id', type: 'text' },
        { name: 'server_name', type: 'text' },
        { name: 'reseller_username', type: 'text' },
        { name: 'is_direct', type: 'bool' },
        {
          name: 'status',
          type: 'select',
          values: ['ACTIVE', 'EXPIRED', 'BLOCKED', 'TRIAL', 'INACTIVE'],
          maxSelect: 1,
        },
        { name: 'expires_at', type: 'text' },
        { name: 'connections', type: 'number' },
        { name: 'is_trial', type: 'bool' },
        { name: 'plan_price', type: 'number' },
        { name: 'last_sync_at', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
      indexes: [
        'CREATE UNIQUE INDEX idx_clients_username ON clients (username)',
        'CREATE INDEX idx_clients_status ON clients (status)',
        'CREATE INDEX idx_clients_reseller ON clients (reseller_username)',
      ],
    })
    app.save(clients)

    // 6. invoices (faturas de renovação)
    const invoices = new Collection({
      name: 'invoices',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'invoice_number', type: 'text' },
        {
          name: 'target_type',
          type: 'select',
          values: ['client', 'reseller'],
          maxSelect: 1,
          required: true,
        },
        { name: 'client_id', type: 'text' },
        { name: 'client_username', type: 'text' },
        { name: 'client_name', type: 'text' },
        { name: 'reseller_id', type: 'text' },
        { name: 'reseller_username', type: 'text' },
        { name: 'plan_id', type: 'text' },
        { name: 'plan_name', type: 'text' },
        { name: 'amount', type: 'number', required: true },
        { name: 'due_date', type: 'text', required: true },
        {
          name: 'status',
          type: 'select',
          values: ['PENDING', 'PAID', 'OVERDUE', 'CANCELED'],
          maxSelect: 1,
          required: true,
        },
        { name: 'pix_qr_code', type: 'text' },
        { name: 'pix_copy_paste', type: 'text' },
        { name: 'mp_payment_id', type: 'text' },
        { name: 'paid_at', type: 'text' },
        { name: 'renewed_at', type: 'text' },
        { name: 'renewal_status', type: 'text' },
        { name: 'renewal_notes', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
      indexes: [
        'CREATE INDEX idx_invoices_status ON invoices (status)',
        'CREATE INDEX idx_invoices_client ON invoices (client_username)',
        'CREATE INDEX idx_invoices_reseller ON invoices (reseller_username)',
      ],
    })
    app.save(invoices)

    // 7. payments (histórico de pagamentos)
    const payments = new Collection({
      name: 'payments',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'invoice_id', type: 'text' },
        { name: 'amount', type: 'number', required: true },
        { name: 'fee', type: 'number' },
        { name: 'net_amount', type: 'number' },
        { name: 'payment_method', type: 'text' },
        { name: 'gateway_id', type: 'text' },
        { name: 'confirmed_at', type: 'text' },
        { name: 'payer_name', type: 'text' },
        { name: 'payer_document', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
    })
    app.save(payments)

    // 8. expenses (despesas financeiras)
    const expenses = new Collection({
      name: 'expenses',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'supplier', type: 'text', required: true },
        { name: 'category', type: 'text' },
        { name: 'amount', type: 'number', required: true },
        { name: 'due_date', type: 'text', required: true },
        { name: 'status', type: 'select', values: ['PENDING', 'PAID'], maxSelect: 1 },
        { name: 'paid_at', type: 'text' },
        { name: 'recurrence', type: 'select', values: ['NONE', 'MONTHLY', 'ANNUAL'], maxSelect: 1 },
        { name: 'notes', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
    })
    app.save(expenses)

    // 9. audit_logs (registro de auditoria)
    const auditLogs = new Collection({
      name: 'audit_logs',
      type: 'base',
      listRule: "@request.auth.id != ''",
      viewRule: "@request.auth.id != ''",
      createRule: "@request.auth.id != ''",
      updateRule: "@request.auth.id != ''",
      deleteRule: "@request.auth.id != ''",
      fields: [
        { name: 'author', type: 'text', required: true },
        { name: 'action', type: 'text', required: true },
        { name: 'target', type: 'text', required: true },
        { name: 'before_data', type: 'text' },
        { name: 'after_data', type: 'text' },
        { name: 'result', type: 'select', values: ['SUCCESS', 'FAILED', 'WARNING'], maxSelect: 1 },
        { name: 'ip_address', type: 'text' },
        { name: 'details', type: 'text' },
        { name: 'created', type: 'autodate', onCreate: true, onUpdate: false },
        { name: 'updated', type: 'autodate', onCreate: true, onUpdate: true },
      ],
      indexes: [
        'CREATE INDEX idx_audit_action ON audit_logs (action)',
        'CREATE INDEX idx_audit_created ON audit_logs (created DESC)',
      ],
    })
    app.save(auditLogs)
  },
  (app) => {
    const collections = [
      'audit_logs',
      'expenses',
      'payments',
      'invoices',
      'clients',
      'resellers',
      'plans',
      'servers',
      'settings',
    ]
    for (const name of collections) {
      try {
        const col = app.findCollectionByNameOrId(name)
        app.delete(col)
      } catch (_) {}
    }
  },
)
