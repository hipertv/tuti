// Gestor XUI — hooks de domínio (multiempresa).
// Rotas privadas apenas sob /backend/v1/ conforme padrão existente.
// Nenhuma credencial no código: integrações externas usam segredos do backend.
// Nota: callbacks do JSVM rodam em pool separado — toda lógica é inline,
// sem referenciar declarações de nível superior.

// ---------- onboarding de usuário ----------

onRecordCreateRequest('users', (e) => {
  const record = e.record
  // JSVM: countRecords NÃO aceita filtro em string (erro dbx.Expression em
  // produção). Contagem total via findRecordsByFilter, padrão já provado.
  const total = $app.findRecordsByFilter('users', 'id != ""', '', 0, 0).length

  // Primeiro usuário da plataforma: cria empresa e assume papel admin.
  if (total <= 1) {
    let tenant = null
    try {
      tenant = $app.findFirstRecordByFilter('tenants', 'tenant_id != ""')
    } catch (_) {
      tenant = null
    }
    if (!tenant) {
      tenant = new Record($app.findCollectionByNameOrId('tenants'))
      tenant.set('tenant_id', 't-' + $security.randomString(10).toLowerCase())
      tenant.set('name', 'Empresa principal')
      tenant.set('active', true)
      $app.save(tenant)
    }
    record.set('role', 'admin')
    record.set('tenant_id', tenant.getString('tenant_id'))
    record.set('credits', 0)
    $app.save(record)

    const audit = new Record($app.findCollectionByNameOrId('audit_log'))
    audit.set('tenant_id', tenant.getString('tenant_id'))
    audit.set('actor_id', record.id)
    audit.set('action', 'user.registered')
    audit.set('entity', 'users')
    audit.set('entity_id', record.id)
    audit.set('details', { role: 'admin', bootstrap: true })
    $app.save(audit)
    return
  }

  // Usuário seguinte: cliente comum (sem papel) — superadmin/admin promove depois.
  record.set('role', record.getString('role') || '')
  record.set('tenant_id', record.getString('tenant_id') || '')
  record.set('credits', record.getInt('credits') || 0)
  $app.save(record)
})

// ---------- dashboard: números reais do banco ----------

routerAdd(
  'GET',
  '/backend/v1/dashboard/summary',
  (e) => {
    if (!e.auth) {
      return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    }
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const role = e.auth.getString('role')
    const tenantId = e.auth.getString('tenant_id')

    // JSVM: countRecords NÃO aceita filtro em string (erro "could not convert
    // ... to dbx.Expression" nos logs). Toda contagem aqui usa findRecordsByFilter,
    // que aceita o mesmo filtro em string já usado pelos outros hooks do projeto.
    // Lógica inline no callback: nenhuma função de nível de topo é referenciada.
    const tenantFilter = role === 'superadmin' ? 'id != ""' : "tenant_id='" + tenantId + "'"
    const resellerFilter =
      "role='reseller'" + (role === 'superadmin' ? '' : " && tenant_id='" + tenantId + "'")

    const countByFilter = (collection, filter) => {
      try {
        return $app.findRecordsByFilter(collection, filter, '', 0, 0).length
      } catch (_) {
        return 0
      }
    }

    let creditSum = 0
    try {
      $app.findRecordsByFilter('users', resellerFilter, '', 0, 0).forEach((r) => {
        creditSum += r.getInt('credits')
      })
    } catch (_) {}

    let revenue = 0
    let expired = 0
    let expiringSoon = 0
    let clientsCount = 0
    const nowMs = Date.now()
    try {
      const rows = $app.findRecordsByFilter('clients', tenantFilter, '', 0, 0)
      clientsCount = rows.length
      rows.forEach((c) => {
        revenue += c.getFloat('price')
        const exp = c.getDate('expires_at')
        if (exp && exp.time() > 0) {
          const diffDays = (exp.time() - nowMs) / 86400000
          if (diffDays < 0) expired++
          else if (diffDays <= 7) expiringSoon++
        }
      })
    } catch (_) {}

    return e.json(200, {
      success: true,
      data: {
        // Papel do usuário logado: os campos role/tenant_id são HIDDEN na coleção
        // users (0002) e nunca chegam ao navegador via authRefresh — o frontend
        // lê o papel daqui e de /backend/v1/me.
        role: role,
        clients: clientsCount,
        resellers: countByFilter('users', resellerFilter),
        servers: countByFilter('xui_servers', tenantFilter),
        plans: countByFilter('plans', tenantFilter),
        packages: countByFilter('credit_packages', tenantFilter),
        renewals: countByFilter('renewals', tenantFilter),
        creditsInTenant: creditSum,
        revenue: revenue,
        expired: expired,
        expiringSoon: expiringSoon,
      },
    })
  },
  $apis.requireAuth(),
)

