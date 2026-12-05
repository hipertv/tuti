/// <reference path="../pb_data/types.d.ts" />
/**
 * Automações pela Evolution API — webhook de mensagens + envio de templates
 */

routerAdd('POST', '/backend/v1/webhooks/evolution', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao aguardando validacao'
  })

  let body = {}
  try {
    body = c.requestInfo().body || {}
  } catch (_) {}

  const data = body.data || {}
  const key = data.key || {}
  const remoteJid = String(key.remoteJid || '')
  if (!remoteJid || key.fromMe === true) {
    return c.json(200, { success: true, ignored: true })
  }

  const phone = remoteJid.split('@')[0]
  const msg = data.message || {}
  const text = String(
    msg.conversation ||
      (msg.extendedTextMessage ? msg.extendedTextMessage.text : '') ||
      (msg.imageMessage ? msg.imageMessage.caption : '') ||
      '',
  ).trim()

  const esc = String(phone).replace(/'/g, "''")

  // 1. Localizar ou criar a conversa
  let conv = null
  try {
    conv = $app.findFirstRecordByFilter(
      'agent_conversations',
      `contact_whatsapp = '${esc}' && status != 'CLOSED'`,
    )
  } catch (_) {}

  if (!conv) {
    const col = $app.findCollectionByNameOrId('agent_conversations')
    conv = new Record(col)
    conv.set('contact_id', 'wpp_' + phone)
    conv.set('contact_name', String(data.pushName || phone))
    conv.set('contact_whatsapp', phone)
    conv.set('agent_slug', 'vendas-atendente')
    conv.set('status', 'OPEN')
    conv.set('unread_count', 0)
  }
  conv.set('last_message_at', new Date().toISOString())
  conv.set('unread_count', conv.getInt('unread_count') + 1)
  $app.save(conv)

  // 2. Salvar a mensagem recebida
  try {
    const mcol = $app.findCollectionByNameOrId('agent_messages')
    const m = new Record(mcol)
    m.set('conversation_id', conv.id)
    m.set('role', 'user')
    m.set('content', text || '(mensagem de mídia recebida)')
    m.set('kind', 'TEXT')
    m.set('author_name', String(data.pushName || phone))
    $app.save(m)
  } catch (_) {}

  // 3. Resposta automática — PIPELINE A ATUALIZA (núcleo com ferramentas reais)
  let reply = ''
  const agentSlug = conv.getString('agent_slug') || 'vendas-atendente'
  let aaErr = ''
  try {
    const history = []
    try {
      const past = $app.findRecordsByFilter(
        'agent_messages',
        "conversation_id = '" + conv.id + "'",
        '-created',
        12,
        0,
      )
      for (let i = past.length - 1; i >= 0; i--) {
        history.push({ role: past[i].getString('role'), content: past[i].getString('content') })
      }
    } catch (_) {}
    // A mensagem atual já foi salva — tira-a do histórico para não duplicar.
    if (history.length && history[history.length - 1].role === 'user') history.pop()

    const aa = aiAaHandleMessage({
      agentSlug: agentSlug,
      message: text || 'O contato enviou uma mídia pelo WhatsApp.',
      history: history,
      extraSystem:
        'CANAL: WhatsApp. O nome do contato no WhatsApp é "' +
        String(data.pushName || phone) +
        '" (use se a pessoa ainda não se apresentou). Seja objetivo — mensagens curtas.',
    })
    if (aa.ok) reply = String(aa.reply || '').trim()
    else aaErr = String(aa.error || '')
  } catch (err) {
    aaErr = err.message || String(err)
    console.log('[evolution webhook] pipeline A ATUALIZA falhou: ' + aaErr)
  }

  // 4. Enviar a resposta de volta no WhatsApp
  let replied = false
  if (reply) {
    try {
      const mcol = $app.findCollectionByNameOrId('agent_messages')
      const m = new Record(mcol)
      m.set('conversation_id', conv.id)
      m.set('role', 'assistant')
      m.set('content', reply)
      m.set('kind', 'TEXT')
      m.set('author_name', agentSlug)
      $app.save(m)
    } catch (_) {}

    try {
      const s = $app.findFirstRecordByFilter('ai_settings', "id != ''")
      const url = s.getString('evolution_api_url')
      const apiKey = s.getString('evolution_api_key')
      const instance = s.getString('evolution_instance')
      if (url && apiKey && instance) {
        const res = $http.send({
          url: url.replace(/\/+$/, '') + '/message/sendText/' + encodeURIComponent(instance),
          method: 'POST',
          headers: { 'Content-Type': 'application/json', apikey: apiKey },
          body: JSON.stringify({ number: phone, text: reply, delay: 1200 }),
          timeout: 20,
        })
        replied = res.statusCode >= 200 && res.statusCode < 300
      }
    } catch (_) {}
  }

  if (!reply) {
    return c.json(200, {
      success: false,
      replied: false,
      conversation_id: conv.id,
      message:
        aaErr ||
        'A atendente A ATUALIZA não conseguiu responder (verifique o motor de IA em Motores IA).',
    })
  }
  return c.json(200, { success: true, replied: replied, conversation_id: conv.id })
})

