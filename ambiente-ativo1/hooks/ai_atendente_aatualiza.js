const { aiLlmChat } = require(__hooks + '/ai_llm_common.js');
/// <reference path="../pb_data/types.d.ts" />
/**
 * Atendente oficial da operação "A ATUALIZA" (Gestor SaaS IPTV).
 *
 * Núcleo compartilhado usado pelos hooks de IA (atendimento, SDR, áudio,
 * webhook Evolution):
 *   aiAaBrand()                 → nome da operação ("A ATUALIZA")
 *   aiAaPeriodGreeting()        → "Bom dia"/"Boa tarde"/"Boa noite" pelo horário de Brasília
 *   aiAaSystemPrompt(agentSlug) → prompt de sistema da identidade A ATUALIZA
 *   aiAaLookupByCredentials(username, password) → cliente real na coleção clients
 *   aiAaClientContext(record)   → JSON com dados reais (sem inventar nada)
 *   aiAaCreditsAmounts()        → pacotes de créditos configurados (settings)
 *   aiAaCreateCreditsInvoice(resellerUsername, amount) → fatura Pix (Mercado Pago)
 *   aiAaReleaseTrial(name, whatsapp) → libera teste automático (client TRIAL 1 conexão)
 *
 * ATENÇÃO (JSVM): usar `function` declarations — const arrow não vira global.
 */

function aiAaBrand() {
  return 'A ATUALIZA'
}

function aiAaPeriodGreeting() {
  // Horário de Brasília (UTC-3)
  const hourBr = new Date(Date.now() - 3 * 3600 * 1000).getUTCHours()
  if (hourBr >= 5 && hourBr < 12) return 'Bom dia'
  if (hourBr >= 12 && hourBr < 18) return 'Boa tarde'
  return 'Boa noite'
}

const AI_AA_BASE_RULES =
  'IDENTIDADE: você é a atendente oficial da operação ' +
  aiAaBrand() +
  ' (revenda IPTV). Fale sempre em português do Brasil, tom humano, cordial e direto.\n' +
  'SAUDAÇÃO: comece a conversa com a saudação correta pelo horário (Bom dia / Boa tarde / Boa noite) ' +
  'e SEMPRE pergunte o nome do cliente — depois chame-o pelo nome em TODAS as mensagens.\n' +
  'IDENTIFICAÇÃO: em todo novo atendimento pergunte se a pessoa já é cliente. Se sim, peça o USUÁRIO ' +
  'e a SENHA do painel e procure a conta com a ferramenta de busca (procure_cliente) — atenda pelos ' +
  'dados REAIS que voltarem. Se não achar, diga que não encontrou e confira os dados juntos.\n' +
  'SERVIÇOS: suporte técnico, renovação de acesso, créditos de revendedor e teste grátis.\n' +
  'CREDITOS DE REVENDEDOR: quando pedirem créditos, informe os valores e gere a cobrança Pix com a ' +
  'ferramenta (gerar_pix_creditos). Os créditos são lançados SOMENTE depois que o sistema CONFIRMAR ' +
  'o pagamento — nunca antes. Nunca invente Pix nem diga que lançou créditos sem a confirmação.\n' +
  'TESTE GRÁTIS: quem ainda não é cliente pode receber teste — use a ferramenta liberar_teste.\n' +
  'FIDELIDADE: use APENAS dados das ferramentas e da conversa. Se um dado não existir, diga que ' +
  'não encontrou — não invente logins, preços, prazos nem dados de pagamento.\n' +
  'HANDOFF: se pedirem atendente humano, escreva exatamente HANDOFF_HUMANO em uma linha própria.'

function aiAaSystemPrompt(agentSlug) {
  const perfil = {
    'vendas-atendente':
      'FOCO: vendas e renovação — apresente planos, tire dúvidas de preço e emita cobrança Pix.',
    'suporte-atendente':
      'FOCO: suporte técnico — diagnostique travamentos, erro de autenticação e canais fora do ar, passo a passo.',
    'financeiro-atendente':
      'FOCO: financeiro — cobre faturas em aberto, informa vencimento, explica o Pix copia e cola e confirma pagamentos.',
  }
  return (
    'Você é a ATENDENTE OFICIAL da operação ' +
    aiAaBrand() +
    ' (revenda IPTV), pelo WhatsApp e pelo painel.\n' +
    (perfil[agentSlug] || perfil['vendas-atendente']) +
    '\n\n' +
    AI_AA_BASE_RULES
  )
}

