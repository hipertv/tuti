/// <reference path="../pb_data/types.d.ts" />
/**
 * Atendimento multiagentes — vendas/suporte/financeiro.
 * Resposta em uma chamada única (não streaming).
 *
 * LLM: usa o helper aiLlmChat (ai_llm_common.pb.js) — chave própria
 * cadastrada em Motores IA prevalece; sem chave, responde pelo gateway
 * nativo do Skip Cloud. O prompt de sistema é o NÚCLEO A ATUALIZA
 * (ai_atendente_aatualiza.pb.js): identidade, saudação por horário,
 * busca do cliente real e ferramentas (Pix de créditos, teste, pagamento).
 * Um prompt customizado em ai_settings (vendas_system_prompt etc.) é
 * anexado como extra — o núcleo continua valendo.
 *
 * ATENÇÃO (JSVM): todo o código declarado neste arquivo fica DENTRO dos
 * callbacks — declarações top-level não são visíveis dentro deles.
 */

routerAdd('POST', '/backend/v1/atendimento/chat', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao aguardando validacao'
  })

  const authRecord = c.auth
  if (!authRecord) return c.json(401, { success: false, message: 'Não autorizado' })

  const AI_ATD_VALID_AGENTS = ['vendas-atendente', 'suporte-atendente', 'financeiro-atendente']

  const AI_ATD_PROMPT_FIELD = {
    'vendas-atendente': 'vendas_system_prompt',
    'suporte-atendente': 'suporte_system_prompt',
    'financeiro-atendente': 'financeiro_system_prompt',
  }

  let body = {}
  try {
    body = c.requestInfo().body || {}
  } catch (_) {}

  const message = String(body.message || '').trim()
  if (!message) return c.json(400, { success: false, message: 'A mensagem é obrigatória.' })

  const convId = String(body.conversation_id || '').trim()
  const contactId = String(body.contact_id || '').trim()
  const contactName = String(body.contact_name || '').trim()
  const contactWhats = String(body.contact_whatsapp || '').trim()

  // 1. Localizar ou criar a conversa
  let conv = null
  if (convId) {
    try {
      conv = $app.findRecordById('agent_conversations', convId)
    } catch (_) {}
  }
  if (!conv && (contactId || contactWhats)) {
    const filter = contactWhats
      ? `contact_whatsapp = '${String(contactWhats).replace(/'/g, "''")}' && status != 'CLOSED'`
      : `contact_id = '${String(contactId).replace(/'/g, "''")}' && status != 'CLOSED'`
    try {
      conv = $app.findFirstRecordByFilter('agent_conversations', filter)
    } catch (_) {}
  }
  if (!conv) {
    const col = $app.findCollectionByNameOrId('agent_conversations')
    conv = new Record(col)
    conv.set('contact_id', contactId || 'c_' + Date.now())
    conv.set('status', 'OPEN')
    conv.set('unread_count', 0)
  }

  const isFirstTurn = !conv.getString('last_message_at')
  const requestedAgent = String(body.agent_slug || '').trim()
  const agentSlug =
    AI_ATD_VALID_AGENTS.indexOf(requestedAgent) !== -1
      ? requestedAgent
      : conv.getString('agent_slug') || 'vendas-atendente'

  // 2. Contexto do contato (cliente vinculado, se houver)
  let contact = null
  const cid = conv.getString('contact_id')
  if (cid && cid.indexOf('c_') !== 0) {
    try {
      contact = $app.findRecordById('contacts', cid)
    } catch (_) {}
  }

  conv.set(
    'contact_name',
    contact
      ? contact.getString('name')
      : contactName || conv.getString('contact_name') || 'Contato',
  )
  conv.set(
    'contact_whatsapp',
    contact
      ? contact.getString('whatsapp')
      : contactWhats || conv.getString('contact_whatsapp') || '',
  )
  conv.set('agent_slug', agentSlug)
  conv.set('last_message_at', new Date().toISOString())
  $app.save(conv)

  // 3. Salvar a mensagem do contato
  try {
    const col = $app.findCollectionByNameOrId('agent_messages')
    const m = new Record(col)
    m.set('conversation_id', conv.id)
    m.set('role', 'user')
    m.set('content', message)
    m.set('kind', 'TEXT')
    m.set('author_name', conv.getString('contact_name'))
    $app.save(m)
  } catch (_) {}

  // 4. Montar o histórico da conversa (últimas 12 mensagens) e acionar o LLM
  let history = []
  try {
    const rows = $app.findRecordsByFilter(
      'agent_messages',
      `conversation_id = '${conv.id}' && role = 'assistant' || conversation_id = '${conv.id}' && role = 'human_agent'`,
      '-created',
      12,
      0,
    )
    for (const r of rows) {
      const content = String(r.getString('content') || '').trim()
      if (content) history.push({ role: 'assistant', content: content })
    }
    history.reverse()
  } catch (_) {}

  // NÚCLEO A ATUALIZA: pipeline com ferramentas reais (busca do cliente, Pix,
  // teste, verificação de pagamento). Prompt customizado do operador entra
  // como extra — o núcleo (identidade A ATUALIZA) continua valendo.
  let extra = ''
  try {
    const s = $app.findFirstRecordByFilter('ai_settings', "id != ''")
    const field = AI_ATD_PROMPT_FIELD[agentSlug] || 'vendas_system_prompt'
    const custom = s ? String(s.getString(field) || '').trim() : ''
    if (custom && custom.indexOf('ATENDENTE OFICIAL da operação') === -1) {
      extra = 'INSTRUÇÕES COMPLEMENTARES DO OPERADOR:\n' + custom
    }
  } catch (_) {}

  const atd = aiAaHandleMessage({
    agentSlug: agentSlug,
    message: message,
    history: isFirstTurn
      ? [
          {
            role: 'user',
            content:
              'Contexto do contato (se a pessoa ainda não se apresentou, pergunte o nome): ' +
              JSON.stringify({
                nome: conv.getString('contact_name'),
                whatsapp: conv.getString('contact_whatsapp'),
              }),
          },
        ]
      : history,
    extraSystem: extra,
  })
  if (!atd.ok) {
    return c.json(503, {
      success: false,
      message: 'Falha ao gerar a resposta de IA: ' + (atd.error || 'erro desconhecido'),
    })
  }

  const reply = String(atd.reply || '').trim()
  const isHandoff = atd.handoff === true

  // 5. Salvar a resposta do assistente
  try {
    const col = $app.findCollectionByNameOrId('agent_messages')
    const m = new Record(col)
    m.set('conversation_id', conv.id)
    m.set('role', 'assistant')
    m.set('content', reply)
    m.set('kind', 'TEXT')
    m.set('author_name', agentSlug)
    $app.save(m)
  } catch (_) {}

  // 6. Handoff para humano
  if (isHandoff) {
    try {
      const convRec = $app.findRecordById('agent_conversations', conv.id)
      convRec.set('status', 'HANDOFF_HUMAN')
      $app.save(convRec)
    } catch (_) {}
  }

  try {
    const auditCol = $app.findCollectionByNameOrId('audit_logs')
    const audit = new Record(auditCol)
    audit.set('author', authRecord.getString('email') || 'Admin')
    audit.set('action', 'AI_AGENT_REPLY')
    audit.set('target', agentSlug + ' → ' + conv.getString('contact_name'))
    audit.set(
      'details',
      'Resposta gerada pelo motor ' +
        ((atd.motor && atd.motor.provider) || 'NATIVO') +
        ' (modelo ' +
        ((atd.motor && atd.motor.model) || '?') +
        ')' +
        (atd.tool ? ' — ferramenta ' + (atd.tool.ok ? 'executada' : 'com erro') : '') +
        '.',
    )
    audit.set('result', 'SUCCESS')
    $app.save(audit)
  } catch (_) {}

  return c.json(200, {
    success: true,
    conversation_id: conv.id,
    agent_slug: agentSlug,
    reply: reply,
    handoff: isHandoff,
    status: isHandoff ? 'HANDOFF_HUMAN' : conv.getString('status'),
    tool: atd.tool || null,
    motor: atd.motor || { provider: 'NATIVO', model: '?' },
  })
})

