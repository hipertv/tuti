/// <reference path="../pb_data/types.d.ts" />
/**
 * SDR Inteligente — qualificação de leads (LLM via aiLlmChat).
 * Chave própria cadastrada em Motores IA prevalece; sem chave, o gateway
 * nativo do Skip Cloud responde.
 */

// ATENÇÃO (JSVM): declarações top-level deste arquivo não são visíveis dentro
// dos callbacks — todo o código declarado aqui fica DENTRO do callback.

routerAdd('POST', '/backend/v1/sdr/lead-message', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao aguardando validacao'
  })

  // (o núcleo A ATUALIZA entra via aiAaHandleMessage abaixo)
  const authRecord = c.auth
  if (!authRecord) return c.json(401, { success: false, message: 'Não autorizado' })

  const AI_SDR_SYSTEM_PROMPT =
    'Você é o SDR Inteligente do Gestor SaaS IPTV (provedor de internet/TV por assinatura). ' +
    'Sua função é qualificar leads entrantes e responder como vendedor consultivo.\n\n' +
    'PASSO 1 — Analise a mensagem do lead (formato: "DADOS DO LEAD:" em JSON + "MENSAGEM DO LEAD:").\n' +
    'PASSO 2 — Devolva a RESPOSTA DE VENDAS em 1-3 frases, natural, em português do Brasil, confirmando o interesse e puxando a próxima etapa (plano, valor, dados para cadastro).\n' +
    'PASSO 3 — Na ÚLTIMA linha do seu output, escreva exatamente uma linha:\n' +
    'ANALISE:{"score": <0-100>, "qualified": <true|false>, "summary": "<1 frase>", "next_followup_at": "<YYYY-MM-DD ou vazio>", "stage": "<NOVO|CONTATO|PROPOSTA|NEGOCIACAO|GANHO|PERDIDO>"}\n\n' +
    'Regras de pontuação: interessado em plano +60; valor/forma de pagamento mencionado +20; urgência/prazo +10; já foi cliente +10. qualified=true quando score>=70.\n' +
    'Se pedirem assinatura/renovação, sugira que o atendente envie a fatura via Pix no app.\n' +
    'Use APENAS os dados fornecidos — nunca invente preços, planos ou prazos.'

  let body = {}
  try {
    body = c.requestInfo().body || {}
  } catch (_) {}

  const message = String(body.message || '').trim()
  const leadId = String(body.lead_id || '').trim()
  const name = String(body.name || '').trim()
  const whatsapp = String(body.whatsapp || '').trim()
  const email = String(body.email || '').trim()
  const interestPlan = String(body.interest_plan || '').trim()
  const source = String(body.source || 'FORMULÁRIO DO SDR').trim()

  if (!message) return c.json(400, { success: false, message: 'A mensagem do lead é obrigatória.' })

  let lead = null
  if (leadId) {
    try {
      lead = $app.findRecordById('crm_leads', leadId)
    } catch (_) {}
  }
  if (!lead && whatsapp) {
    try {
      lead = $app.findFirstRecordByFilter(
        'crm_leads',
        `whatsapp = '${String(whatsapp).replace(/'/g, "''")}'`,
      )
    } catch (_) {}
  }
  if (!lead && email) {
    try {
      lead = $app.findFirstRecordByFilter(
        'crm_leads',
        `email = '${String(email).replace(/'/g, "''")}'`,
      )
    } catch (_) {}
  }
  if (!lead && !name) {
    return c.json(400, {
      success: false,
      message: 'Informe o nome do lead (ou um lead já cadastrado).',
    })
  }

  const col = $app.findCollectionByNameOrId('crm_leads')
  if (!lead) {
    lead = new Record(col)
    lead.set('stage', 'NOVO')
    lead.set('score', 0)
    lead.set('qualified', false)
  }
  if (name) lead.set('name', name)
  if (whatsapp) lead.set('whatsapp', whatsapp)
  if (email) lead.set('email', email)
  if (interestPlan) lead.set('interest_plan', interestPlan)
  lead.set('source', source)
  if (body.estimated_value != null)
    lead.set('estimated_value', parseFloat(body.estimated_value) || 0)
  $app.save(lead)

  try {
    const icol = $app.findCollectionByNameOrId('lead_interactions')
    const inter = new Record(icol)
    inter.set('lead_id', lead.id)
    inter.set('channel', 'SDR')
    inter.set('direction', 'IN')
    inter.set('kind', 'MESSAGE')
    inter.set('content', message)
    inter.set('author', lead.getString('name') || 'Lead')
    $app.save(inter)
  } catch (_) {}

  // System prompt customizado (ai_settings.sdr_system_prompt) entra como
  // extra sobre o NÚCLEO A ATUALIZA (identidade + ferramentas reais).
  let extraSystem = ''
  try {
    const s = $app.findFirstRecordByFilter('ai_settings', "id != ''")
    const custom = s ? String(s.getString('sdr_system_prompt') || '').trim() : ''
    if (custom) extraSystem = 'INSTRUÇÕES COMPLEMENTARES DO OPERADOR:\n' + custom
  } catch (_) {}

  const leadData = {
    nome: lead.getString('name'),
    whatsapp: lead.getString('whatsapp'),
    email: lead.getString('email'),
    plano_de_interesse: lead.getString('interest_plan'),
    origem: lead.getString('source'),
    score_atual: lead.getInt('score'),
  }

  const out = aiAaHandleMessage({
    agentSlug: 'vendas-atendente',
    message:
      'CONTEXTO SDR — você está qualificando um LEAD novo (DADOS: ' +
      JSON.stringify(leadData) +
      ').\nMENSAGEM DO LEAD: ' +
      message,
    extraSystem: extraSystem,
  })
  if (!out.ok) {
    return c.json(503, {
      success: false,
      message: 'Falha ao acionar o SDR de IA: ' + (out.error || 'erro desconhecido'),
    })
  }

  let clean = String(out.reply || '').trim()
  let analysis = null
  // A atendente pode ter executado uma ferramenta (ex.: liberar_teste) —
  // o resultado real já está embutido na resposta dela.
  const tm = clean.match(/TOOL:\s*(\{[\s\S]*?\})\s*$/)
  if (tm) {
    clean = clean.replace(/TOOL:[\s\S]*$/, '').trim()
    try {
      const parsed = JSON.parse(tm[1])
      out.tool = aiAaExecuteTool(parsed.name, parsed.args || {})
    } catch (_) {}
  }
  const am = clean.match(/ANALISE[:\s]*(\{[\s\S]*?\})\s*$/)
  if (am) {
    try {
      analysis = JSON.parse(am[1])
    } catch (_) {
      analysis = null
    }
    clean = clean.replace(/ANALISE[:\s]*\{[\s\S]*?\}\s*$/g, '').trim()
  }

  if (analysis) {
    if (analysis.score != null) lead.set('score', Number(analysis.score) || 0)
    if (typeof analysis.qualified === 'boolean') lead.set('qualified', analysis.qualified)
    if (
      analysis.stage &&
      ['NOVO', 'CONTATO', 'PROPOSTA', 'NEGOCIACAO', 'GANHO', 'PERDIDO'].indexOf(analysis.stage) !==
        -1
    ) {
      lead.set('stage', analysis.stage)
    }
    if (analysis.next_followup_at) lead.set('next_followup_at', String(analysis.next_followup_at))
    $app.save(lead)
  }

  const reply = clean || 'Olá! Recebi seu contato e nossa equipe responde em breve.'

  try {
    const icol = $app.findCollectionByNameOrId('lead_interactions')
    const inter = new Record(icol)
    inter.set('lead_id', lead.id)
    inter.set('channel', 'SDR')
    inter.set('direction', 'OUT')
    inter.set('kind', 'AI_RESPONSE')
    inter.set('content', reply)
    inter.set('author', 'SDR Inteligente')
    $app.save(inter)
  } catch (_) {}

  try {
    const lcol = $app.findCollectionByNameOrId('sdr_logs')
    const log = new Record(lcol)
    log.set('lead_id', lead.id)
    log.set(
      'contact',
      lead.getString('whatsapp') || lead.getString('email') || lead.getString('name'),
    )
    log.set('channel', 'SDR')
    log.set('score', lead.getInt('score'))
    log.set('qualified', lead.getBool('qualified'))
    log.set('summary', analysis ? String(analysis.summary || '') : '')
    log.set('ai_response', reply)
    log.set('next_followup_at', lead.getString('next_followup_at') || '')
    if (analysis) log.set('raw_analysis', JSON.stringify(analysis))
    $app.save(log)
  } catch (_) {}

  try {
    const auditCol = $app.findCollectionByNameOrId('audit_logs')
    const audit = new Record(auditCol)
    audit.set('author', authRecord.getString('email') || 'Admin')
    audit.set('action', 'SDR_QUALIFY')
    audit.set('target', 'Lead ' + lead.getString('name'))
    audit.set(
      'details',
      'Score ' +
        lead.getInt('score') +
        ', qualificado=' +
        lead.getBool('qualified') +
        ' (motor ' +
        ((out.motor && out.motor.provider) || 'NATIVO') +
        ')' +
        (out.tool ? ' — ferramenta ' + (out.tool.ok ? 'executada' : 'com erro') : ''),
    )
    audit.set('result', 'SUCCESS')
    $app.save(audit)
  } catch (_) {}

  return c.json(200, {
    success: true,
    lead: lead,
    ai_response: reply,
    analysis: analysis,
    tool: out.tool || null,
  })
})