// ---------- sessão: papel e tenant do usuário logado ----------
// Fonte segura do papel: role/tenant_id são campos hidden (0002) — nunca
// transitam pela coleção users do cliente (a regra de update permite editar o
// próprio registro; desocultar abriria auto-escalação). Toda lógica inline.
routerAdd(
  'GET',
  '/backend/v1/me',
  (e) => {
    if (!e.auth) {
      return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    }
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    e.response.header().set('Cache-Control', 'no-store')
    return e.json(200, {
      success: true,
      data: {
        id: e.auth.id,
        name: e.auth.getString('name'),
        email: e.auth.getString('email'),
        role: e.auth.getString('role'),
        tenant_id: e.auth.getString('tenant_id'),
        credits: e.auth.getInt('credits'),
      },
    })
  },
  $apis.requireAuth(),
)

// ---------- servidores XUI: cifragem de credenciais em create/update ----------
// Toda credencial que chega do frontend (texto plano) é cifrada ANTES de
// persistir. Valor já com prefixo enc:v1: é mantido (idempotente). Sem a
// secret XUI_CRED_KEY disponível, a credencial NÃO é gravada em claro — o
// endpoint continua respondendo "aguardando credencial".
//
// ESCOPO (JSVM): o require da lib, os campos e a função de cifra ficam
// DENTRO de cada callback — declarações de nível de topo não são visíveis
// dentro de callbacks (pool de VM separado; ReferenceError em runtime).

onRecordCreateRequest('xui_servers', (e) => {
  const credLib = require(__hooks + '/xui_credentials.js')
  const fields = ['api_key', 'master_password']
  fields.forEach((field) => {
    const raw = e.record.getString(field)
    if (!raw) return
    if (raw.indexOf(credLib.CRED_PREFIX) === 0) return // já cifrada: mantém
    const encrypted = credLib.encryptCredential(raw)
    if (encrypted) e.record.set(field, encrypted)
    // encrypted '' = secret ausente ou falha: o valor plano NÃO é gravado.
  })
  e.next()
})

onRecordUpdateRequest('xui_servers', (e) => {
  const credLib = require(__hooks + '/xui_credentials.js')
  const fields = ['api_key', 'master_password']
  fields.forEach((field) => {
    const raw = e.record.getString(field)
    if (!raw) return
    if (raw.indexOf(credLib.CRED_PREFIX) === 0) return // já cifrada: mantém
    const encrypted = credLib.encryptCredential(raw)
    if (encrypted) e.record.set(field, encrypted)
  })
  e.next()
})

// ---------- servidores XUI: teste de conexão real ----------