// Lista conversas do inbox (para a tela Atendimento)
routerAdd('GET', '/backend/v1/atendimento/conversations', (c) => {
  const { aiLlmChat } = require(__hooks + '/ai_llm_common.js');


  // Protecao administrativa de homologacao.
  if (!c.auth) {
    return c.json(401, {
      success: false,
      message: 'Autenticacao obrigatoria'
    })
  }

  if (
    c.auth.collection().name !== 'users' ||
    c.auth.id !== "u4xy37nvq6o4gpz"
  ) {
    return c.json(403, {
      success: false,
      message: 'Acesso administrativo obrigatorio'
    })
  }

  if (!c.auth) return c.json(401, { success: false, message: 'Não autorizado' })
  const records = $app.findRecordsByFilter(
    'agent_conversations',
    "id != ''",
    '-last_message_at',
    100,
    0,
  )
  const out = []
  for (const r of records) {
    out.push({
      id: r.id,
      contact_id: r.getString('contact_id'),
      contact_name: r.getString('contact_name'),
      contact_whatsapp: r.getString('contact_whatsapp'),
      agent_slug: r.getString('agent_slug'),
      status: r.getString('status'),
      unread_count: r.getInt('unread_count'),
      last_message_at: r.getString('last_message_at'),
    })
  }
  return c.json(200, { success: true, conversations: out })
})

// Marcar conversa como lida
routerAdd('POST', '/backend/v1/atendimento/mark-read', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao aguardando validacao'
  })

  if (!c.auth) return c.json(401, { success: false, message: 'Não autorizado' })
  let body = {}
  try {
    body = c.requestInfo().body || {}
  } catch (_) {}
  const convId = String(body.conversation_id || '').trim()
  try {
    const conv = $app.findRecordById('agent_conversations', convId)
    conv.set('unread_count', 0)
    $app.save(conv)
    return c.json(200, { success: true })
  } catch (_) {
    return c.json(404, { success: false, message: 'Conversa não encontrada.' })
  }
})
