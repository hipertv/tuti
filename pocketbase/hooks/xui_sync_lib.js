// Biblioteca compartilhada dos hooks de sincronização XUI (xui_sync.pb.js).
// Carregada dentro de cada callback via require(__hooks + '/xui_sync_lib.js')
// porque callbacks do JSVM rodam em pool separado (convenção deste projeto).
//
// MOTOR XUI.ONE (Admin API NATIVA — mesma que o motor original
// codigo-fonte/backend/xui-engine/xui_gateway_client.py do tuti):
//   GET {base}/api.php?api_key=...&action=...(&id=&start=&limit=)
//   Header User-Agent: Gestor-XUI/2.0
//   Sucesso: status em {STATUS_SUCCESS, SUCCESS, OK} (ou result=true)
//   Erros:   "NO KEY"/"INVALID API" -> INVALID_API_KEY
//            "STATUS_NO_PERMISSIONS" -> ACCESS_DENIED
// NÃO é o protocolo 3X-UI (POST /login + /panel/api/inbounds/list).

/** Erro com código curto da API nativa. */
function XuiApiError(code, httpStatus) {
  return { name: 'XuiApiError', message: code, httpStatus: httpStatus || 0 }
}

/** Validação de status idêntica ao motor original (STATUS_SUCCESS/SUCCESS/OK). */
function isStatusOk(status, result) {
  if (result === true) return true
  const s = String(status || '').toUpperCase()
  if (s === 'STATUS_SUCCESS' || s === 'SUCCESS' || s === 'OK' || s === 'SUCCESSFUL') return true
  return false
}

/** Traduz a resposta da Admin API em erro com código do motor original. */
function apiErrorFromPayload(payload) {
  const status = String((payload && payload.status) || '')
  const error = String((payload && payload.error) || '')
  const needle = (status + ' ' + error).toUpperCase()
  if (needle.indexOf('NO KEY') !== -1 || needle.indexOf('INVALID API') !== -1) {
    return 'INVALID_API_KEY'
  }
  if (needle.indexOf('NO_PERMISSIONS') !== -1) return 'ACCESS_DENIED'
  if (needle.indexOf('INVALID') !== -1) return 'INVALID_RESPONSE'
  return 'API_' + (status || 'ERROR')
}

/**
 * Chamada ÚNICA GET na Admin API nativa do XUI.ONE (api.php).
 * Devolve o payload validado por status; lança XuiApiError em falhas.
 * params: { id, start, limit, group_id, ... } → querystring da chamada.
 */
function xuiApi(base, apiKey, action, params) {
  const cleanBase = String(base || '').replace(/\/+$/, '')
  const qs = ['api_key=' + encodeURIComponent(apiKey), 'action=' + encodeURIComponent(action)]
  const extra = params || {}
  Object.keys(extra).forEach((k) => {
    const v = extra[k]
    if (v === undefined || v === null || v === '') return
    qs.push(encodeURIComponent(k) + '=' + encodeURIComponent(String(v)))
  })
  const res = $http.send({
    url: cleanBase + '/api.php?' + qs.join('&'),
    method: 'GET',
    headers: { 'User-Agent': 'Gestor-XUI/2.0', Accept: 'application/json' },
    timeout: 15,
  })
  if (res.statusCode < 200 || res.statusCode >= 300) {
    throw XuiApiError('HTTP_' + res.statusCode, res.statusCode)
  }
  let payload
  try {
    payload = JSON.parse(res.body)
  } catch (_) {
    throw XuiApiError('INVALID_RESPONSE', res.statusCode)
  }
  if (!isStatusOk(payload && payload.status, payload && payload.result)) {
    throw XuiApiError(apiErrorFromPayload(payload), res.statusCode)
  }
  return payload
}

/** Normaliza listas que podem vir em .data ou direto no payload. */
function payloadList(payload) {
  const d = payload && payload.data !== undefined ? payload.data : payload
  return Array.isArray(d) ? d : []
}

/** Lista de grupos (get_groups), com paginação start/limit como no motor original. */
function getGroups(base, apiKey, start, limit) {
  return payloadList(xuiApi(base, apiKey, 'get_groups', { start: start, limit: limit }))
}

