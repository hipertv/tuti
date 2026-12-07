// Gestor XUI — financeiro, permissões granulares e superadmin (v0.0.4).
// Rotas privadas sob /backend/v1/, sem colidir com gestor_xui.pb.js e xui_panels.pb.js.
// Nada simulado: cobrança só é gravada na coleção invoices; gateways continuam
// bloqueados até existir credencial (estado "aguardando credencial" no frontend).
// Nota: callbacks do JSVM rodam em pool separado — helpers são declarados
// dentro de cada callback (não no escopo de topo).

routerAdd(
  'GET',
  '/backend/v1/financeiro/summary',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const role = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    e.response.header().set('Cache-Control', 'no-store')

    const filter = role === 'superadmin' ? 'status != ""' : "tenant_id='" + tenantId + "'"
    const totals = {
      pending: { count: 0, amount: 0 },
      paid: { count: 0, amount: 0 },
      overdue: { count: 0, amount: 0 },
      canceled: { count: 0, amount: 0 },
    }
    try {
      $app.findRecordsByFilter('invoices', filter, '', 0, 0).forEach((inv) => {
        const st = inv.getString('status') || 'pending'
        if (!totals[st]) return
        totals[st].count++
        totals[st].amount += inv.getFloat('amount')
      })
    } catch (_) {}
    return e.json(200, { success: true, data: totals })
  },
  $apis.requireAuth(),
)

