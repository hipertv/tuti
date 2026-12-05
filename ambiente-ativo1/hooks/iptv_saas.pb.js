// Gestor XUI - retired integration routes.
// No external HTTP calls or database writes.

routerAdd('POST', '/backend/v1/billing/confirm-and-renew', (c) => {
  if (!c.auth) {
    return c.json(401, {
      success: false,
      message: 'Autenticacao obrigatoria'
    })
  }
  return c.json(503, {
    success: false,
    message: 'Motor financeiro XUI em preparacao.'
  })
})

routerAdd('POST', '/backend/v1/billing/create-invoice', (c) => {
  if (!c.auth) {
    return c.json(401, {
      success: false,
      message: 'Autenticacao obrigatoria'
    })
  }
  return c.json(503, {
    success: false,
    message: 'Motor financeiro XUI em preparacao.'
  })
})

routerAdd('POST', '/backend/v1/sigma/mark-example-data', (c) => {
  if (!c.auth) {
    return c.json(401, {
      success: false,
      message: 'Autenticacao obrigatoria'
    })
  }
  return c.json(410, {
    success: false,
    message: 'Integracao anterior encerrada.'
  })
})

routerAdd('POST', '/backend/v1/sigma/sync', (c) => {
  if (!c.auth) {
    return c.json(401, {
      success: false,
      message: 'Autenticacao obrigatoria'
    })
  }
  return c.json(410, {
    success: false,
    message: 'Integracao anterior encerrada.'
  })
})

routerAdd('POST', '/backend/v1/sigma/test-connection', (c) => {
  if (!c.auth) {
    return c.json(401, {
      success: false,
      message: 'Autenticacao obrigatoria'
    })
  }
  return c.json(410, {
    success: false,
    message: 'Integracao anterior encerrada.'
  })
})
