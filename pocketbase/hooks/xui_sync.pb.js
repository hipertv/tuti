// Gestor XUI — sincronização e importação REAL via Admin API NATIVA do XUI.ONE.
// MOTOR ORIGINAL: codigo-fonte/backend/xui-engine/xui_gateway_client.py (tuti).
//   GET {base}/api.php?api_key=...&action=...(&id=&start=&limit=)
//   User-Agent: Gestor-XUI/2.0 — status STATUS_SUCCESS/SUCCESS/OK.
// Rotas sob /backend/v1/ sem colidir com gestor_xui.pb.js (test) e xui_panels.pb.js.
// Nada simulado: cada item importado nasce de uma chamada real ao painel.
// Importação em LOTES: o frontend chama com ?offset=N e a barra de progresso
// reflete o número de itens efetivamente processados por chamada (progresso real,
// não simulado). Callbacks do JSVM rodam em pool separado: helpers via require.

// ---------- POST /backend/v1/xui/servers/{id}/sync ----------
// Sincronização REAL: valida a api_key com get_groups (mesma checagem de
// user_info/get_groups do motor original) e devolve os contadores do painel.

routerAdd(
  'POST',
  '/backend/v1/xui/servers/{id}/sync',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (role !== 'superadmin' && role !== 'admin') {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const lib = require(__hooks + '/xui_sync_lib.js')
    let server
    try {
      server = $app.findRecordById('xui_servers', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Servidor não encontrado' })
    }
    if (role !== 'superadmin' && server.getString('tenant_id') !== e.auth.getString('tenant_id')) {
      return e.json(403, { success: false, message: 'Servidor de outra empresa' })
    }

    const cred = lib.serverCredential(server)
    if (cred.error) {
      server.set('status', 'unknown')
      server.set('last_check_at', new Date().toISOString())
      $app.save(server)
      return e.json(200, { success: false, code: 'AWAITING_CREDENTIAL', message: cred.error })
    }

    try {
      // Mesma sondagem do motor original: catálogo por páginas de 100.
      const groups = lib.getGroups(cred.url, cred.apiKey, 0, 100)
      const packages = lib.getPackages(cred.url, cred.apiKey, 0, 100)
      const bouquets = lib.getBouquets(cred.url, cred.apiKey, '', 0, 100)

      server.set('status', 'online')
      server.set('last_sync_at', new Date().toISOString())
      server.set('last_check_at', new Date().toISOString())
      $app.save(server)
      lib.auditLog(
        $app,
        server.getString('tenant_id'),
        e.auth.id,
        'server.synced',
        'xui_servers',
        server.id,
        {
          groups: groups.length,
          packages: packages.length,
          bouquets: bouquets.length,
        },
      )

      return e.json(200, {
        success: true,
        message:
          'Sincronização concluída: ' +
          groups.length +
          ' grupo(s), ' +
          packages.length +
          ' pacote(s), ' +
          bouquets.length +
          ' bouquet(s) no painel',
        data: {
          status: 'online',
          inbounds: groups.length,
          totalClients: bouquets.length,
        },
      })
    } catch (err) {
      server.set('status', 'offline')
      server.set('last_check_at', new Date().toISOString())
      $app.save(server)
      return e.json(200, { success: false, message: lib.loginErrorMessage(err) })
    }
  },
  $apis.requireAuth(),
)

// ---------- POST /backend/v1/xui/servers/{id}/import-clients ----------
// Importação REAL paginada por lote: body { offset, limit, resellerId }.
// Fonte: get_lines (linhas/clientes do painel XUI.ONE), mesma fonte e mesma
// paginação (start/limit) do motor original. Cada chamada processa apenas
// `limit` linhas, grava na coleção clients com server_id/reseller_id/tenant_id
// e devolve o próximo offset — o frontend repete até hasMore=false.

routerAdd(
  'POST',
  '/backend/v1/xui/servers/{id}/import-clients',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (role !== 'superadmin' && role !== 'admin') {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const lib = require(__hooks + '/xui_sync_lib.js')
    let server
    try {
      server = $app.findRecordById('xui_servers', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Servidor não encontrado' })
    }
    if (role !== 'superadmin' && server.getString('tenant_id') !== e.auth.getString('tenant_id')) {
      return e.json(403, { success: false, message: 'Servidor de outra empresa' })
    }

    let body
    try {
      body = new DynamicModel({ offset: 0, limit: 25, resellerId: '' })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }
    const offset = Math.max(0, Math.floor(Number(body.offset) || 0))
    const limit = Math.min(200, Math.max(1, Math.floor(Number(body.limit) || 25)))
    const resellerId = String(body.resellerId || '')

    let reseller = null
    if (resellerId) {
      try {
        reseller = $app.findRecordById('_pb_users_auth_', resellerId)
        if (
          role !== 'superadmin' &&
          reseller.getString('tenant_id') !== e.auth.getString('tenant_id')
        ) {
          return e.json(403, { success: false, message: 'Revendedor de outra empresa' })
        }
      } catch (_) {
        return e.json(404, { success: false, message: 'Revendedor não encontrado' })
      }
    }

    const cred = lib.serverCredential(server)
    if (cred.error) {
      return e.json(200, { success: false, code: 'AWAITING_CREDENTIAL', message: cred.error })
    }

    // Catálogo real do painel: get_lines com paginação start/limit.
    const page = lib.getLines(cred.url, cred.apiKey, offset, limit)

    const clientsCol = $app.findCollectionByNameOrId('clients')
    const errors = []
    let created = 0
    let updated = 0

    page.forEach((line) => {
      try {
        const username = String(line.username || line.user || '').trim()
        if (!username) return
        let client = null
        try {
          client = $app.findFirstRecordByFilter(
            'clients',
            "tenant_id='" + e.auth.getString('tenant_id') + "' && username='" + username + "'",
          )
        } catch (_) {
          client = null
        }
        // XUI.ONE devolve exp_date em segundos.
        const expSec = Number(line.exp_date || 0)
        const expiresAt = expSec > 0 ? new Date(expSec * 1000).toISOString() : null
        const admin = line.admin_enabled === undefined ? true : Boolean(line.admin_enabled)
        const active = line.enabled === undefined ? admin : Boolean(line.enabled)
        if (client) {
          if (!client.getString('server_id')) client.set('server_id', server.id)
          if (reseller && !client.getString('reseller_id')) client.set('reseller_id', reseller.id)
          client.set('remote_id', String(line.id || client.getString('remote_id') || ''))
          if (expiresAt) client.set('expires_at', expiresAt)
          client.set('status', active ? 'active' : 'suspended')
          $app.save(client)
          updated++
        } else {
          const nc = new Record(clientsCol)
          nc.set('tenant_id', e.auth.getString('tenant_id'))
          nc.set('name', username)
          nc.set('username', username)
          nc.set('owner_id', e.auth.id)
          if (reseller) nc.set('reseller_id', reseller.id)
          nc.set('server_id', server.id)
          nc.set('remote_id', String(line.id || ''))
          nc.set('max_connections', Number(line.max_connections || 0))
          nc.set('status', active ? 'active' : 'suspended')
          nc.set('is_trial', Boolean(line.is_trial || false))
          if (expiresAt) nc.set('expires_at', expiresAt)
          $app.save(nc)
          created++
        }
      } catch (errItem) {
        errors.push(
          'linha ' +
            (line.username || line.id || '?') +
            ': ' +
            (errItem && errItem.message ? errItem.message : 'erro'),
        )
      }
    })

    const nextOffset = offset + page.length
    // Catálogo completo: a página veio menor que o limite pedido.
    const hasMore = page.length >= limit

    if (offset === 0 || !hasMore) {
      server.set('last_sync_at', new Date().toISOString())
      server.set('status', 'online')
      server.set('last_check_at', new Date().toISOString())
      $app.save(server)
    }
    if (!hasMore) {
      lib.auditLog(
        $app,
        server.getString('tenant_id'),
        e.auth.id,
        'server.clients_imported',
        'xui_servers',
        server.id,
        { processed: nextOffset, created: created, updated: updated },
      )
    }

    return e.json(200, {
      success: errors.length === 0,
      message:
        'Lote processado: ' +
        page.length +
        ' linha(s) a partir do offset ' +
        offset +
        (errors.length > 0 ? ' (' + errors.length + ' com erro)' : ''),
      data: {
        total: nextOffset + (hasMore ? 1 : 0) * limit,
        offset: offset,
        nextOffset: nextOffset,
        hasMore: hasMore,
        processedThisBatch: page.length,
        created: created,
        updated: updated,
        errors: errors.slice(0, 10),
      },
    })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)

// ---------- POST /backend/v1/xui/servers/{id}/import-resellers ----------
// Importa usuários do painel (get_users, role=admin) como revendedores —
// mesma fonte do motor original. Senha forte gerada no servidor; devolvida
// UMA vez na resposta (nunca gravada em claro no banco nem em log).

routerAdd(
  'POST',
  '/backend/v1/xui/servers/{id}/import-resellers',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (role !== 'superadmin' && role !== 'admin') {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const lib = require(__hooks + '/xui_sync_lib.js')
    let server
    try {
      server = $app.findRecordById('xui_servers', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Servidor não encontrado' })
    }
    if (role !== 'superadmin' && server.getString('tenant_id') !== e.auth.getString('tenant_id')) {
      return e.json(403, { success: false, message: 'Servidor de outra empresa' })
    }

    const cred = lib.serverCredential(server)
    if (cred.error) {
      return e.json(200, { success: false, code: 'AWAITING_CREDENTIAL', message: cred.error })
    }

    // Catálogo real: get_users (staff) paginado — mesma fonte do motor original.
    const users = lib.getUsers(cred.url, cred.apiKey, 0, 100)
    const found = users
      .filter((u) => {
        const r = String(u.role || u.reseller || '').toLowerCase()
        return r === 'admin' || r === 'reseller' || r === 'true'
      })
      .map((u) => ({
        username: String(u.username || u.user || '').trim(),
        email: String(u.email || '').trim(),
      }))
      .filter((u) => u.username)

    if (found.length === 0) {
      return e.json(200, {
        success: true,
        message:
          'Nenhum revendedor identificável no painel (get_users sem usuários de revenda). Nada foi importado.',
        data: { created: 0, skipped: 0, passwords: {} },
      })
    }

    const usersCol = $app.findCollectionByNameOrId('_pb_users_auth_')
    let created = 0
    let skipped = 0
    const passwords = {}
    found.forEach((a) => {
      const uname = (a.username || '').trim()
      if (!uname) {
        skipped++
        return
      }
      const email = a.email || uname + '@xui.local'
      try {
        $app.findFirstRecordByFilter('users', "email='" + email + "'")
        skipped++
        return
      } catch (_) {}
      try {
        $app.findFirstRecordByFilter('users', "username='" + uname + "'")
        skipped++
        return
      } catch (_) {}
      const pwd = $security.randomString(12)
      const u = new Record(usersCol)
      u.set('name', uname)
      u.set('email', email)
      u.set('password', pwd)
      u.set('passwordConfirm', pwd)
      u.set('role', 'reseller')
      u.set('tenant_id', e.auth.getString('tenant_id'))
      u.set('credits', 0)
      $app.save(u)
      passwords[u.id] = pwd
      created++
    })

    lib.auditLog(
      $app,
      server.getString('tenant_id'),
      e.auth.id,
      'server.resellers_imported',
      'xui_servers',
      server.id,
      { created: created, skipped: skipped },
    )

    return e.json(200, {
      success: true,
      message:
        'Importação de revendedores concluída: ' +
        created +
        ' criado(s), ' +
        skipped +
        ' já existente(s)',
      data: { created: created, skipped: skipped, passwords: passwords },
    })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)

// ---------- POST /backend/v1/xui/servers/{id}/import-plans ----------
// Um plano por pacote do painel (get_packages — nome, duração e conexões
// reais), mesma fonte do motor original.

routerAdd(
  'POST',
  '/backend/v1/xui/servers/{id}/import-plans',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (role !== 'superadmin' && role !== 'admin') {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const lib = require(__hooks + '/xui_sync_lib.js')
    let server
    try {
      server = $app.findRecordById('xui_servers', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Servidor não encontrado' })
    }
    if (role !== 'superadmin' && server.getString('tenant_id') !== e.auth.getString('tenant_id')) {
      return e.json(403, { success: false, message: 'Servidor de outra empresa' })
    }

    const cred = lib.serverCredential(server)
    if (cred.error) {
      return e.json(200, { success: false, code: 'AWAITING_CREDENTIAL', message: cred.error })
    }

    const packages = lib.getPackages(cred.url, cred.apiKey, 0, 100)

    const plansCol = $app.findCollectionByNameOrId('plans')
    let created = 0
    let updated = 0
    packages.forEach((pkg, i) => {
      const name = String(pkg.package_name || pkg.name || '').trim()
      if (!name) return
      // XUI.ONE devolve duração em dias (is_sub_line/country/credits variam por
      // versão); o campo efetivo de dias é duration/days.
      const days = Number(pkg.duration || pkg.days || 0)
      const conns = Number(pkg.connections || pkg.max_connections || 0)
      let plan = null
      try {
        plan = $app.findFirstRecordByFilter(
          'plans',
          "tenant_id='" + e.auth.getString('tenant_id') + "' && name='" + name + "'",
        )
      } catch (_) {
        plan = null
      }
      if (plan) {
        if (!plan.getString('server_id')) plan.set('server_id', server.id)
        if (days > 0) plan.set('duration_days', Math.round(days))
        $app.save(plan)
        updated++
      } else {
        const np = new Record(plansCol)
        np.set('tenant_id', e.auth.getString('tenant_id'))
        np.set('name', name)
        np.set(
          'description',
          'Importado do painel XUI.ONE (pacote ' +
            (pkg.id || i) +
            (conns ? ', ' + conns + ' conexões' : '') +
            ')',
        )
        np.set('server_id', server.id)
        np.set('kind', 'default')
        np.set('active', true)
        np.set('display_order', i)
        if (days > 0) np.set('duration_days', Math.round(days))
        $app.save(np)
        created++
      }
    })

    lib.auditLog(
      $app,
      server.getString('tenant_id'),
      e.auth.id,
      'server.plans_imported',
      'xui_servers',
      server.id,
      {
        created: created,
        updated: updated,
      },
    )

    return e.json(200, {
      success: true,
      message:
        'Importação de planos concluída: ' + created + ' criado(s), ' + updated + ' atualizado(s)',
      data: { created: created, updated: updated },
    })
  },
  $apis.requireAuth(),
)

// ---------- POST /backend/v1/xui/servers/{id}/generate-trial ----------
// Teste rápido REAL: cria uma linha com o pacote de teste do painel
// (get_package_trial → create_line), mesmo fluxo do motor original. Sem
// pacote de teste configurado no painel, erro explícito (nada simulado).

routerAdd(
  'POST',
  '/backend/v1/xui/servers/{id}/generate-trial',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (role !== 'superadmin' && role !== 'admin') {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const lib = require(__hooks + '/xui_sync_lib.js')
    let server
    try {
      server = $app.findRecordById('xui_servers', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Servidor não encontrado' })
    }
    if (role !== 'superadmin' && server.getString('tenant_id') !== e.auth.getString('tenant_id')) {
      return e.json(403, { success: false, message: 'Servidor de outra empresa' })
    }

    const cred = lib.serverCredential(server)
    if (cred.error) {
      return e.json(200, { success: false, code: 'AWAITING_CREDENTIAL', message: cred.error })
    }

    // Mesmo fluxo do motor original: primeiro o pacote de teste do painel.
    const trial = lib.getPackageTrial(cred.url, cred.apiKey)
    if (!trial || !trial.id) {
      return e.json(200, {
        success: false,
        message:
          'Painel sem pacote de teste configurado (get_package_trial vazio). Nada foi criado.',
      })
    }

    const trialUser = 'teste_' + $security.randomString(8).toLowerCase()
    const groups = lib.getGroups(cred.url, cred.apiKey, 0, 1)
    if (!groups.length || !groups[0].id) {
      return e.json(200, { success: false, message: 'Painel sem grupos configurados' })
    }
    const bouquet = lib.getBouquets(cred.url, cred.apiKey, String(groups[0].id), 0, 1)
    if (!bouquet.length || !bouquet[0].id) {
      return e.json(200, { success: false, message: 'Painel sem bouquets no grupo principal' })
    }

    try {
      lib.xuiApi(cred.url, cred.apiKey, 'create_line', {
        username: trialUser,
        password: $security.randomString(8).toLowerCase(),
        package: trial.id,
        bouquet: String(bouquet[0].id),
        exp_date: Math.floor(Date.now() / 1000) + 3600,
      })
    } catch (errAdd) {
      return e.json(200, {
        success: false,
        message:
          'Falha ao criar teste no painel: ' + (errAdd && errAdd.message ? errAdd.message : 'erro'),
      })
    }

    // Registra o teste na base local (status trial, expira em 1h).
    try {
      const clientsCol = $app.findCollectionByNameOrId('clients')
      const nc = new Record(clientsCol)
      nc.set('tenant_id', e.auth.getString('tenant_id'))
      nc.set('name', 'Teste rápido ' + trialUser)
      nc.set('username', trialUser)
      nc.set('owner_id', e.auth.id)
      nc.set('server_id', server.id)
      nc.set('status', 'trial')
      nc.set('is_trial', true)
      nc.set('expires_at', new Date(Date.now() + 3600000).toISOString())
      nc.set('notes', 'Teste rápido gerado automaticamente via pacote de teste do painel (1h)')
      $app.save(nc)
    } catch (_) {}

    lib.auditLog(
      $app,
      server.getString('tenant_id'),
      e.auth.id,
      'server.trial_generated',
      'xui_servers',
      server.id,
      {
        trialUser: trialUser,
        trialPackageId: trial.id,
      },
    )

    return e.json(200, {
      success: true,
      message: 'Teste rápido gerado: linha ' + trialUser + ' (pacote de teste do painel, 1h)',
      data: { trialUser: trialUser, trialPackageId: trial.id },
    })
  },
  $apis.requireAuth(),
)

// ---------- POST /backend/v1/xui/servers/{id}/renew-remote ----------
// Renovação REAL no painel XUI.ONE (get_line → edit_line estendendo exp_date
// em segundos). Débito de créditos continua no hook existente
// /backend/v1/renewals/apply (dono da lógica; este endpoint não duplica débito).

routerAdd(
  'POST',
  '/backend/v1/xui/servers/{id}/renew-remote',
  (e) => {
    if (!e.auth) return e.json(401, { success: false, message: 'Autenticação obrigatória' })
    if (e.auth.collection().name !== 'users') {
      return e.json(403, { success: false, message: 'Acesso restrito' })
    }
    const role = e.auth.getString('role')
    if (role !== 'superadmin' && role !== 'admin') {
      return e.json(403, { success: false, message: 'Permissão insuficiente para esta operação' })
    }
    e.response.header().set('Cache-Control', 'no-store')

    const lib = require(__hooks + '/xui_sync_lib.js')
    let server
    try {
      server = $app.findRecordById('xui_servers', e.request.pathValue('id'))
    } catch (_) {
      return e.json(404, { success: false, message: 'Servidor não encontrado' })
    }
    if (role !== 'superadmin' && server.getString('tenant_id') !== e.auth.getString('tenant_id')) {
      return e.json(403, { success: false, message: 'Servidor de outra empresa' })
    }

    let body
    try {
      body = new DynamicModel({ remoteId: '', days: 0 })
      e.bindBody(body)
    } catch (_) {
      return e.json(400, { success: false, message: 'Payload inválido' })
    }
    const remoteId = String(body.remoteId || '')
    const days = Math.max(1, Math.floor(Number(body.days) || 0))
    if (!remoteId) {
      return e.json(400, {
        success: false,
        message: 'Identificador do cliente no painel é obrigatório',
      })
    }

    const cred = lib.serverCredential(server)
    if (cred.error) {
      return e.json(200, { success: false, code: 'AWAITING_CREDENTIAL', message: cred.error })
    }

    // Mesmo fluxo do motor original: lê a linha, estende exp_date, grava.
    let line = null
    try {
      const payload = lib.xuiApi(cred.url, cred.apiKey, 'get_line', { id: remoteId })
      const d = payload && payload.data !== undefined ? payload.data : payload
      line = d && typeof d === 'object' && !Array.isArray(d) ? d : null
    } catch (errGet) {
      return e.json(200, {
        success: false,
        message:
          'Falha ao ler a linha no painel: ' + (errGet && errGet.message ? errGet.message : 'erro'),
      })
    }
    if (!line || !line.id) {
      return e.json(200, { success: false, message: 'Cliente remoto não encontrado no painel' })
    }

    const nowSec = Math.floor(Date.now() / 1000)
    const current = Number(line.exp_date || 0)
    const base = current > nowSec ? current : nowSec
    const newExp = base + days * 86400

    try {
      lib.xuiApi(cred.url, cred.apiKey, 'edit_line', { id: line.id, exp_date: newExp })
    } catch (errUpd) {
      return e.json(200, {
        success: false,
        message:
          'Falha ao atualizar cliente no painel: ' +
          (errUpd && errUpd.message ? errUpd.message : 'erro'),
      })
    }

    lib.auditLog(
      $app,
      server.getString('tenant_id'),
      e.auth.id,
      'server.remote_renewed',
      'xui_servers',
      server.id,
      {
        remoteId: remoteId,
        days: days,
        newExpDate: newExp,
      },
    )

    return e.json(200, {
      success: true,
      message: 'Renovação aplicada no painel (' + days + ' dia(s), exp_date ' + newExp + ')',
      data: { days: days, exp_date: newExp },
    })
  },
  $apis.requireAuth(),
  $apis.bodyLimit(65536),
)