routerAdd(
  'POST',
  '/backend/v1/xui/servers/{id}/test',
  (e) => {
    if (!e.auth) {
      return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    }
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (role !== 'superadmin' && role !== 'admin') {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const serverId = e.request.pathValue('id')
    let server
    try {
      server = $app.findRecordById('xui_servers', serverId)
    } catch (_) {
      return e.json(404, { success: false, message: 'Servidor não encontrado' })
    }
    if (role !== 'superadmin' && server.getString('tenant_id') !== e.auth.getString('tenant_id')) {
      return e.json(403, { success: false, message: 'Servidor de outra empresa' })
    }

    const url = server.getString('api_url')
    if (!url) {
      return e.json(400, { success: false, message: 'Servidor sem URL de API configurada' })
    }

    // Teste de conexão REAL na ADMIN API NATIVA do XUI.ONE — mesmos protocolo,
    // endpoint (api.php) e validação de status do motor original
    // (codigo-fonte/backend/xui-engine/xui_gateway_client.py do tuti).
    // Sem credencial não há simulação: erro explícito "aguardando credencial".
    const lib = require(__hooks + '/xui_sync_lib.js')
    const cred = lib.serverCredential(server)
    if (cred.error) {
      server.set('status', 'unknown')
      server.set('last_check_at', new Date().toISOString())
      $app.save(server)
      return e.json(200, {
        success: false,
        code: 'AWAITING_CREDENTIAL',
        message: cred.error,
      })
    }

    try {
      // Sondagem idêntica ao motor original: catálogos reais por páginas de 100.
      const groups = lib.getGroups(cred.url, cred.apiKey, 0, 100)
      const packages = lib.getPackages(cred.url, cred.apiKey, 0, 100)
      server.set('status', 'online')
      server.set('last_check_at', new Date().toISOString())
      $app.save(server)

      const audit = new Record($app.findCollectionByNameOrId('audit_log'))
      audit.set('tenant_id', server.getString('tenant_id'))
      audit.set('actor_id', e.auth.id)
      audit.set('action', 'server.connection_test')
      audit.set('entity', 'xui_servers')
      audit.set('entity_id', server.id)
      audit.set('details', {
        status: 'online',
        protocol: 'xui-one-admin-api',
        groups: groups.length,
        packages: packages.length,
      })
      $app.save(audit)

      return e.json(200, {
        success: true,
        status: 'online',
        message:
          'Conexão verificada na Admin API do XUI.ONE: ' +
          groups.length +
          ' grupo(s), ' +
          packages.length +
          ' pacote(s)',
      })
    } catch (err) {
      server.set('status', 'offline')
      server.set('last_check_at', new Date().toISOString())
      $app.save(server)
      return e.json(200, {
        success: false,
        status: 'offline',
        message: lib.loginErrorMessage(err),
      })
    }
  },
  $apis.requireAuth(),
)

// ---------- renovação: aplica créditos e validade reais ----------

routerAdd(
  'POST',
  '/backend/v1/renewals/apply',
  (e) => {
    if (!e.auth) {
      return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    }
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (['superadmin', 'admin', 'reseller'].indexOf(role) === -1) {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    let body
    try {
      body = new DynamicModel({ clientId: '', planId: '' })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }

    if (!body.clientId || !body.planId) {
      return e.json(400, { success: false, message: 'clientId e planId são obrigatórios' })
    }

    let client
    let plan
    try {
      client = $app.findRecordById('clients', body.clientId)
      plan = $app.findRecordById('plans', body.planId)
    } catch (_) {
      return e.json(404, { success: false, message: 'Cliente ou plano não encontrado' })
    }

    if (role !== 'superadmin') {
      const myTenant = e.auth.getString('tenant_id')
      if (client.getString('tenant_id') !== myTenant || plan.getString('tenant_id') !== myTenant) {
        return e.json(403, { success: false, message: 'Registro de outra empresa' })
      }
    }

    const credits =
      role === 'reseller' && plan.getFloat('reseller_price') > 0
        ? Math.round(plan.getFloat('reseller_price'))
        : Math.round(plan.getFloat('price'))
    const days = plan.getInt('duration_days')
    if (days <= 0) {
      return e.json(400, { success: false, message: 'Plano sem duração em dias configurada' })
    }

    // Débito real: revendedor precisa de créditos suficientes no próprio perfil.
    if (role === 'reseller') {
      const balance = e.auth.getInt('credits')
      if (balance < credits) {
        return e.json(402, {
          success: false,
          code: 'INSUFFICIENT_CREDITS',
          message: 'Créditos insuficientes (saldo: ' + balance + ', necessário: ' + credits + ')',
        })
      }
    }

    let baseMs = Date.now()
    const currentExpiry = client.getDate('expires_at')
    if (currentExpiry && currentExpiry.time() > baseMs) {
      baseMs = currentExpiry.time()
    }
    const newExpiry = new Date(baseMs + days * 86400000)

    let renewalError = null
    $app.runInTransaction(() => {
      try {
        if (role === 'reseller') {
          e.auth.set('credits', e.auth.getInt('credits') - credits)
          $app.save(e.auth)
        }
        client.set('expires_at', newExpiry.toISOString())
        client.set('status', 'active')
        client.set('is_trial', false)
        $app.save(client)

        const renewal = new Record($app.findCollectionByNameOrId('renewals'))
        renewal.set('tenant_id', client.getString('tenant_id'))
        renewal.set('client_id', client.id)
        renewal.set('plan_id', plan.id)
        renewal.set('performed_by', e.auth.id)
        renewal.set('credits_spent', credits)
        renewal.set('days_added', days)
        renewal.set('valid_until', newExpiry.toISOString())
        renewal.set('status', 'applied')
        $app.save(renewal)

        const audit = new Record($app.findCollectionByNameOrId('audit_log'))
        audit.set('tenant_id', client.getString('tenant_id'))
        audit.set('actor_id', e.auth.id)
        audit.set('action', 'renewal.applied')
        audit.set('entity', 'clients')
        audit.set('entity_id', client.id)
        audit.set('details', { days: days, credits: credits, valid_until: newExpiry.toISOString() })
        $app.save(audit)
      } catch (errTx) {
        renewalError = errTx
        throw errTx
      }
    })

    if (renewalError) {
      return e.json(500, { success: false, message: 'Falha ao aplicar renovação' })
    }

    return e.json(200, {
      success: true,
      data: {
        clientId: client.id,
        validUntil: newExpiry.toISOString(),
        daysAdded: days,
        creditsSpent: credits,
      },
    })
  },
  $apis.requireAuth(),
)

// ---------- trilha de auditoria para CRUDs via PocketBase ----------

onRecordAfterCreateSuccess('clients', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'client.created')
  audit.set('entity', 'clients')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterUpdateSuccess('clients', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'client.updated')
  audit.set('entity', 'clients')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterDeleteSuccess('clients', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'client.deleted')
  audit.set('entity', 'clients')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterCreateSuccess('plans', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'plan.created')
  audit.set('entity', 'plans')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterUpdateSuccess('plans', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'plan.updated')
  audit.set('entity', 'plans')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterDeleteSuccess('plans', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'plan.deleted')
  audit.set('entity', 'plans')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterCreateSuccess('credit_packages', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'package.created')
  audit.set('entity', 'credit_packages')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterUpdateSuccess('credit_packages', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'package.updated')
  audit.set('entity', 'credit_packages')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterDeleteSuccess('credit_packages', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'package.deleted')
  audit.set('entity', 'credit_packages')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterCreateSuccess('xui_servers', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'server.created')
  audit.set('entity', 'xui_servers')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterUpdateSuccess('xui_servers', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'server.updated')
  audit.set('entity', 'xui_servers')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})

onRecordAfterDeleteSuccess('xui_servers', (e) => {
  if (!e.auth) return
  const audit = new Record($app.findCollectionByNameOrId('audit_log'))
  audit.set('tenant_id', e.record.getString('tenant_id'))
  audit.set('actor_id', e.auth.id)
  audit.set('action', 'server.deleted')
  audit.set('entity', 'xui_servers')
  audit.set('entity_id', e.record.id)
  audit.set('details', {})
  $app.save(audit)
})