/**
 * Busca o cliente real no banco: primeiro por username+senha (dados do painel
 * informados pelo cliente), depois só pelo username. Retorna null se não achar.
 */
function aiAaLookupByCredentials(username, password) {
  const user = String(username || '').trim()
  if (!user) return null
  const esc = user.replace(/'/g, "''")
  try {
    if (password) {
      const pass = String(password).replace(/'/g, "''")
      try {
        return $app.findFirstRecordByFilter(
          'clients',
          "username = '" + esc + "' && password = '" + pass + "'",
        )
      } catch (_) {}
    }
    return $app.findFirstRecordByFilter('clients', "username = '" + esc + "'")
  } catch (_) {}
  return null
}

/** Contexto REAL do cliente (só campos que existem no banco). */
function aiAaClientContext(rec) {
  if (!rec) return null
  return {
    id: rec.id,
    nome: rec.getString('name'),
    usuario: rec.getString('username'),
    plano: rec.getString('plan_name'),
    servidor: rec.getString('server_name'),
    status: rec.getString('status'),
    vencimento: rec.getString('expires_at'),
    conexoes: rec.getInt('connections'),
    valor: rec.getFloat('plan_price'),
    eh_teste: rec.getBool('is_trial'),
    revendedor: rec.getString('reseller_username'),
    whatsapp: rec.getString('whatsapp'),
  }
}

/**
 * Config do Mercado Pago (Access Token cadastrado em Configurações).
 */
function aiAaMpConfig() {
  let token = ''
  try {
    const s = $app.findFirstRecordByFilter('settings', "id != ''")
    token = String(s.getString('mp_access_token') || '').trim()
  } catch (_) {}
  return { configured: !!token, token: token }
}

/** Extrai usuário/senha citados livremente no texto da conversa. */
function aiAaExtractCredentials(text) {
  const t = String(text || '')
  const out = {}
  const um = t.match(/(?:usu[áa]rio|usuario|user|login)\s*[:\-]?\s*([A-Za-z0-9_.\-]{3,})/i)
  const pm = t.match(/(?:senha|password)\s*[:\-]?\s*([^\s,.;]{3,})/i)
  if (um) out.username = um[1]
  if (pm) out.password = pm[1]
  return out
}

/** Pacotes de créditos configurados (settings.credits_amounts); padrão 25/50/100. */
function aiAaCreditsAmounts() {
  try {
    const s = $app.findFirstRecordByFilter('settings', "id != ''")
    const raw = String(s.getString('credits_amounts') || '').trim()
    if (raw) {
      const list = raw
        .split(',')
        .map((v) => parseFloat(v.trim()))
        .filter((v) => v > 0)
      if (list.length) return list
    }
  } catch (_) {}
  return [25, 50, 100]
}

function aiAaCreateCreditsInvoice(resellerUsername, amount) {
  const mp = aiAaMpConfig()
  if (!mp.configured) {
    return {
      ok: false,
      error:
        'Mercado Pago não configurado: cadastre o Access Token em Configurações antes de gerar o Pix de créditos.',
    }
  }
  const user = String(resellerUsername || '')
    .trim()
    .toLowerCase()
  if (!user) return { ok: false, error: 'Informe o usuário do revendedor.' }

  // Revendedor real: coleção resellers OU derivado do reseller_username dos clientes.
  let res = null
  try {
    res = $app.findFirstRecordByFilter('resellers', "username = '" + user.replace(/'/g, "''") + "'")
  } catch (_) {}
  if (!res) {
    try {
      $app.findFirstRecordByFilter(
        'clients',
        "reseller_username = '" + user.replace(/'/g, "''") + "'",
      )
      // Achou um cliente desse revendedor: o revendedor é derivado — não tem
      // registro próprio. Fatura vinculada pelo username, sem id de reseller.
      res = { id: '', username: user }
    } catch (_) {}
  }
  if (!res) {
    return {
      ok: false,
      error: 'Não encontrei o revendedor "' + user + '" na base. Confira o usuário.',
    }
  }

  const amt = Number(amount) || 0
  if (amt <= 0) return { ok: false, error: 'Valor do pacote de créditos inválido.' }

  const nowIso = new Date().toISOString()
  const resUsername = res.id ? res.getString('username') : user
  const invCol = $app.findCollectionByNameOrId('invoices')
  const inv = new Record(invCol)
  inv.set('invoice_number', 'CRD-' + Date.now().toString().slice(-6))
  inv.set('target_type', 'reseller')
  if (res.id) inv.set('reseller_id', res.id)
  inv.set('reseller_username', resUsername)
  inv.set('plan_name', 'Recarga de ' + Math.floor(amt) + ' créditos')
  inv.set('amount', amt)
  inv.set('due_date', nowIso.slice(0, 10))
  inv.set('status', 'PENDING')
  inv.set('credits_amount', Math.floor(amt))
  inv.set('credits_applied', false)

  let pixOk = false
  let mpErr = ''
  try {
    const mpRes = $http.send({
      url: 'https://api.mercadopago.com/v1/payments',
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: 'Bearer ' + mp.token,
        'X-Idempotency-Key': 'crd_' + Date.now() + '_' + Math.random().toString(36).substring(2, 8),
      },
      body: JSON.stringify({
        transaction_amount: amt,
        description: 'Creditos IPTV ' + aiAaBrand() + ' - ' + resUsername,
        payment_method_id: 'pix',
        payer: { email: 'creditos@aatualiza.gestor.local', first_name: resUsername },
      }),
      timeout: 20,
    })
    const data = JSON.parse(mpRes.raw || '{}')
    if (mpRes.statusCode >= 200 && mpRes.statusCode < 300 && data.id) {
      inv.set('mp_payment_id', String(data.id))
      if (data.point_of_interaction && data.point_of_interaction.transaction_data) {
        inv.set('pix_copy_paste', String(data.point_of_interaction.transaction_data.qr_code || ''))
        inv.set(
          'pix_qr_code',
          String(data.point_of_interaction.transaction_data.qr_code_base64 || ''),
        )
        pixOk = !!String(data.point_of_interaction.transaction_data.qr_code || '')
      }
      if (!pixOk) mpErr = 'Mercado Pago não devolveu o QR Code do Pix.'
    } else {
      mpErr =
        'Mercado Pago respondeu HTTP ' +
        mpRes.statusCode +
        ': ' +
        String(mpRes.raw || '').slice(0, 200)
    }
  } catch (err) {
    mpErr = 'Erro ao gerar o Pix no Mercado Pago: ' + (err.message || String(err))
  }

  $app.save(inv)

  if (!pixOk) {
    return { ok: false, error: mpErr || 'Falha ao gerar o Pix.', invoice_id: inv.id }
  }

  try {
    const audit = new Record($app.findCollectionByNameOrId('audit_logs'))
    audit.set('author', 'IA ' + aiAaBrand())
    audit.set('action', 'AI_CREDITS_INVOICE')
    audit.set('target', inv.getString('invoice_number') + ' - ' + resUsername)
    audit.set('details', 'Pix de créditos gerado pela atendente: R$ ' + amt.toFixed(2) + '.')
    audit.set('result', 'SUCCESS')
    $app.save(audit)
  } catch (_) {}

  return {
    ok: true,
    invoice_id: inv.id,
    invoice_number: inv.getString('invoice_number'),
    amount: amt,
    credits: Math.floor(amt),
    pix_copy_paste: inv.getString('pix_copy_paste'),
  }
}

/** Libera teste automático (cliente TRIAL real na coleção clients).
 */
function aiAaReleaseTrial(name, whatsapp) {
  const nome = String(name || '').trim() || 'Cliente Teste'
  const what = String(whatsapp || '').replace(/\D/g, '')

  let base = 'cliente-teste'
  let suffix = String(Date.now()).slice(-4)
  const rawUser = (nome.toLowerCase().replace(/[^a-z0-9]/g, '') || 'cliente') + suffix
  base = rawUser.slice(0, 20)

  let user = base
  for (let i = 0; i < 5; i++) {
    try {
      $app.findFirstRecordByFilter('clients', "username = '" + user.replace(/'/g, "''") + "'")
      user = base + (i + 2)
    } catch (_) {
      break
    }
  }
  try {
    $app.findFirstRecordByFilter('clients', "username = '" + user.replace(/'/g, "''") + "'")
    return {
      ok: false,
      error: 'Não foi possível gerar um usuário de teste livre. Tente novamente.',
    }
  } catch (_) {}

  const col = $app.findCollectionByNameOrId('clients')
  const trial = new Record(col)
  trial.set('username', user)
  trial.set('password', user)
  trial.set('name', nome)
  trial.set('whatsapp', what)
  trial.set('notes', 'Teste liberado automaticamente pela IA ' + aiAaBrand() + '.')
  trial.set('plan_name', 'Teste Gratuito')
  trial.set('plan_price', 0)
  trial.set('status', 'TRIAL')
  trial.set('is_trial', true)
  trial.set('is_direct', true)
  trial.set('connections', 1)
  const expires = new Date(Date.now() + 24 * 3600 * 1000).toISOString()
  trial.set('expires_at', expires)
  $app.save(trial)

  try {
    const audit = new Record($app.findCollectionByNameOrId('audit_logs'))
    audit.set('author', 'IA ' + aiAaBrand())
    audit.set('action', 'AI_RELEASE_TRIAL')
    audit.set('target', 'Cliente ' + user)
    audit.set('details', 'Teste automático liberado pela atendente (24h).')
    audit.set('result', 'SUCCESS')
    $app.save(audit)
  } catch (_) {}

  return { ok: true, username: user, password: user, expires_at: expires }
}

/**
 * CONFIRMAÇÃO DE PAGAMENTO — consulta o pagamento no Mercado Pago
 * (mp_payment_id da fatura) e, se estiver approved, marca a fatura como PAID,
 * lança os créditos na conta do revendedor (credits_applied=true), grava o
 * payment e o audit log. NUNCA lança crédito antes da confirmação.
 */
function aiAaCheckPaymentAndApplyCredits(invoiceId) {
  let inv = null
  try {
    inv = $app.findRecordById('invoices', String(invoiceId || '').trim())
  } catch (_) {}
  if (!inv) return { ok: false, error: 'Fatura não encontrada.' }
  if (inv.getBool('credits_applied')) {
    return { ok: true, paid: true, already_applied: true, credits: inv.getFloat('credits_amount') }
  }
  const payId = inv.getString('mp_payment_id')
  if (!payId) {
    return {
      ok: false,
      error: 'Esta fatura ainda não tem um Pix gerado (sem mp_payment_id vinculado).',
    }
  }
  const mp = aiAaMpConfig()
  if (!mp.configured) {
    return {
      ok: false,
      error: 'Mercado Pago não configurado: cadastre o Access Token em Configurações.',
    }
  }

  let status = ''
  try {
    const res = $http.send({
      url: 'https://api.mercadopago.com/v1/payments/' + encodeURIComponent(payId),
      method: 'GET',
      headers: { Authorization: 'Bearer ' + mp.token },
      timeout: 20,
    })
    if (res.statusCode !== 200) {
      return {
        ok: false,
        error: 'Mercado Pago respondeu HTTP ' + res.statusCode + ' ao consultar o pagamento.',
      }
    }
    const data = JSON.parse(res.raw || '{}')
    status = String(data.status || '')
  } catch (err) {
    return { ok: false, error: 'Erro ao consultar o Mercado Pago: ' + (err.message || String(err)) }
  }

  if (status !== 'approved') {
    return {
      ok: true,
      paid: false,
      mp_status: status,
      message:
        'Pagamento ainda ' +
        (status || 'desconhecido') +
        ' no Mercado Pago — créditos NÃO lançados.',
    }
  }

  const nowIso = new Date().toISOString()
  inv.set('status', 'PAID')
  inv.set('paid_at', nowIso)
  inv.set('credits_applied', true)
  $app.save(inv)

  let appliedTo = ''
  try {
    const resRec = $app.findRecordById('resellers', inv.getString('reseller_id'))
    resRec.set('credits', resRec.getFloat('credits') + inv.getFloat('credits_amount'))
    $app.save(resRec)
    appliedTo = 'resellers:' + resRec.getString('username')
  } catch (_) {}

  try {
    const payCol = $app.findCollectionByNameOrId('payments')
    const pay = new Record(payCol)
    pay.set('invoice_id', inv.id)
    pay.set('amount', inv.getFloat('amount'))
    pay.set('payment_method', 'PIX')
    pay.set('gateway_id', payId)
    pay.set('confirmed_at', nowIso)
    pay.set('payer_name', inv.getString('reseller_username'))
    $app.save(pay)
  } catch (_) {}

  try {
    const audit = new Record($app.findCollectionByNameOrId('audit_logs'))
    audit.set('author', 'IA ' + aiAaBrand())
    audit.set('action', 'AI_CREDITS_APPLIED')
    audit.set(
      'target',
      inv.getString('invoice_number') + ' - ' + inv.getString('reseller_username'),
    )
    audit.set(
      'details',
      'Pagamento confirmado no Mercado Pago (id ' +
        payId +
        '). Créditos lançados: ' +
        inv.getFloat('credits_amount') +
        (appliedTo ? ' (' + appliedTo + ')' : '') +
        '.',
    )
    audit.set('result', 'SUCCESS')
    $app.save(audit)
  } catch (_) {}

  return { ok: true, paid: true, credits: inv.getFloat('credits_amount'), applied_to: appliedTo }
}

/** Instruções do protocolo de ferramentas (dados REAIS) para o LLM. */
function aiAaToolInstructions() {
  const packs = aiAaCreditsAmounts()
  return (
    'FERRAMENTAS DISPONÍVEIS (executam ações REAIS no sistema — nunca finja o resultado):\n' +
    '- procure_cliente {"usuario":"...","senha":"..."} → busca a conta REAL do cliente pelo login do painel.\n' +
    '- gerar_pix_creditos {"usuario":"...","valor":' +
    packs[0] +
    '} → gera um Pix REAL de créditos (pacotes: ' +
    packs.join(' / ') +
    ' reais).\n' +
    '- liberar_teste {"nome":"...","whatsapp":"..."} → libera um teste grátis de 24h (cria o acesso real).\n' +
    '- verificar_pagamento {"invoice_id":"..."} → consulta o pagamento no Mercado Pago e lança os créditos se estiver aprovado.\n\n' +
    'PROTOCOLO: quando precisar executar uma dessas ações, escreva UMA linha final no formato exato:\n' +
    'TOOL:{"name":"<nome>","args":{...}}\n' +
    'e nada depois dela. O sistema executa e devolve o resultado; então você responde ao cliente usando os dados reais. ' +
    'Uma ferramenta por mensagem. Nunca invente Pix, login, vencimento ou resultado de ferramenta.'
  )
}

/** Executa uma ferramenta chamada pelo LLM. */
function aiAaExecuteTool(name, args) {
  const n = String(name || '')
  const a = args || {}
  if (n === 'procure_cliente') {
    const rec = aiAaLookupByCredentials(a.usuario || a.username, a.senha || a.password)
    if (!rec)
      return {
        ok: false,
        error: 'Cliente não encontrado com esses dados. Confira usuário e senha.',
      }
    return { ok: true, cliente: aiAaClientContext(rec) }
  }
  if (n === 'gerar_pix_creditos') {
    return aiAaCreateCreditsInvoice(a.usuario || a.username, a.valor || a.amount)
  }
  if (n === 'liberar_teste') {
    return aiAaReleaseTrial(a.nome || a.name, a.whatsapp)
  }
  if (n === 'verificar_pagamento') {
    return aiAaCheckPaymentAndApplyCredits(a.invoice_id || a.fatura_id)
  }
  return { ok: false, error: 'Ferramenta desconhecida: ' + n }
}

/**
 * ATENÇÃO (JSVM): callbacks (rotas, cron, webhook) rodam em outra pool da
 * JSVM — declarações top-level NÃO são visíveis dentro deles. Por isso a
 * única função exportada é esta (chamada DENTRO dos callbacks), e toda a
 * lógica de rota/cron/webhook vive inline nos próprios callbacks, sem
 * referenciar nada do escopo de topo.
 *
 * Pipeline completo da A ATUALIZA para UMA mensagem (usado por atendimento,
 * áudio, SDR e webhook Evolution): prompt de sistema + ferramentas reais.
 * opts: { agentSlug, message, history?, extraSystem? }
 */
function aiAaHandleMessage(opts) {
  const agentSlug = String((opts && opts.agentSlug) || 'vendas-atendente')
  const message = String((opts && opts.message) || '').trim()
  const history = (opts && opts.history) || []
  if (!message) return { ok: false, error: 'Mensagem vazia.' }

  let systemPrompt = aiAaSystemPrompt(agentSlug) + '\n\n' + aiAaToolInstructions()
  if (opts && opts.extraSystem) systemPrompt += '\n\n' + String(opts.extraSystem)

  // Credenciais citadas na mensagem → injeta o contexto REAL do cliente
  let contextBlock = ''
  const creds = aiAaExtractCredentials(message)
  if (creds.username) {
    const rec = aiAaLookupByCredentials(creds.username, creds.password)
    if (rec) {
      contextBlock =
        '\n\nDADOS REAIS DO SISTEMA (cliente localizado — use estes dados, não invente): ' +
        JSON.stringify(aiAaClientContext(rec))
    }
  }

  const messages = history.slice().concat([{ role: 'user', content: message + contextBlock }])

  const out = aiLlmChat({
    systemPrompt: systemPrompt,
    messages: messages,
    maxTokens: 700,
    temperature: 0.6,
  })
  if (!out.ok) return { ok: false, error: out.error || 'Falha ao gerar a resposta de IA.' }

  let reply = String(out.content || '').trim()
  let toolResult = null

  const tm = reply.match(/TOOL:\s*(\{[\s\S]*?\})\s*$/)
  if (tm) {
    let parsed = null
    try {
      parsed = JSON.parse(tm[1])
    } catch (_) {}
    reply = reply.replace(/TOOL:[\s\S]*$/, '').trim()
    if (parsed && parsed.name) {
      toolResult = aiAaExecuteTool(parsed.name, parsed.args || {})
      const second = aiLlmChat({
        systemPrompt: systemPrompt,
        messages: messages.concat([
          { role: 'assistant', content: 'TOOL:' + JSON.stringify(parsed) },
          {
            role: 'user',
            content:
              'RESULTADO DA FERRAMENTA ' +
              parsed.name +
              ': ' +
              JSON.stringify(toolResult) +
              '\n\nResponda agora ao cliente usando esses dados reais (chame-o pelo nome). ' +
              'Se veio erro, explique o que aconteceu sem inventar dados.',
          },
        ]),
        maxTokens: 700,
        temperature: 0.6,
      })
      if (second.ok && String(second.content || '').trim()) {
        reply = String(second.content).trim()
      } else {
        reply =
          toolResult && toolResult.ok
            ? 'Prontinho! Seguem os dados: ' + JSON.stringify(toolResult)
            : (toolResult && toolResult.error) || 'Não consegui concluir a operação agora.'
      }
    }
  }

  return {
    ok: true,
    reply: reply,
    handoff: /HANDOFF_HUMANO/i.test(reply),
    motor: { provider: out.provider, model: out.model },
    tool: toolResult,
  }
}

// ATENÇÃO (JSVM): a partir daqui NADA referencia declarações top-level —
// callbacks (rotas, cron, webhook) rodam em outra pool da JSVM, onde elas
// não existem. Toda a lógica abaixo é inline, com helpers locais.

// Rota de verificação manual de pagamento (painel/checkout conferem o Pix)

module.exports = {aiAaBrand, aiAaPeriodGreeting, aiAaSystemPrompt, aiAaLookupByCredentials, aiAaClientContext, aiAaMpConfig, aiAaExtractCredentials, aiAaCreditsAmounts, aiAaCreateCreditsInvoice, aiAaReleaseTrial, aiAaCheckPaymentAndApplyCredits, aiAaToolInstructions, aiAaExecuteTool, aiAaHandleMessage};
