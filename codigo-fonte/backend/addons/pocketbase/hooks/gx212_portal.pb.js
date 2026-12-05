// Canal privado de replicação local. Sem credencial de usuário ou associação com a coleção users.
routerAdd('POST', '/api/gestor-internal/v1/portal-sync', (e) => {
  const deny = () => e.json(403,{ok:false})
  e.response.header().set('Cache-Control','no-store')
  if (e.remoteIP() !== '127.0.0.1' ||
      !/^127\.0\.0\.1:[0-9]{1,5}$/.test(e.request.host) ||
      ['Origin','Forwarded','X-Forwarded-For','X-Forwarded-Host','X-Real-IP'].some(h => e.request.header.get(h))) {
    return deny()
  }
  let key, packet, p
  try {
    const path = $os.getenv('GESTOR_PB_SYNC_KEY_FILE')
    if (!path || path[0] !== '/') return deny()
    key = toString($os.readFile(path)).trim()
    if (!/^[0-9a-f]{64}$/.test(key)) return deny()
    packet = e.requestInfo().body
    if (!packet || typeof packet.payload !== 'string' || !Number.isSafeInteger(packet.at) ||
        typeof packet.mac !== 'string' || !/^[0-9a-f]{64}$/.test(packet.mac) ||
        Math.abs(Math.floor(Date.now()/1000)-packet.at)>90) return deny()
    const signature = $security.hs256('gx212.request\n'+packet.at+'\n'+packet.payload,key)
    if (!$security.equal(signature,packet.mac)) return deny()
    p = JSON.parse(packet.payload)
  } catch (_) { return deny() }

  const id = v => typeof v==='string' && /^[0-9a-f]{32}$/.test(v)
  const num = v => Number.isSafeInteger(v) && v>0
  const keys = 'company,expires,generation,name,plan,revision,slug,subject,suspended,trial,username'
  if (!p || Object.keys(p).sort().join(',')!==keys ||
      !id(p.company) || !id(p.plan) || !num(p.revision) || !num(p.generation) || !num(p.expires) ||
      typeof p.trial!=='boolean' || typeof p.suspended!=='boolean' ||
      typeof p.name!=='string' || !p.name.trim() || Array.from(p.name).length>120 ||
      typeof p.slug!=='string' || !/^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$/.test(p.slug) ||
      typeof p.username!=='string' || !/^[a-zA-Z0-9_.-]{3,64}$/.test(p.username) ||
      p.subject!==$security.sha256('gx212.holder\n'+p.company+'\n'+p.username.toLowerCase())) {
    return e.json(422,{ok:false})
  }
  const digest = $security.sha256(packet.payload)
  let conflict = false
  const reject = () => { conflict = true; throw new Error('GX212_CONFLICT') }
  try {
    e.app.runInTransaction(tx => {
      const one = (collection,field,value) => {
        const found = tx.findRecordsByFilter(collection,field+' = {:key}','',2,0,{key:value})
        if (found.length>1) reject()
        return found.length===1 ? found[0] : null
      }
      const make = name => new Record(tx.findCollectionByNameOrId(name))
      let company = one('gx212_companies','portal_id',p.company)
      const slugOwner = one('gx212_companies','slug',p.slug)
      if (slugOwner && (!company || slugOwner.id!==company.id)) reject()
      let holder = company && one('gx212_holders','company',company.id)
      let license = company && one('gx212_licenses','company',company.id)
      if (company) {
        // Não assumir um vínculo existente, reparar manualmente inconsistências ou regredir geração.
        if (!holder || !license || holder.getString('subject_ref')!==p.subject ||
            holder.getString('portal_username')!==p.username ||
            company.getInt('revision')>p.revision || license.getInt('generation')>p.generation) reject()
        if (company.getInt('revision')===p.revision) {
          if (company.getString('body_digest')!==digest || company.getString('display_name')!==p.name ||
              company.getString('slug')!==p.slug || license.getString('portal_plan')!==p.plan ||
              license.getInt('generation')!==p.generation || license.getInt('expires_epoch')!==p.expires ||
              license.getBool('trial')!==p.trial || license.getBool('suspended')!==p.suspended) reject()
          return
        }
      } else {
        if (one('gx212_holders','subject_ref',p.subject)) reject()
        company = make('gx212_companies')
        company.set('portal_id',p.company)
      }
      company.set('display_name',p.name)
      company.set('slug',p.slug)
      company.set('revision',p.revision)
      company.set('body_digest',digest)
      company.set('applied_at',Math.floor(Date.now()/1000))
      tx.save(company)
      if (!holder) {
        holder = make('gx212_holders')
        holder.set('company',company.id)
        holder.set('subject_ref',p.subject)
        holder.set('portal_username',p.username)
        tx.save(holder)
      }
      if (!license) {
        license = make('gx212_licenses')
        license.set('company',company.id)
      }
      license.set('portal_plan',p.plan)
      license.set('generation',p.generation)
      license.set('expires_epoch',p.expires)
      license.set('trial',p.trial)
      license.set('suspended',p.suspended)
      tx.save(license)
    })
  } catch (_) { return e.json(conflict?409:503,{ok:false}) }
  return e.json(200,{ok:true,receipt:$security.hs256('gx212.confirmed\n'+packet.mac,key)})
}, $apis.bodyLimit(8192))