routerAdd(
  'POST',
  '/backend/v1/invoices',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const role = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    if (['superadmin', 'admin'].indexOf(role) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    // Permissão do módulo financeiro salvo em role_permissions (default da spec se vazio).
    const defaults = {
      admin: { finance: true },
      superadmin: { finance: true },
      reseller: { finance: true },
      support: { finance: false },
    }
    const fallback = defaults[role] || { finance: false }
    let financeEnabled = fallback.finance
    try {
      const rec = $app.findFirstRecordByFilter(
        'role_permissions',
        "tenant_id='" + tenantId + "' && role='" + role + "'",
      )
      const saved = JSON.parse(rec.getString('permissions') || '{}')
      if (typeof saved.finance === 'boolean') financeEnabled = saved.finance
    } catch (_) {}
    if (!financeEnabled) {
      return e.json(403, { success: false, message: 'Módulo financeiro desativado para seu papel' })
    }

    let body
    try {
      body = new DynamicModel({ description: '', amount: 0, dueDate: '', notes: '', clientId: '' })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }

    const description = String(body.description || '').trim()
    const amount = Number(body.amount)
    if (!description) {
      return e.json(400, { success: false, message: 'Descrição é obrigatória' })
    }
    if (!(amount > 0)) {
      return e.json(400, { success: false, message: 'Valor deve ser maior que zero' })
    }
    if (body.dueDate && isNaN(new Date(body.dueDate).getTime())) {
      return e.json(400, { success: false, message: 'Data de vencimento inválida' })
    }

    let clientId = ''
    if (body.clientId) {
      let client
      try {
        client = $app.findRecordById('clients', body.clientId)
      } catch (_) {
        return e.json(404, { success: false, message: 'Cliente não encontrado' })
      }
      if (role !== 'superadmin' && client.getString('tenant_id') !== tenantId) {
        return e.json(403, { success: false, message: 'Cliente de outra empresa' })
      }
      clientId = client.id
    }

    const invoice = new Record($app.findCollectionByNameOrId('invoices'))
    invoice.set('tenant_id', tenantId)
    invoice.set('description', description)
    invoice.set('amount', amount)
    invoice.set('status', 'pending')
    if (body.dueDate) invoice.set('due_date', new Date(body.dueDate).toISOString())
    if (body.notes) invoice.set('notes', String(body.notes))
    if (clientId) invoice.set('client_id', clientId)
    invoice.set('created_by', e.auth.id)
    try {
      $app.save(invoice)
    } catch (errSave) {
      return e.json(500, {
        success: false,
        message: 'Falha ao gravar cobrança: ' + (errSave && errSave.message ? errSave.message : ''),
      })
    }

    try {
      const audit = new Record($app.findCollectionByNameOrId('audit_log'))
      audit.set('tenant_id', tenantId)
      audit.set('actor_id', e.auth.id)
      audit.set('action', 'invoice.created')
      audit.set('entity', 'invoices')
      audit.set('entity_id', invoice.id)
      audit.set('details', { amount: amount, client_id: clientId })
      $app.save(audit)
    } catch (_) {}

    return e.json(201, { success: true, data: { id: invoice.id, status: 'pending' } })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)

routerAdd(
  'POST',
  '/backend/v1/invoices/{id}/pay',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const role = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    if (['superadmin', 'admin'].indexOf(role) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    let financeEnabled = true
    try {
      const rec = $app.findFirstRecordByFilter(
        'role_permissions',
        "tenant_id='" + tenantId + "' && role='" + role + "'",
      )
      const saved = JSON.parse(rec.getString('permissions') || '{}')
      if (typeof saved.finance === 'boolean') financeEnabled = saved.finance
    } catch (_) {}
    if (!financeEnabled) {
      return e.json(403, { success: false, message: 'Módulo financeiro desativado para seu papel' })
    }

    let invoice
    try {
      invoice = $app.findRecordById('invoices', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Cobrança não encontrada' })
    }
    if (role !== 'superadmin' && invoice.getString('tenant_id') !== tenantId) {
      return e.json(403, { success: false, message: 'Cobrança de outra empresa' })
    }
    if (invoice.getString('status') === 'paid') {
      return e.json(400, { success: false, message: 'Cobrança já está paga' })
    }
    if (invoice.getString('status') === 'canceled') {
      return e.json(400, { success: false, message: 'Cobrança cancelada não pode ser paga' })
    }

    invoice.set('status', 'paid')
    invoice.set('paid_at', new Date().toISOString())
    $app.save(invoice)

    try {
      const audit = new Record($app.findCollectionByNameOrId('audit_log'))
      audit.set('tenant_id', invoice.getString('tenant_id'))
      audit.set('actor_id', e.auth.id)
      audit.set('action', 'invoice.paid')
      audit.set('entity', 'invoices')
      audit.set('entity_id', invoice.id)
      audit.set('details', { amount: invoice.getFloat('amount') })
      $app.save(audit)
    } catch (_) {}

    return e.json(200, { success: true, data: { id: invoice.id, status: 'paid' } })
  },
  $apis.requireAuth(),
)

routerAdd(
  'POST',
  '/backend/v1/invoices/{id}/cancel',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const role = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    if (['superadmin', 'admin'].indexOf(role) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    let financeEnabled = true
    try {
      const rec = $app.findFirstRecordByFilter(
        'role_permissions',
        "tenant_id='" + tenantId + "' && role='" + role + "'",
      )
      const saved = JSON.parse(rec.getString('permissions') || '{}')
      if (typeof saved.finance === 'boolean') financeEnabled = saved.finance
    } catch (_) {}
    if (!financeEnabled) {
      return e.json(403, { success: false, message: 'Módulo financeiro desativado para seu papel' })
    }

    let invoice
    try {
      invoice = $app.findRecordById('invoices', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Cobrança não encontrada' })
    }
    if (role !== 'superadmin' && invoice.getString('tenant_id') !== tenantId) {
      return e.json(403, { success: false, message: 'Cobrança de outra empresa' })
    }
    if (invoice.getString('status') === 'paid') {
      return e.json(400, { success: false, message: 'Cobrança paga não pode ser cancelada' })
    }

    invoice.set('status', 'canceled')
    $app.save(invoice)

    try {
      const audit = new Record($app.findCollectionByNameOrId('audit_log'))
      audit.set('tenant_id', invoice.getString('tenant_id'))
      audit.set('actor_id', e.auth.id)
      audit.set('action', 'invoice.canceled')
      audit.set('entity', 'invoices')
      audit.set('entity_id', invoice.id)
      audit.set('details', {})
      $app.save(audit)
    } catch (_) {}

    return e.json(200, { success: true, data: { id: invoice.id, status: 'canceled' } })
  },
  $apis.requireAuth(),
)

// Auditoria de CRUD direto de invoices (criar/editar/excluir via API do PocketBase).
onRecordAfterUpdateSuccess('invoices', (e) => {
  if (!e.auth) return
  try {
    const audit = new Record($app.findCollectionByNameOrId('audit_log'))
    audit.set('tenant_id', e.record.getString('tenant_id'))
    audit.set('actor_id', e.auth.id)
    audit.set('action', 'invoice.updated')
    audit.set('entity', 'invoices')
    audit.set('entity_id', e.record.id)
    audit.set('details', { status: e.record.getString('status') })
    $app.save(audit)
  } catch (_) {}
})

onRecordAfterDeleteSuccess('invoices', (e) => {
  if (!e.auth) return
  try {
    const audit = new Record($app.findCollectionByNameOrId('audit_log'))
    audit.set('tenant_id', e.record.getString('tenant_id'))
    audit.set('actor_id', e.auth.id)
    audit.set('action', 'invoice.deleted')
    audit.set('entity', 'invoices')
    audit.set('entity_id', e.record.id)
    audit.set('details', {})
    $app.save(audit)
  } catch (_) {}
})

// ---------- permissões granulares por papel ----------

routerAdd(
  'GET',
  '/backend/v1/permissions',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const actorRole = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    if (['superadmin', 'admin'].indexOf(actorRole) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const defaults = {
      admin: {
        dashboard: true,
        clients: true,
        resellers: true,
        servers: true,
        plans: true,
        finance: true,
        integrations: true,
        audit: true,
        settings: true,
      },
      reseller: {
        dashboard: true,
        clients: true,
        resellers: false,
        servers: false,
        plans: true,
        finance: true,
        integrations: false,
        audit: false,
        settings: false,
      },
      support: {
        dashboard: true,
        clients: true,
        resellers: false,
        servers: false,
        plans: false,
        finance: false,
        integrations: false,
        audit: false,
        settings: false,
      },
      superadmin: {
        dashboard: true,
        clients: true,
        resellers: true,
        servers: true,
        plans: true,
        finance: true,
        integrations: true,
        audit: true,
        settings: true,
      },
    }
    const data = {}
    for (const role of ['admin', 'reseller', 'support', 'superadmin']) {
      const merged = {}
      for (const k in defaults[role]) merged[k] = defaults[role][k]
      try {
        const rec = $app.findFirstRecordByFilter(
          'role_permissions',
          "tenant_id='" + tenantId + "' && role='" + role + "'",
        )
        const saved = JSON.parse(rec.getString('permissions') || '{}')
        for (const k in saved) if (typeof saved[k] === 'boolean') merged[k] = saved[k]
      } catch (_) {}
      data[role] = merged
    }
    return e.json(200, { success: true, data: data })
  },
  $apis.requireAuth(),
)

routerAdd(
  'POST',
  '/backend/v1/permissions',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const actorRole = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    if (['superadmin', 'admin'].indexOf(actorRole) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    let body
    try {
      body = new DynamicModel({ role: '', permissions: '' })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }

    const role = String(body.role || '')
    if (['admin', 'reseller', 'support', 'superadmin'].indexOf(role) === -1) {
      return e.json(400, { success: false, message: 'Papel inválido' })
    }
    if (actorRole !== 'superadmin' && (role === 'admin' || role === 'superadmin')) {
      return e.json(403, {
        success: false,
        message: 'Apenas superadmin altera permissões de admin',
      })
    }

    let parsed
    try {
      parsed = JSON.parse(String(body.permissions || '{}'))
    } catch (_) {
      return e.json(400, { success: false, message: 'permissions deve ser um objeto JSON' })
    }
    const clean = {}
    const allowedKeys = [
      'dashboard',
      'clients',
      'resellers',
      'servers',
      'plans',
      'finance',
      'integrations',
      'audit',
      'settings',
    ]
    for (const k of allowedKeys) {
      if (typeof parsed[k] === 'boolean') clean[k] = parsed[k]
    }

    let rec = null
    try {
      rec = $app.findFirstRecordByFilter(
        'role_permissions',
        "tenant_id='" + tenantId + "' && role='" + role + "'",
      )
    } catch (_) {
      rec = null
    }
    if (!rec) {
      rec = new Record($app.findCollectionByNameOrId('role_permissions'))
      rec.set('tenant_id', tenantId)
      rec.set('role', role)
    }
    rec.set('permissions', clean)
    try {
      $app.save(rec)
    } catch (errSave) {
      return e.json(500, { success: false, message: 'Falha ao salvar permissões' })
    }

    try {
      const audit = new Record($app.findCollectionByNameOrId('audit_log'))
      audit.set('tenant_id', tenantId)
      audit.set('actor_id', e.auth.id)
      audit.set('action', 'permissions.updated')
      audit.set('entity', 'role_permissions')
      audit.set('entity_id', rec.id)
      audit.set('details', { role: role, permissions: clean })
      $app.save(audit)
    } catch (_) {}

    return e.json(200, { success: true, data: { role: role, permissions: clean } })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)

// ---------- superadmin: visão multiempresa + cadastro de empresa ----------

routerAdd(
  'GET',
  '/backend/v1/admin/tenants',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.getString('role') !== 'superadmin') {
      return e.json(403, { success: false, message: 'Somente superadmin' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const tenants = $app.findRecordsByFilter('tenants', 'tenant_id != ""', 'name', 0, 0)
    const data = tenants.map((t) => {
      const tid = t.getString('tenant_id')
      const countIn = (collection) => {
        try {
          return $app.findRecordsByFilter(collection, "tenant_id='" + tid + "'", '', 0, 0).length
        } catch (_) {
          return 0
        }
      }
      let pendingAmount = 0
      try {
        $app
          .findRecordsByFilter('invoices', "tenant_id='" + tid + "' && status='pending'", '', 0, 0)
          .forEach((inv) => {
            pendingAmount += inv.getFloat('amount')
          })
      } catch (_) {}
      return {
        id: t.id,
        tenant_id: tid,
        name: t.getString('name'),
        owner_name: t.getString('owner_name'),
        owner_email: t.getString('owner_email'),
        active: t.getBool('active'),
        subdomain: t.getString('subdomain'),
        primary_color: t.getString('primary_color'),
        logo_url: t.getString('logo_url'),
        users: countIn('users'),
        clients: countIn('clients'),
        invoicesPending: pendingAmount,
        created: t.getString('created'),
      }
    })
    return e.json(200, { success: true, data: data })
  },
  $apis.requireAuth(),
)

routerAdd(
  'POST',
  '/backend/v1/admin/tenants',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.getString('role') !== 'superadmin') {
      return e.json(403, { success: false, message: 'Somente superadmin' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    let body
    try {
      body = new DynamicModel({
        name: '',
        ownerName: '',
        ownerEmail: '',
        ownerPassword: '',
        subdomain: '',
        primaryColor: '',
      })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }

    const name = String(body.name || '').trim()
    const ownerName = String(body.ownerName || '').trim()
    const ownerEmail = String(body.ownerEmail || '')
      .trim()
      .toLowerCase()
    const ownerPassword = String(body.ownerPassword || '')
    if (!name) return e.json(400, { success: false, message: 'Nome da empresa é obrigatório' })
    if (!ownerName)
      return e.json(400, { success: false, message: 'Nome do responsável é obrigatório' })
    if (!ownerEmail || ownerEmail.indexOf('@') === -1) {
      return e.json(400, { success: false, message: 'E-mail do responsável inválido' })
    }
    if (ownerPassword.length < 8) {
      return e.json(400, {
        success: false,
        message: 'Senha do admin inicial deve ter ao menos 8 caracteres',
      })
    }

    try {
      $app.findFirstRecordByFilter('users', "email='" + ownerEmail + "'")
      return e.json(409, { success: false, message: 'Já existe um usuário com este e-mail' })
    } catch (_) {
      // e-mail livre: segue
    }

    const tenant = new Record($app.findCollectionByNameOrId('tenants'))
    tenant.set('tenant_id', 't-' + $security.randomString(10).toLowerCase())
    tenant.set('name', name)
    tenant.set('owner_name', ownerName)
    tenant.set('owner_email', ownerEmail)
    tenant.set('active', true)
    if (body.subdomain) tenant.set('subdomain', String(body.subdomain).toLowerCase())
    if (body.primaryColor) tenant.set('primary_color', String(body.primaryColor))

    let errOut = null
    $app.runInTransaction(() => {
      try {
        $app.save(tenant)

        const usersCol = $app.findCollectionByNameOrId('_pb_users_auth_')
        const admin = new Record(usersCol)
        admin.set('name', ownerName)
        admin.set('email', ownerEmail)
        admin.set('password', ownerPassword)
        admin.set('passwordConfirm', ownerPassword)
        admin.set('role', 'admin')
        admin.set('tenant_id', tenant.getString('tenant_id'))
        admin.set('credits', 0)
        $app.save(admin)

        const audit = new Record($app.findCollectionByNameOrId('audit_log'))
        audit.set('tenant_id', tenant.getString('tenant_id'))
        audit.set('actor_id', e.auth.id)
        audit.set('action', 'tenant.created')
        audit.set('entity', 'tenants')
        audit.set('entity_id', tenant.id)
        audit.set('details', { name: name, owner_email: ownerEmail })
        $app.save(audit)
      } catch (errTx) {
        errOut = errTx
        throw errTx
      }
    })
    if (errOut) {
      return e.json(500, {
        success: false,
        message: 'Falha ao criar empresa: ' + (errOut && errOut.message ? errOut.message : ''),
      })
    }

    return e.json(201, {
      success: true,
      data: { id: tenant.id, tenant_id: tenant.getString('tenant_id'), name: name },
    })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)

// ---------- papéis: promoção de usuários (admin da empresa / superadmin) ----------

routerAdd(
  'POST',
  '/backend/v1/users/{id}/role',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const actorRole = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    if (['superadmin', 'admin'].indexOf(actorRole) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    let body
    try {
      body = new DynamicModel({ role: '' })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }

    const role = String(body.role || '')
    if (['admin', 'reseller', 'support', ''].indexOf(role) === -1) {
      return e.json(400, { success: false, message: 'Papel inválido' })
    }
    if (actorRole !== 'superadmin' && role === 'admin') {
      return e.json(403, { success: false, message: 'Apenas superadmin define administradores' })
    }

    let target
    try {
      target = $app.findRecordById('_pb_users_auth_', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Usuário não encontrado' })
    }
    if (actorRole !== 'superadmin') {
      if (target.getString('tenant_id') !== tenantId) {
        return e.json(403, { success: false, message: 'Usuário de outra empresa' })
      }
      if (target.getString('role') === 'superadmin' || target.getString('role') === 'admin') {
        return e.json(403, { success: false, message: 'Apenas superadmin altera este usuário' })
      }
    }

    const oldRole = target.getString('role')
    target.set('role', role)
    $app.save(target)

    try {
      const audit = new Record($app.findCollectionByNameOrId('audit_log'))
      audit.set('tenant_id', target.getString('tenant_id') || tenantId)
      audit.set('actor_id', e.auth.id)
      audit.set('action', 'user.role_changed')
      audit.set('entity', 'users')
      audit.set('entity_id', target.id)
      audit.set('details', { from: oldRole, to: role })
      $app.save(audit)
    } catch (_) {}

    return e.json(200, { success: true, data: { id: target.id, role: role } })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)

// ---------- personalização do tenant (nome/logo/cores) ----------

routerAdd(
  'PATCH',
  '/backend/v1/tenant/branding',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    const actorRole = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')
    if (['superadmin', 'admin'].indexOf(actorRole) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    let tenant
    try {
      tenant = $app.findFirstRecordByFilter('tenants', "tenant_id='" + tenantId + "'")
    } catch (_) {
      return e.json(404, { success: false, message: 'Empresa não encontrada' })
    }

    let body
    try {
      body = new DynamicModel({ name: '', primaryColor: '', logoUrl: '', subdomain: '' })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }

    if (body.name !== undefined && String(body.name).trim())
      tenant.set('name', String(body.name).trim())
    if (body.primaryColor !== undefined) {
      const c = String(body.primaryColor || '').trim()
      if (c && !/^#[0-9a-fA-F]{3,8}$/.test(c)) {
        return e.json(400, { success: false, message: 'Cor inválida: use hexadecimal (#RRGGBB)' })
      }
      tenant.set('primary_color', c)
    }
    if (body.logoUrl !== undefined) {
      const u = String(body.logoUrl || '').trim()
      if (u && !/^https?:\/\//i.test(u)) {
        return e.json(400, { success: false, message: 'URL do logo inválida' })
      }
      tenant.set('logo_url', u)
    }
    if (body.subdomain !== undefined) {
      const s = String(body.subdomain || '')
        .trim()
        .toLowerCase()
      if (s && !/^[a-z0-9]([a-z0-9-]{1,61}[a-z0-9])?$/.test(s)) {
        return e.json(400, {
          success: false,
          message: 'Subdomínio inválido (letras, números e hífen)',
        })
      }
      tenant.set('subdomain', s)
    }

    try {
      $app.save(tenant)
    } catch (errSave) {
      return e.json(500, { success: false, message: 'Falha ao salvar personalização' })
    }

    try {
      const audit = new Record($app.findCollectionByNameOrId('audit_log'))
      audit.set('tenant_id', tenantId)
      audit.set('actor_id', e.auth.id)
      audit.set('action', 'tenant.branding_updated')
      audit.set('entity', 'tenants')
      audit.set('entity_id', tenant.id)
      audit.set('details', {})
      $app.save(audit)
    } catch (_) {}

    return e.json(200, {
      success: true,
      data: {
        name: tenant.getString('name'),
        primary_color: tenant.getString('primary_color'),
        logo_url: tenant.getString('logo_url'),
        subdomain: tenant.getString('subdomain'),
      },
    })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)

routerAdd(
  'GET',
  '/backend/v1/tenant/branding',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    e.response.header().set('Cache-Control', 'no-store')

    const tenantId = e.auth.getString('tenant_id')
    if (!tenantId) {
      return e.json(200, {
        success: true,
        data: { name: '', primary_color: '', logo_url: '', subdomain: '' },
      })
    }
    try {
      const tenant = $app.findFirstRecordByFilter('tenants', "tenant_id='" + tenantId + "'")
      return e.json(200, {
        success: true,
        data: {
          name: tenant.getString('name'),
          primary_color: tenant.getString('primary_color'),
          logo_url: tenant.getString('logo_url'),
          subdomain: tenant.getString('subdomain'),
        },
      })
    } catch (_) {
      return e.json(200, {
        success: true,
        data: { name: '', primary_color: '', logo_url: '', subdomain: '' },
      })
    }
  },
  $apis.requireAuth(),
)