routerAdd('POST', '/backend/v1/sdr/lead-convert', (c) => {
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
  const leadId = String(body.lead_id || '').trim()
  const username = String(body.username || '').trim()
  const password = String(body.password || '').trim()

  let lead
  try {
    lead = $app.findRecordById('crm_leads', leadId)
  } catch (_) {
    return c.json(404, { success: false, message: 'Lead não encontrado.' })
  }
  if (!lead.getBool('qualified')) {
    return c.json(400, {
      success: false,
      message: 'Este lead ainda não foi qualificado pelo SDR (score abaixo do critério).',
    })
  }
  if (!username) {
    return c.json(400, {
      success: false,
      message: 'Informe o usuário de acesso (username) do cliente.',
    })
  }

  try {
    $app.findFirstRecordByFilter('clients', `username = '${String(username).replace(/'/g, "''")}'`)
    return c.json(409, {
      success: false,
      message: 'Já existe um cliente com este username: ' + username + '.',
    })
  } catch (_) {}

  const col = $app.findCollectionByNameOrId('clients')
  const client = new Record(col)
  client.set('username', username)
  client.set('password', password || username)
  client.set('name', lead.getString('name'))
  client.set('email', lead.getString('email'))
  client.set('whatsapp', lead.getString('whatsapp'))
  client.set('notes', 'Convertido do lead ' + lead.id + ' pelo SDR.')
  client.set('plan_name', lead.getString('interest_plan') || 'Plano Mensal')
  client.set('plan_price', lead.getFloat('estimated_value') || 25)
  client.set('is_direct', true)
  client.set('status', 'TRIAL')
  client.set('is_trial', true)
  client.set('connections', 1)
  $app.save(client)

  lead.set('stage', 'GANHO')
  lead.set('converted_client_id', client.id)
  $app.save(lead)

  try {
    const icol = $app.findCollectionByNameOrId('lead_interactions')
    const inter = new Record(icol)
    inter.set('lead_id', lead.id)
    inter.set('channel', 'SDR')
    inter.set('direction', 'OUT')
    inter.set('kind', 'STAGE_CHANGE')
    inter.set('content', 'Lead convertido para o cliente ' + username + '.')
    inter.set('author', 'SDR Inteligente')
    $app.save(inter)
  } catch (_) {}

  try {
    const auditCol = $app.findCollectionByNameOrId('audit_logs')
    const audit = new Record(auditCol)
    audit.set('author', authRecord.getString('email') || 'Admin')
    audit.set('action', 'LEAD_CONVERT')
    audit.set('target', 'Lead ' + lead.getString('name'))
    audit.set('details', 'Convertido para o cliente ' + username + ' (' + client.id + ')')
    audit.set('result', 'SUCCESS')
    $app.save(audit)
  } catch (_) {}

  return c.json(200, {
    success: true,
    message: 'Lead convertido em cliente!',
    client: client,
    lead: lead,
  })
})
