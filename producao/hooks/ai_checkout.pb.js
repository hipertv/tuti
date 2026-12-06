/// <reference path="../pb_data/types.d.ts" />
/**
 * Checkout transparente Mercado Pago (cartão de crédito)
 */

routerAdd('POST', '/backend/v1/checkout/card', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao desativada na visualizacao privada'
  });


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

  const authRecord = c.auth
  if (!authRecord) return c.json(401, { success: false, message: 'Não autorizado' })

  let body = {}
  try {
    body = c.requestInfo().body || {}
  } catch (_) {}

  const invoiceId = String(body.invoice_id || '').trim()
  const token = String(body.card_token || '').trim()
  const installments = parseInt(body.installments || '1', 10) || 1
  const payerEmail = String(body.payer_email || '').trim()

  if (!invoiceId || !token) {
    return c.json(400, { success: false, message: 'invoice_id e card_token são obrigatórios.' })
  }

  let invoice
  try {
    invoice = $app.findRecordById('invoices', invoiceId)
  } catch (_) {
    return c.json(404, { success: false, message: 'Fatura não encontrada.' })
  }
  if (invoice.getString('status') === 'PAID') {
    return c.json(409, { success: false, message: 'Esta fatura já está paga.' })
  }

  let settings
  try {
    settings = $app.findFirstRecordByFilter('settings', "id != ''")
  } catch (_) {}
  const mpToken = settings ? settings.getString('mp_access_token') : ''
  if (!mpToken) {
    return c.json(503, {
      success: false,
      message: 'Mercado Pago não configurado: cadastre o Access Token em Configurações.',
    })
  }

  const displayName =
    invoice.getString('client_name') ||
    invoice.getString('client_username') ||
    invoice.getString('reseller_username') ||
    'Cliente'
  const payer = {
    email: payerEmail || (invoice.getString('client_username') || 'cliente') + '@gestor.local',
    first_name: displayName.split(' ')[0],
  }
  const idNumber = String(body.identification_number || '').replace(/\D/g, '')
  if (idNumber) {
    payer.identification = {
      type: String(body.identification_type || 'CPF').trim(),
      number: idNumber,
    }
  }

  try {
    const res = $http.send({
      url: 'https://api.mercadopago.com/v1/payments',
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: 'Bearer ' + mpToken,
        'X-Idempotency-Key': 'inv_' + invoice.id + '_' + Date.now(),
      },
      body: JSON.stringify({
        transaction_amount: invoice.getFloat('amount'),
        token: token,
        description: 'Renovação IPTV - ' + invoice.getString('invoice_number'),
        installments: installments,
        payer: payer,
      }),
      timeout: 30,
    })

    const data = JSON.parse(res.raw || '{}')
    const status = String(data.status || '')

    if (
      res.statusCode >= 200 &&
      res.statusCode < 300 &&
      (status === 'approved' || status === 'authorized')
    ) {
      const nowIso = new Date().toISOString()
      invoice.set('status', 'PAID')
      invoice.set('paid_at', nowIso)
      invoice.set('mp_payment_id', String(data.id || ''))
      $app.save(invoice)

      try {
        const payCol = $app.findCollectionByNameOrId('payments')
        const pay = new Record(payCol)
        pay.set('invoice_id', invoice.id)
        pay.set('amount', invoice.getFloat('amount'))
        pay.set('fee', typeof data.fee_amount === 'number' ? data.fee_amount : 0)
        pay.set(
          'net_amount',
          invoice.getFloat('amount') - (typeof data.fee_amount === 'number' ? data.fee_amount : 0),
        )
        pay.set('payment_method', 'CARTAO_CREDITO')
        pay.set('gateway_id', String(data.id || ''))
        pay.set('confirmed_at', nowIso)
        pay.set('payer_name', displayName)
        $app.save(pay)
      } catch (_) {}

      // automação: confirmação de pagamento por WhatsApp
      try {
        const aiSettings = $app.findFirstRecordByFilter('ai_settings', "id != ''")
        const target =
          invoice.getString('client_username') || invoice.getString('reseller_username')
        const text =
          'Olá ' +
          displayName +
          '! Recebemos seu pagamento da fatura ' +
          invoice.getString('invoice_number') +
          ' — tudo certo por aqui! 🎉 Seu acesso foi renovado. Obrigado pela confiança!'
        if (aiSettings && aiSettings.getString('evolution_api_url') && target) {
          $http.send({
            url:
              aiSettings.getString('evolution_api_url').replace(/\/+$/, '') +
              '/message/sendText/' +
              encodeURIComponent(aiSettings.getString('evolution_instance')),
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              apikey: aiSettings.getString('evolution_api_key'),
            },
            body: JSON.stringify({
              number: String(target).replace(/\D/g, ''),
              text: text,
              delay: 1200,
            }),
            timeout: 20,
          })
        }
      } catch (_) {}

      try {
        const auditCol = $app.findCollectionByNameOrId('audit_logs')
        const audit = new Record(auditCol)
        audit.set('author', authRecord.getString('email') || 'Admin')
        audit.set('action', 'MP_CARD_PAYMENT')
        audit.set('target', invoice.getString('invoice_number'))
        audit.set('details', 'Pagamento com cartão aprovado no Mercado Pago (id ' + data.id + ').')
        audit.set('result', 'SUCCESS')
        $app.save(audit)
      } catch (_) {}

      return c.json(200, {
        success: true,
        message: 'Pagamento aprovado!',
        payment_id: String(data.id || ''),
        status: status,
      })
    }

    try {
      const auditCol = $app.findCollectionByNameOrId('audit_logs')
      const audit = new Record(auditCol)
      audit.set('author', authRecord.getString('email') || 'Admin')
      audit.set('action', 'MP_CARD_PAYMENT')
      audit.set('target', invoice.getString('invoice_number'))
      audit.set(
        'details',
        'Pagamento com cartão não aprovado: ' +
          (data.status_detail || data.message || status || res.raw).slice(0, 200),
      )
      audit.set('result', 'FAILED')
      $app.save(audit)
    } catch (_) {}

    return c.json(200, {
      success: false,
      message:
        'Mercado Pago: ' +
        (data.status_detail || data.message || 'pagamento ' + (status || 'recusado')),
      payment_id: String(data.id || ''),
      status_detail: String(data.status_detail || status || ''),
    })
  } catch (err) {
    return c.json(200, {
      success: false,
      message: 'Erro ao processar o pagamento no Mercado Pago: ' + (err.message || String(err)),
    })
  }
})