// Envio manual de templates pelas automações
routerAdd('POST', '/backend/v1/automations/send', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao aguardando validacao'
  })

  const authRecord = c.auth
  if (!authRecord) return c.json(401, { success: false, message: 'Não autorizado' })

  let body = {}
  try {
    body = c.requestInfo().body || {}
  } catch (_) {}

  const templateKey = String(body.template || '').trim()
  const to = String(body.to || '').trim()
  const invoiceId = String(body.invoice_id || '').trim()

  let invoice = null
  if (invoiceId) {
    try {
      invoice = $app.findRecordById('invoices', invoiceId)
    } catch (_) {}
  }

  let text = ''
  if (templateKey === 'fatura_vencendo') {
    text =
      'Olá {nome}! Passando para lembrar que sua fatura {fatura} de R$ {valor} vence em {vencimento}. Para renovar sem interrupção, pague pelo Pix ou cartão no link do seu painel, ou me chame por aqui. Qualquer dúvida, estou à disposição!'
  } else if (templateKey === 'cobranca') {
    text =
      'Olá {nome}! Sua fatura {fatura} no valor de R$ {valor} está em aberto desde {vencimento}. Para evitar a suspensão do seu acesso, faça o pagamento pelo link do painel ou me responda por aqui que envio o Pix novamente.'
  } else if (templateKey === 'confirmacao_pagamento') {
    text =
      'Olá {nome}! Recebemos seu pagamento da fatura {fatura} — tudo certo por aqui! 🎉 Seu acesso foi renovado. Obrigado pela confiança!'
  } else {
    return c.json(400, {
      success: false,
      message: 'Template inválido. Use: fatura_vencendo, cobranca ou confirmacao_pagamento.',
    })
  }

  const nome = invoice
    ? invoice.getString('client_name') || invoice.getString('reseller_username') || 'cliente'
    : 'cliente'
  const fatura = invoice ? invoice.getString('invoice_number') : ''
  const valor = invoice ? invoice.getFloat('amount').toFixed(2).replace('.', ',') : ''
  const vencimento = invoice ? invoice.getString('due_date') : ''
  text = text
    .split('{nome}')
    .join(nome)
    .split('{fatura}')
    .join(fatura)
    .split('{valor}')
    .join(valor)
    .split('{vencimento}')
    .join(vencimento)

  const target =
    to ||
    (invoice ? invoice.getString('client_username') || invoice.getString('reseller_username') : '')
  const num = String(target).replace(/\D/g, '')
  if (!num)
    return c.json(400, {
      success: false,
      message: 'Informe o destinatário (to) ou um invoice_id com contato válido.',
    })

  let ok = false
  let errMsg = ''
  try {
    const s = $app.findFirstRecordByFilter('ai_settings', "id != ''")
    const url = s.getString('evolution_api_url')
    const apiKey = s.getString('evolution_api_key')
    const instance = s.getString('evolution_instance')
    if (!url || !apiKey || !instance) {
      errMsg = 'Configure URL, chave e instância da Evolution API em Motores IA.'
    } else {
      const res = $http.send({
        url: url.replace(/\/+$/, '') + '/message/sendText/' + encodeURIComponent(instance),
        method: 'POST',
        headers: { 'Content-Type': 'application/json', apikey: apiKey },
        body: JSON.stringify({ number: num, text: text, delay: 1200 }),
        timeout: 20,
      })
      ok = res.statusCode >= 200 && res.statusCode < 300
      if (!ok) errMsg = 'Evolution API respondeu HTTP ' + res.statusCode + ': ' + res.raw
    }
  } catch (err) {
    errMsg = 'Erro ao conectar: ' + (err.message || String(err))
  }

  if (ok) {
    try {
      const conv = $app.findFirstRecordByFilter(
        'agent_conversations',
        `contact_whatsapp = '${num}' && status != 'CLOSED'`,
      )
      if (conv) {
        const mcol = $app.findCollectionByNameOrId('agent_messages')
        const m = new Record(mcol)
        m.set('conversation_id', conv.id)
        m.set('role', 'assistant')
        m.set('content', text)
        m.set('kind', 'TEXT')
        m.set('author_name', 'Automação')
        $app.save(m)
      }
    } catch (_) {}

    try {
      const auditCol = $app.findCollectionByNameOrId('audit_logs')
      const audit = new Record(auditCol)
      audit.set('author', authRecord.getString('email') || 'Admin')
      audit.set('action', 'EVOLUTION_SEND')
      audit.set('target', 'WhatsApp ' + num)
      audit.set('details', 'Template ' + templateKey + ' enviado.')
      audit.set('result', 'SUCCESS')
      $app.save(audit)
    } catch (_) {}
    return c.json(200, { success: true, message: 'Mensagem enviada via Evolution API!' })
  }

  try {
    const auditCol = $app.findCollectionByNameOrId('audit_logs')
    const audit = new Record(auditCol)
    audit.set('author', authRecord.getString('email') || 'Admin')
    audit.set('action', 'EVOLUTION_SEND')
    audit.set('target', 'WhatsApp ' + num)
    audit.set('details', 'Falha ao enviar template ' + templateKey + ': ' + errMsg)
    audit.set('result', 'FAILED')
    $app.save(audit)
  } catch (_) {}
  return c.json(200, { success: false, message: 'Falha ao enviar: ' + errMsg })
})

