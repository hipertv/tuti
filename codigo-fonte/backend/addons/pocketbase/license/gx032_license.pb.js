// Perfil opcional de titular único. Instalar exclusivamente após validar a
// titularidade do acervo. Preserva as regras do PocketBase em todas as ações.
{
  const collections = [
    'agent_conversations', 'agent_messages', 'ai_settings', 'audit_logs',
    'clients', 'contacts', 'crm_leads', 'expenses', 'invoices', 'lead_interactions',
    'payments', 'plans', 'resellers', 'sdr_logs', 'servers', 'settings'
  ]
  const check = (e) => {
    if (e.hasSuperuserAuth()) return e.next()
    let allowed = false
    try {
      const account = e.auth
      const users = e.app.findRecordsByFilter('users', "id != ''", '', 2, 0)
      if (!account || account.collection().name !== 'users' || !account.getBool('verified') ||
          users.length !== 1 || users[0].id !== account.id) throw new Error()
      const original = '@request.auth.id = "' + account.id + '"'
      for (const rule of ['listRule','viewRule','createRule','updateRule','deleteRule']) {
        if (e.collection[rule] !== null && String(e.collection[rule]) !== original) throw new Error()
      }
      const read = file => toString($os.readFile(e.app.dataDir() + '/' + file)).trim()
      const cid = read('gx-license-company')
      const key = read('identity-pb.key')
      if (!/^[0-9a-f]{32}$/.test(cid) || !/^[0-9a-f]{64}$/.test(key)) throw new Error()
      const one = (name, field, value) => {
        const rows = e.app.findRecordsByFilter(name, field+' = {:value}', '', 2, 0, {value})
        if (rows.length !== 1) throw new Error()
        return rows[0]
      }
      const company = one('gx212_companies','portal_id',cid)
      const license = one('gx212_licenses','company',company.id)
      const holder = one('gx212_holders','company',company.id)
      const expires = license.getInt('expires_epoch')
      const clock = () => Math.floor(Date.now()/1000)
      const at = clock()
      if (license.getBool('suspended') || expires <= at) throw new Error()
      const email = account.getString('email').trim().toLowerCase()
      const subject = $security.sha256('gx212.holder\n'+cid+'\n'+holder.getString('portal_username').toLowerCase())
      if (!/^[!-~]+@[!-~]+$/.test(email) || subject !== holder.getString('subject_ref')) throw new Error()
      const payload = JSON.stringify([
        at, $security.sha256($security.randomString(48)), cid,
        $security.sha256(account.collection().id+'\n'+account.id),
        $security.hs256('contact\n'+email,key),
        company.getInt('revision'), company.getString('body_digest'),
        license.getInt('generation'), expires, license.getString('portal_plan'),
        license.getBool('trial'), subject
      ])
      const port = $os.getenv('GESTOR_LICENSE_LOCAL_PORT') || '19372'
      if (!/^[1-9][0-9]{3,4}$/.test(port) || Number(port)>65535) throw new Error()
      const mac = $security.hs256('gx032.check\n'+payload,key)
      const reply = $http.send({
        method:'POST', url:'http://127.0.0.1:'+port+'/internal/gx-license-v1',
        headers:{'Content-Type':'application/json','Cache-Control':'no-store'},
        body:JSON.stringify({payload,mac}), timeout:2
      })
      allowed = reply.statusCode === 200 && typeof reply.json.receipt === 'string' &&
        $security.equal(reply.json.receipt,$security.hs256('gx032.allow\n'+mac,key)) &&
        clock() < expires && Math.abs(clock()-at) <= 5
    } catch (_) { allowed = false }
    if (!allowed) throw new ForbiddenError('Confira o vínculo, a sincronização e a licença da empresa.')
    return e.next()
  }
  for (const event of [onRecordsListRequest,onRecordViewRequest,onRecordCreateRequest,
                       onRecordUpdateRequest,onRecordDeleteRequest]) {
    event(check, ...collections)
  }
}