/** Lista de pacotes (get_packages), com paginação start/limit. */
function getPackages(base, apiKey, start, limit) {
  return payloadList(xuiApi(base, apiKey, 'get_packages', { start: start, limit: limit }))
}

/** Detalhe do pacote de teste (get_package_trial) — null quando não configurado. */
function getPackageTrial(base, apiKey) {
  try {
    const payload = xuiApi(base, apiKey, 'get_package_trial', {})
    const d = payload && payload.data !== undefined ? payload.data : payload
    return d && typeof d === 'object' && !Array.isArray(d) ? d : null
  } catch (_) {
    return null
  }
}

/** Lista de bouquets (get_bouquets) opcionalmente filtrada por grupo. */
function getBouquets(base, apiKey, groupId, start, limit) {
  return payloadList(
    xuiApi(base, apiKey, 'get_bouquets', { group_id: groupId, start: start, limit: limit }),
  )
}

/** Lista PAGINADA de linhas/clientes (get_lines&start&limit) — catálogo real. */
function getLines(base, apiKey, start, limit) {
  return payloadList(xuiApi(base, apiKey, 'get_lines', { start: start, limit: limit }))
}

/** Lista de usuários/staff (get_users&start&limit) — usada para revendedores. */
function getUsers(base, apiKey, start, limit) {
  return payloadList(xuiApi(base, apiKey, 'get_users', { start: start, limit: limit }))
}

/** Valida credencial do servidor; devolve { error } ou { url, apiKey }.
 *  A credencial está cifrada no banco (0014) e é decifrada SOMENTE aqui,
 *  na memória, no momento do uso — nunca retornada ao frontend. */
function serverCredential(server) {
  const credLib = require(__hooks + '/xui_credentials.js')
  const url = server.getString('api_url')
  if (!url) return { error: 'Servidor sem URL de API configurada' }
  const apiKey = credLib.decryptCredential(server.getString('api_key'))
  if (!apiKey) {
    return {
      error:
        'Servidor aguardando credencial de API (api_key da Admin API XUI.ONE). Nada foi executado.',
    }
  }
  return { url: url.replace(/\/+$/, ''), apiKey: apiKey }
}

/** Mensagens de erro em PT-BR a partir do código curto do motor XUI.ONE. */
function loginErrorMessage(err) {
  const code = err && err.message ? String(err.message) : 'erro de rede'
  const map = {
    INVALID_API_KEY: 'Chave de API inválida ou sem permissão na Admin API do painel XUI.ONE',
    ACCESS_DENIED: 'A Admin API recusou a operação para esta chave (sem permissões)',
    INVALID_RESPONSE: 'Painel respondeu em formato inesperado para a Admin API',
    HTTP_401: 'Credencial recusada pelo painel (api_key inválida)',
    HTTP_403: 'Painel recusou o acesso (IP bloqueado ou Cloudflare)',
    HTTP_404: 'Endpoint api.php não encontrado neste painel (verifique a URL da API)',
  }
  if (map[code]) return map[code]
  if (code.indexOf('HTTP_') === 0) return 'Painel respondeu com status HTTP ' + code.slice(5)
  if (code.indexOf('API_') === 0) return 'Admin API recusou a chamada: ' + code.slice(4)
  return 'Falha de comunicação com o painel XUI.ONE: ' + code
}

/** Registro de auditoria padronizado (best-effort). */
function auditLog(app, tenantId, actorId, action, entity, entityId, details) {
  try {
    const audit = new Record(app.findCollectionByNameOrId('audit_log'))
    audit.set('tenant_id', tenantId)
    audit.set('actor_id', actorId)
    audit.set('action', action)
    audit.set('entity', entity)
    audit.set('entity_id', entityId)
    audit.set('details', details || {})
    app.save(audit)
  } catch (_) {}
}

module.exports = {
  xuiApi,
  getGroups,
  getPackages,
  getPackageTrial,
  getBouquets,
  getLines,
  getUsers,
  serverCredential,
  loginErrorMessage,
  auditLog,
}