// Teste de conexão com a Evolution API
routerAdd('POST', '/backend/v1/automations/test', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao aguardando validacao'
  })

  if (!c.auth) return c.json(401, { success: false, message: 'Não autorizado' })
  let cfg = null
  try {
    const s = $app.findFirstRecordByFilter('ai_settings', "id != ''")
    const url = s.getString('evolution_api_url')
    const apiKey = s.getString('evolution_api_key')
    const instance = s.getString('evolution_instance')
    if (url && apiKey && instance)
      cfg = { url: url.replace(/\/+$/, ''), apiKey: apiKey, instance: instance }
  } catch (_) {}

  if (!cfg) {
    return c.json(200, {
      success: false,
      message: 'Configure URL, chave e instância da Evolution API em Motores IA.',
    })
  }
  try {
    const res = $http.send({
      url: cfg.url + '/instance/connectionState/' + encodeURIComponent(cfg.instance),
      method: 'GET',
      headers: { apikey: cfg.apiKey },
      timeout: 15,
    })
    if (res.statusCode >= 200 && res.statusCode < 300) {
      return c.json(200, {
        success: true,
        message: 'Evolution API conectada! Instância: ' + cfg.instance,
        data: res.raw,
      })
    }
    return c.json(200, {
      success: false,
      message: 'Evolution API respondeu HTTP ' + res.statusCode + ': ' + res.raw,
    })
  } catch (err) {
    return c.json(200, {
      success: false,
      message: 'Erro ao conectar: ' + (err.message || String(err)),
    })
  }
})
