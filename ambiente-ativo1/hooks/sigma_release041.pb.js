// Gestor XUI - retired integration routes.
// No external HTTP calls or database writes.

routerAdd('POST', '/backend/v1/sigma/clients/create', (c) => {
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

routerAdd('POST', '/backend/v1/sigma/clients/delete', (c) => {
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

routerAdd('POST', '/backend/v1/sigma/clients/update', (c) => {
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

routerAdd('POST', '/backend/v1/sigma/proxy', (c) => {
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

routerAdd('POST', '/backend/v1/sigma/resellers/create', (c) => {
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

routerAdd('POST', '/backend/v1/sigma/resellers/delete', (c) => {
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

routerAdd('POST', '/backend/v1/sigma/resellers/update', (c) => {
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
