
routerAdd('POST', '/backend/v1/atendimento/check-payment', (c) => {
  return c.json(403, {
    success: false,
    message: 'Operacao financeira aguardando validacao'
  })
})

routerAdd('POST', '/backend/v1/webhooks/mercadopago', (c) => {
  return c.json(403, {
    success: false,
    message: 'Webhook aguardando validacao'
  })
})
