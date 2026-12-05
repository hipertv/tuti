// Extensão opcional de ingresso no portal da mesma instalação.
// A conta autenticada de users só pode confirmar a própria identidade.
routerAdd('POST', '/api/gestor/identity', (e) => {
  e.response.header().set('Cache-Control', 'no-store')
  const deny = () => e.json(403, { ok: false })
  try {
    let origin = 'https://gestor.hiperapps.online'
    const lab = $os.getenv('GESTOR_IDENTITY_LOCAL_ORIGIN')
    if (/^http:\/\/(127\.0\.0\.1|localhost):[1-9][0-9]{1,4}$/.test(lab)) origin = lab
    if (e.request.header.get('Origin') !== origin || !e.auth ||
        e.auth.collection().name !== 'users' || !e.auth.getBool('verified')) return deny()
    const key = toString($os.readFile($app.dataDir() + '/identity-pb.key')).trim()
    if (!/^[0-9a-f]{64}$/.test(key)) return deny()
    const body = new DynamicModel({ purpose: '', slug: '', challenge: '' })
    e.bindBody(body)
    if (body.purpose === 'available') return e.json(200, { available: true })
    const address = e.auth.getString('email').trim().toLowerCase()
    const collection = e.auth.collection().id
    const subject = e.auth.id
    if (!/^[!-~]+@[!-~]+$/.test(address) ||
        !/^[A-Za-z0-9_-]{1,64}$/.test(collection) ||
        !/^[A-Za-z0-9_-]{1,64}$/.test(subject) ||
        !/^(link|login)$/.test(body.purpose) ||
        !/^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$/.test(body.slug) ||
        !/^[a-f0-9]{64}$/.test(body.challenge)) return deny()
    const contact = $security.hs256('contact\n' + address, key)
    const message = ['gestor-portal-v1', origin, body.slug, body.purpose,
      body.challenge, collection, subject, contact].join('\n')
    return e.json(200, { collection, subject, proof: $security.hs256(message, key) })
  } catch (_) {
    return deny()
  }
}, $apis.requireAuth('users'))
