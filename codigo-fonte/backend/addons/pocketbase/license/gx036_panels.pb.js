// Optional read-only route. Never install as a replacement for legacy hooks.
routerAdd('GET', '/backend/v1/xui/tenant/panels', (e) => {
  e.response.header().set('Cache-Control', 'no-store')
  const deny = () => e.json(403, {success:false, code:'ACCESS_DENIED'})
  try {
    const account = e.auth
    if (!account || account.collection().name !== 'users' || !account.getBool('verified')) return deny()
    const principal = $security.sha256(account.collection().id+'\n'+account.id)
    const read = name => toString($os.readFile(e.app.dataDir()+'/'+name)).trim()
    const key = read('identity-pb.key')
    if (!/^[0-9a-f]{64}$/.test(key)) return deny()
    // Operator-provisioned file only; never accept assignments from request data.
    const raw = read('gx036-panel-bindings.json')
    if (raw.length > 262144) return deny()
    const grants = JSON.parse(raw)
    if (!Array.isArray(grants) || grants.length > 1000) return deny()
    const owners = new Set(), companies = new Set(), panels = new Set()
    let grant = null
    for (const g of grants) {
      if (!g || Object.keys(g).sort().join(',') !== 'company,panels,principal' ||
          !/^[0-9a-f]{64}$/.test(g.principal) || !/^[0-9a-f]{32}$/.test(g.company) ||
          typeof g.principal !== 'string' || typeof g.company !== 'string' ||
          !Array.isArray(g.panels) || g.panels.length > 100 ||
          owners.has(g.principal) || companies.has(g.company)) return deny()
      owners.add(g.principal); companies.add(g.company)
      for (const id of g.panels) {
        if (typeof id !== 'string' || !/^[a-z0-9]{15}$/.test(id) || panels.has(id)) return deny()
        panels.add(id)
      }
      if (g.principal === principal) grant = g
    }
    if (!grant) return deny()
    const one = (name, field, value) => {
      const rows = e.app.findRecordsByFilter(name, field+' = {:value}', '', 2, 0, {value})
      if (rows.length !== 1) throw new Error('invalid replica')
      return rows[0]
    }
    const cid = grant.company
    const company = one('gx212_companies','portal_id',cid)
    const license = one('gx212_licenses','company',company.id)
    const holder = one('gx212_holders','company',company.id)
    const clock = () => Math.floor(Date.now()/1000)
    const at = clock(), expires = license.getInt('expires_epoch')
    if (license.getBool('suspended') || expires <= at) return deny()
    const email = account.getString('email').trim().toLowerCase()
    const subject = $security.sha256('gx212.holder\n'+cid+'\n'+holder.getString('portal_username').toLowerCase())
    if (!/^[!-~]+@[!-~]+$/.test(email) || subject !== holder.getString('subject_ref')) return deny()
    const payload = JSON.stringify([at,$security.sha256($security.randomString(48)),cid,
      principal,$security.hs256('contact\n'+email,key),company.getInt('revision'),
      company.getString('body_digest'),license.getInt('generation'),expires,
      license.getString('portal_plan'),license.getBool('trial'),subject])
    const port = $os.getenv('GESTOR_LICENSE_LOCAL_PORT') || '19372'
    if (!/^[1-9][0-9]{3,4}$/.test(port) || Number(port)>65535) return deny()
    const mac = $security.hs256('gx036.check\n'+payload,key)
    const reply = $http.send({method:'POST',url:'http://127.0.0.1:'+port+'/internal/gx-license-v2',
      headers:{'Content-Type':'application/json','Cache-Control':'no-store'},
      body:JSON.stringify({payload,mac}),timeout:2})
    if (reply.statusCode !== 200 || typeof reply.json.receipt !== 'string' ||
        !$security.equal(reply.json.receipt,$security.hs256('gx036.allow\n'+mac,key))) return deny()
    const data = grant.panels.map(id => {
      const row = e.app.findRecordById('xui_panels',id)
      if (row.id !== id) throw new Error('invalid panel')
      const configs = e.app.findRecordsByFilter('xui_panel_configuration', 'panel = {:value}', '', 2, 0, {value:id})
      if (configs.length > 1) throw new Error('duplicate configuration')
      let configuration = null
      if (configs.length === 1) {
        const c = configs[0]
        if (c.getString('panel') !== id) throw new Error('invalid configuration owner')
        const dns = JSON.parse(c.getString('random_dns') || 'null') || []
        if (!Array.isArray(dns) || dns.length > 30 || dns.some(v => typeof v !== 'string' || v.length > 500)) throw new Error('invalid DNS')
        configuration = {revision: $security.sha256(JSON.stringify([c.id,c.getString('updated'),c.getString('primary_dns'),c.getString('random_dns'),c.getString('timezone'),c.getInt('display_order'),c.getInt('max_client_connections'),c.getInt('max_server_clients'),c.getString('template_language'),c.getString('trial_template')])),groupId:c.getString('group_id'),groupName:c.getString('group_name'),
          accessType:c.getString('access_type'),apiVersion:c.getString('api_version'),
          useProxy:c.getBool('use_proxy'),displayOrder:c.getInt('display_order'),
          visibility:c.getString('visibility'),timezone:c.getString('timezone'),
          primaryDns:c.getString('primary_dns'),randomDns:dns,
          templateLanguage:c.getString('template_language'),trialTemplate:c.getString('trial_template'),
          billMembershipClients:c.getBool('bill_membership_clients'),connectionsToDiscount:c.getInt('connections_to_discount'),
          singleReseller:c.getBool('single_reseller'),singleResellerId:c.getString('single_reseller_id'),
          allowRestreamer:c.getBool('allow_restreamer'),allowBulkMigration:c.getBool('allow_bulk_migration'),
          allowMultiServer:c.getBool('allow_multi_server'),maxClientConnections:c.getInt('max_client_connections'),
          maxServerClients:c.getInt('max_server_clients')}
      }
      return {id:row.id,name:row.getString('name'),revision:$security.sha256(JSON.stringify([row.id,row.getString('name'),row.getString('updated')])),status:row.getString('connection_status'),enabled:row.getBool('enabled'),configuration}
    })
    if (read('gx036-panel-bindings.json') !== raw || clock() >= expires || Math.abs(clock()-at)>5) return deny()
    return e.json(200,{success:true,data})
  } catch (_) { return deny() }
}, $apis.requireAuth('users'))

// Scoped local rename only. No upstream operations or credential changes.
routerAdd('POST', '/backend/v1/xui/tenant/panels/rename', (e) => {
  e.response.header().set('Cache-Control', 'no-store')
  const deny = () => e.json(403, {success:false, code:'ACCESS_DENIED'})
  try {
    const account = e.auth
    if (!account || account.collection().name !== 'users' || !account.getBool('verified')) return deny()
    const principal = $security.sha256(account.collection().id+'\n'+account.id)
    const read = name => toString($os.readFile(e.app.dataDir()+'/'+name)).trim()
    const key = read('identity-pb.key')
    if (!/^[0-9a-f]{64}$/.test(key)) return deny()
    // Operator-provisioned file only; never accept assignments from request data.
    const raw = read('gx036-panel-bindings.json')
    if (raw.length > 262144) return deny()
    const grants = JSON.parse(raw)
    if (!Array.isArray(grants) || grants.length > 1000) return deny()
    const owners = new Set(), companies = new Set(), panels = new Set()
    let grant = null
    for (const g of grants) {
      if (!g || Object.keys(g).sort().join(',') !== 'company,panels,principal' ||
          !/^[0-9a-f]{64}$/.test(g.principal) || !/^[0-9a-f]{32}$/.test(g.company) ||
          typeof g.principal !== 'string' || typeof g.company !== 'string' ||
          !Array.isArray(g.panels) || g.panels.length > 100 ||
          owners.has(g.principal) || companies.has(g.company)) return deny()
      owners.add(g.principal); companies.add(g.company)
      for (const id of g.panels) {
        if (typeof id !== 'string' || !/^[a-z0-9]{15}$/.test(id) || panels.has(id)) return deny()
        panels.add(id)
      }
      if (g.principal === principal) grant = g
    }
    if (!grant) return deny()
    const one = (name, field, value) => {
      const rows = e.app.findRecordsByFilter(name, field+' = {:value}', '', 2, 0, {value})
      if (rows.length !== 1) throw new Error('invalid replica')
      return rows[0]
    }
    const cid = grant.company
    const company = one('gx212_companies','portal_id',cid)
    const license = one('gx212_licenses','company',company.id)
    const holder = one('gx212_holders','company',company.id)
    const clock = () => Math.floor(Date.now()/1000)
    const at = clock(), expires = license.getInt('expires_epoch')
    if (license.getBool('suspended') || expires <= at) return deny()
    const email = account.getString('email').trim().toLowerCase()
    const subject = $security.sha256('gx212.holder\n'+cid+'\n'+holder.getString('portal_username').toLowerCase())
    if (!/^[!-~]+@[!-~]+$/.test(email) || subject !== holder.getString('subject_ref')) return deny()
    const payload = JSON.stringify([at,$security.sha256($security.randomString(48)),cid,
      principal,$security.hs256('contact\n'+email,key),company.getInt('revision'),
      company.getString('body_digest'),license.getInt('generation'),expires,
      license.getString('portal_plan'),license.getBool('trial'),subject])
    const port = $os.getenv('GESTOR_LICENSE_LOCAL_PORT') || '19372'
    if (!/^[1-9][0-9]{3,4}$/.test(port) || Number(port)>65535) return deny()
    const mac = $security.hs256('gx036.check\n'+payload,key)
    const reply = $http.send({method:'POST',url:'http://127.0.0.1:'+port+'/internal/gx-license-v2',
      headers:{'Content-Type':'application/json','Cache-Control':'no-store'},
      body:JSON.stringify({payload,mac}),timeout:2})
    if (reply.statusCode !== 200 || typeof reply.json.receipt !== 'string' ||
        !$security.equal(reply.json.receipt,$security.hs256('gx036.allow\n'+mac,key))) return deny()
    const body = new DynamicModel({panelId:'',name:'',revision:''})
    e.bindBody(body)
    if (!/^[a-z0-9]{15}$/.test(body.panelId) || !grant.panels.includes(body.panelId)) return deny()
    if (typeof body.name !== 'string' || body.name.trim().length < 1 || body.name.trim().length > 120 || /[\x00-\x1f\x7f]/.test(body.name) || !/^[0-9a-f]{64}$/.test(body.revision)) return e.json(400,{success:false,code:'INVALID_CONFIGURATION'})
    const revision = row => $security.sha256(JSON.stringify([row.id,row.getString('name'),row.getString('updated')]))
    let result = null
    e.app.runInTransaction(tx => {
      if (read('gx036-panel-bindings.json') !== raw || clock() >= expires || Math.abs(clock()-at)>5) throw new Error('authorization changed')
      const row = tx.findRecordById('xui_panels',body.panelId)
      if (row.id !== body.panelId) throw new Error('invalid panel')
      if (revision(row) !== body.revision) return
      row.set('name',body.name.trim())
      tx.save(row)
      result = {id:row.id,name:row.getString('name'),revision:revision(row)}
    })
    if (!result) return e.json(409,{success:false,code:'STALE_REVISION'})
    return e.json(200,{success:true,data:result})
  } catch (_) { return deny() }
}, $apis.requireAuth('users'), $apis.bodyLimit(4096))

// Scoped settings edit. No credential, billing or privilege changes.
routerAdd('POST', '/backend/v1/xui/tenant/panels/settings', (e) => {
  e.response.header().set('Cache-Control', 'no-store')
  const deny = () => e.json(403, {success:false, code:'ACCESS_DENIED'})
  try {
    const account = e.auth
    if (!account || account.collection().name !== 'users' || !account.getBool('verified')) return deny()
    const principal = $security.sha256(account.collection().id+'\n'+account.id)
    const read = name => toString($os.readFile(e.app.dataDir()+'/'+name)).trim()
    const key = read('identity-pb.key')
    if (!/^[0-9a-f]{64}$/.test(key)) return deny()
    // Operator-provisioned file only; never accept assignments from request data.
    const raw = read('gx036-panel-bindings.json')
    if (raw.length > 262144) return deny()
    const grants = JSON.parse(raw)
    if (!Array.isArray(grants) || grants.length > 1000) return deny()
    const owners = new Set(), companies = new Set(), panels = new Set()
    let grant = null
    for (const g of grants) {
      if (!g || Object.keys(g).sort().join(',') !== 'company,panels,principal' ||
          !/^[0-9a-f]{64}$/.test(g.principal) || !/^[0-9a-f]{32}$/.test(g.company) ||
          typeof g.principal !== 'string' || typeof g.company !== 'string' ||
          !Array.isArray(g.panels) || g.panels.length > 100 ||
          owners.has(g.principal) || companies.has(g.company)) return deny()
      owners.add(g.principal); companies.add(g.company)
      for (const id of g.panels) {
        if (typeof id !== 'string' || !/^[a-z0-9]{15}$/.test(id) || panels.has(id)) return deny()
        panels.add(id)
      }
      if (g.principal === principal) grant = g
    }
    if (!grant) return deny()
    const one = (name, field, value) => {
      const rows = e.app.findRecordsByFilter(name, field+' = {:value}', '', 2, 0, {value})
      if (rows.length !== 1) throw new Error('invalid replica')
      return rows[0]
    }
    const cid = grant.company
    const company = one('gx212_companies','portal_id',cid)
    const license = one('gx212_licenses','company',company.id)
    const holder = one('gx212_holders','company',company.id)
    const clock = () => Math.floor(Date.now()/1000)
    const at = clock(), expires = license.getInt('expires_epoch')
    if (license.getBool('suspended') || expires <= at) return deny()
    const email = account.getString('email').trim().toLowerCase()
    const subject = $security.sha256('gx212.holder\n'+cid+'\n'+holder.getString('portal_username').toLowerCase())
    if (!/^[!-~]+@[!-~]+$/.test(email) || subject !== holder.getString('subject_ref')) return deny()
    const payload = JSON.stringify([at,$security.sha256($security.randomString(48)),cid,
      principal,$security.hs256('contact\n'+email,key),company.getInt('revision'),
      company.getString('body_digest'),license.getInt('generation'),expires,
      license.getString('portal_plan'),license.getBool('trial'),subject])
    const port = $os.getenv('GESTOR_LICENSE_LOCAL_PORT') || '19372'
    if (!/^[1-9][0-9]{3,4}$/.test(port) || Number(port)>65535) return deny()
    const mac = $security.hs256('gx036.check\n'+payload,key)
    const reply = $http.send({method:'POST',url:'http://127.0.0.1:'+port+'/internal/gx-license-v2',
      headers:{'Content-Type':'application/json','Cache-Control':'no-store'},
      body:JSON.stringify({payload,mac}),timeout:2})
    if (reply.statusCode !== 200 || typeof reply.json.receipt !== 'string' ||
        !$security.equal(reply.json.receipt,$security.hs256('gx036.allow\n'+mac,key))) return deny()
    const body = new DynamicModel({panelId:'',revision:'',primaryDns:'!missing!',randomDns:'!missing!',timezone:'',displayOrder:-1})
    e.bindBody(body)
    if (!/^[a-z0-9]{15}$/.test(body.panelId) || !grant.panels.includes(body.panelId)) return deny()
    const invalid = () => e.json(400,{success:false,code:'INVALID_CONFIGURATION'})
    const dns = value => {
      if (typeof value !== 'string' || value.length > 500) throw new Error('invalid DNS')
      const v = value.trim()
      if (!v) return ''
      const m = v.match(/^(https?):\/\/([a-z0-9.-]+)(?::([0-9]{1,5}))?\/?$/i)
      if (!m || (m[3] && (Number(m[3]) < 1 || Number(m[3]) > 65535))) throw new Error('invalid DNS')
      return v.replace(/\/$/,'')
    }
    let primary, alternate
    try {
      if (typeof body.randomDns !== 'string' || body.randomDns.length > 8000) return invalid()
      primary = dns(body.primaryDns)
      alternate = Array.from(new Set(body.randomDns.split(/\r?\n/).map(dns).filter(Boolean)))
    } catch (_) { return invalid() }
    if (alternate.length > 30 || !/^[0-9a-f]{64}$/.test(body.revision) ||
        !Number.isInteger(body.displayOrder) || body.displayOrder < 0 || body.displayOrder > 1000000 ||
        typeof body.timezone !== 'string' || !/^(UTC|[A-Za-z][A-Za-z0-9_+-]*(\/[A-Za-z0-9_+-]+){1,3})$/.test(body.timezone) || body.timezone.length > 100) return invalid()
    // Restrict changes to known IANA names; this list is generated from Python zoneinfo.
    const zones = ["Africa/Abidjan","Africa/Accra","Africa/Addis_Ababa","Africa/Algiers","Africa/Asmara","Africa/Asmera","Africa/Bamako","Africa/Bangui","Africa/Banjul","Africa/Bissau","Africa/Blantyre","Africa/Brazzaville","Africa/Bujumbura","Africa/Cairo","Africa/Casablanca","Africa/Ceuta","Africa/Conakry","Africa/Dakar","Africa/Dar_es_Salaam","Africa/Djibouti","Africa/Douala","Africa/El_Aaiun","Africa/Freetown","Africa/Gaborone","Africa/Harare","Africa/Johannesburg","Africa/Juba","Africa/Kampala","Africa/Khartoum","Africa/Kigali","Africa/Kinshasa","Africa/Lagos","Africa/Libreville","Africa/Lome","Africa/Luanda","Africa/Lubumbashi","Africa/Lusaka","Africa/Malabo","Africa/Maputo","Africa/Maseru","Africa/Mbabane","Africa/Mogadishu","Africa/Monrovia","Africa/Nairobi","Africa/Ndjamena","Africa/Niamey","Africa/Nouakchott","Africa/Ouagadougou","Africa/Porto-Novo","Africa/Sao_Tome","Africa/Timbuktu","Africa/Tripoli","Africa/Tunis","Africa/Windhoek","America/Adak","America/Anchorage","America/Anguilla","America/Antigua","America/Araguaina","America/Argentina/Buenos_Aires","America/Argentina/Catamarca","America/Argentina/ComodRivadavia","America/Argentina/Cordoba","America/Argentina/Jujuy","America/Argentina/La_Rioja","America/Argentina/Mendoza","America/Argentina/Rio_Gallegos","America/Argentina/Salta","America/Argentina/San_Juan","America/Argentina/San_Luis","America/Argentina/Tucuman","America/Argentina/Ushuaia","America/Aruba","America/Asuncion","America/Atikokan","America/Atka","America/Bahia","America/Bahia_Banderas","America/Barbados","America/Belem","America/Belize","America/Blanc-Sablon","America/Boa_Vista","America/Bogota","America/Boise","America/Buenos_Aires","America/Cambridge_Bay","America/Campo_Grande","America/Cancun","America/Caracas","America/Catamarca","America/Cayenne","America/Cayman","America/Chicago","America/Chihuahua","America/Ciudad_Juarez","America/Coral_Harbour","America/Cordoba","America/Costa_Rica","America/Coyhaique","America/Creston","America/Cuiaba","America/Curacao","America/Danmarkshavn","America/Dawson","America/Dawson_Creek","America/Denver","America/Detroit","America/Dominica","America/Edmonton","America/Eirunepe","America/El_Salvador","America/Ensenada","America/Fort_Nelson","America/Fort_Wayne","America/Fortaleza","America/Glace_Bay","America/Godthab","America/Goose_Bay","America/Grand_Turk","America/Grenada","America/Guadeloupe","America/Guatemala","America/Guayaquil","America/Guyana","America/Halifax","America/Havana","America/Hermosillo","America/Indiana/Indianapolis","America/Indiana/Knox","America/Indiana/Marengo","America/Indiana/Petersburg","America/Indiana/Tell_City","America/Indiana/Vevay","America/Indiana/Vincennes","America/Indiana/Winamac","America/Indianapolis","America/Inuvik","America/Iqaluit","America/Jamaica","America/Jujuy","America/Juneau","America/Kentucky/Louisville","America/Kentucky/Monticello","America/Knox_IN","America/Kralendijk","America/La_Paz","America/Lima","America/Los_Angeles","America/Louisville","America/Lower_Princes","America/Maceio","America/Managua","America/Manaus","America/Marigot","America/Martinique","America/Matamoros","America/Mazatlan","America/Mendoza","America/Menominee","America/Merida","America/Metlakatla","America/Mexico_City","America/Miquelon","America/Moncton","America/Monterrey","America/Montevideo","America/Montreal","America/Montserrat","America/Nassau","America/New_York","America/Nipigon","America/Nome","America/Noronha","America/North_Dakota/Beulah","America/North_Dakota/Center","America/North_Dakota/New_Salem","America/Nuuk","America/Ojinaga","America/Panama","America/Pangnirtung","America/Paramaribo","America/Phoenix","America/Port-au-Prince","America/Port_of_Spain","America/Porto_Acre","America/Porto_Velho","America/Puerto_Rico","America/Punta_Arenas","America/Rainy_River","America/Rankin_Inlet","America/Recife","America/Regina","America/Resolute","America/Rio_Branco","America/Rosario","America/Santa_Isabel","America/Santarem","America/Santiago","America/Santo_Domingo","America/Sao_Paulo","America/Scoresbysund","America/Shiprock","America/Sitka","America/St_Barthelemy","America/St_Johns","America/St_Kitts","America/St_Lucia","America/St_Thomas","America/St_Vincent","America/Swift_Current","America/Tegucigalpa","America/Thule","America/Thunder_Bay","America/Tijuana","America/Toronto","America/Tortola","America/Vancouver","America/Virgin","America/Whitehorse","America/Winnipeg","America/Yakutat","America/Yellowknife","Antarctica/Casey","Antarctica/Davis","Antarctica/DumontDUrville","Antarctica/Macquarie","Antarctica/Mawson","Antarctica/McMurdo","Antarctica/Palmer","Antarctica/Rothera","Antarctica/South_Pole","Antarctica/Syowa","Antarctica/Troll","Antarctica/Vostok","Arctic/Longyearbyen","Asia/Aden","Asia/Almaty","Asia/Amman","Asia/Anadyr","Asia/Aqtau","Asia/Aqtobe","Asia/Ashgabat","Asia/Ashkhabad","Asia/Atyrau","Asia/Baghdad","Asia/Bahrain","Asia/Baku","Asia/Bangkok","Asia/Barnaul","Asia/Beirut","Asia/Bishkek","Asia/Brunei","Asia/Calcutta","Asia/Chita","Asia/Choibalsan","Asia/Chongqing","Asia/Chungking","Asia/Colombo","Asia/Dacca","Asia/Damascus","Asia/Dhaka","Asia/Dili","Asia/Dubai","Asia/Dushanbe","Asia/Famagusta","Asia/Gaza","Asia/Harbin","Asia/Hebron","Asia/Ho_Chi_Minh","Asia/Hong_Kong","Asia/Hovd","Asia/Irkutsk","Asia/Istanbul","Asia/Jakarta","Asia/Jayapura","Asia/Jerusalem","Asia/Kabul","Asia/Kamchatka","Asia/Karachi","Asia/Kashgar","Asia/Kathmandu","Asia/Katmandu","Asia/Khandyga","Asia/Kolkata","Asia/Krasnoyarsk","Asia/Kuala_Lumpur","Asia/Kuching","Asia/Kuwait","Asia/Macao","Asia/Macau","Asia/Magadan","Asia/Makassar","Asia/Manila","Asia/Muscat","Asia/Nicosia","Asia/Novokuznetsk","Asia/Novosibirsk","Asia/Omsk","Asia/Oral","Asia/Phnom_Penh","Asia/Pontianak","Asia/Pyongyang","Asia/Qatar","Asia/Qostanay","Asia/Qyzylorda","Asia/Rangoon","Asia/Riyadh","Asia/Saigon","Asia/Sakhalin","Asia/Samarkand","Asia/Seoul","Asia/Shanghai","Asia/Singapore","Asia/Srednekolymsk","Asia/Taipei","Asia/Tashkent","Asia/Tbilisi","Asia/Tehran","Asia/Tel_Aviv","Asia/Thimbu","Asia/Thimphu","Asia/Tokyo","Asia/Tomsk","Asia/Ujung_Pandang","Asia/Ulaanbaatar","Asia/Ulan_Bator","Asia/Urumqi","Asia/Ust-Nera","Asia/Vientiane","Asia/Vladivostok","Asia/Yakutsk","Asia/Yangon","Asia/Yekaterinburg","Asia/Yerevan","Atlantic/Azores","Atlantic/Bermuda","Atlantic/Canary","Atlantic/Cape_Verde","Atlantic/Faeroe","Atlantic/Faroe","Atlantic/Jan_Mayen","Atlantic/Madeira","Atlantic/Reykjavik","Atlantic/South_Georgia","Atlantic/St_Helena","Atlantic/Stanley","Australia/ACT","Australia/Adelaide","Australia/Brisbane","Australia/Broken_Hill","Australia/Canberra","Australia/Currie","Australia/Darwin","Australia/Eucla","Australia/Hobart","Australia/LHI","Australia/Lindeman","Australia/Lord_Howe","Australia/Melbourne","Australia/NSW","Australia/North","Australia/Perth","Australia/Queensland","Australia/South","Australia/Sydney","Australia/Tasmania","Australia/Victoria","Australia/West","Australia/Yancowinna","Brazil/Acre","Brazil/DeNoronha","Brazil/East","Brazil/West","CET","CST6CDT","Canada/Atlantic","Canada/Central","Canada/Eastern","Canada/Mountain","Canada/Newfoundland","Canada/Pacific","Canada/Saskatchewan","Canada/Yukon","Chile/Continental","Chile/EasterIsland","Cuba","EET","EST","EST5EDT","Egypt","Eire","Etc/GMT","Etc/GMT+0","Etc/GMT+1","Etc/GMT+10","Etc/GMT+11","Etc/GMT+12","Etc/GMT+2","Etc/GMT+3","Etc/GMT+4","Etc/GMT+5","Etc/GMT+6","Etc/GMT+7","Etc/GMT+8","Etc/GMT+9","Etc/GMT-0","Etc/GMT-1","Etc/GMT-10","Etc/GMT-11","Etc/GMT-12","Etc/GMT-13","Etc/GMT-14","Etc/GMT-2","Etc/GMT-3","Etc/GMT-4","Etc/GMT-5","Etc/GMT-6","Etc/GMT-7","Etc/GMT-8","Etc/GMT-9","Etc/GMT0","Etc/Greenwich","Etc/UCT","Etc/UTC","Etc/Universal","Etc/Zulu","Europe/Amsterdam","Europe/Andorra","Europe/Astrakhan","Europe/Athens","Europe/Belfast","Europe/Belgrade","Europe/Berlin","Europe/Bratislava","Europe/Brussels","Europe/Bucharest","Europe/Budapest","Europe/Busingen","Europe/Chisinau","Europe/Copenhagen","Europe/Dublin","Europe/Gibraltar","Europe/Guernsey","Europe/Helsinki","Europe/Isle_of_Man","Europe/Istanbul","Europe/Jersey","Europe/Kaliningrad","Europe/Kiev","Europe/Kirov","Europe/Kyiv","Europe/Lisbon","Europe/Ljubljana","Europe/London","Europe/Luxembourg","Europe/Madrid","Europe/Malta","Europe/Mariehamn","Europe/Minsk","Europe/Monaco","Europe/Moscow","Europe/Nicosia","Europe/Oslo","Europe/Paris","Europe/Podgorica","Europe/Prague","Europe/Riga","Europe/Rome","Europe/Samara","Europe/San_Marino","Europe/Sarajevo","Europe/Saratov","Europe/Simferopol","Europe/Skopje","Europe/Sofia","Europe/Stockholm","Europe/Tallinn","Europe/Tirane","Europe/Tiraspol","Europe/Ulyanovsk","Europe/Uzhgorod","Europe/Vaduz","Europe/Vatican","Europe/Vienna","Europe/Vilnius","Europe/Volgograd","Europe/Warsaw","Europe/Zagreb","Europe/Zaporozhye","Europe/Zurich","GB","GB-Eire","GMT","GMT+0","GMT-0","GMT0","Greenwich","HST","Hongkong","Iceland","Indian/Antananarivo","Indian/Chagos","Indian/Christmas","Indian/Cocos","Indian/Comoro","Indian/Kerguelen","Indian/Mahe","Indian/Maldives","Indian/Mauritius","Indian/Mayotte","Indian/Reunion","Iran","Israel","Jamaica","Japan","Kwajalein","Libya","MET","MST","MST7MDT","Mexico/BajaNorte","Mexico/BajaSur","Mexico/General","NZ","NZ-CHAT","Navajo","PRC","PST8PDT","Pacific/Apia","Pacific/Auckland","Pacific/Bougainville","Pacific/Chatham","Pacific/Chuuk","Pacific/Easter","Pacific/Efate","Pacific/Enderbury","Pacific/Fakaofo","Pacific/Fiji","Pacific/Funafuti","Pacific/Galapagos","Pacific/Gambier","Pacific/Guadalcanal","Pacific/Guam","Pacific/Honolulu","Pacific/Johnston","Pacific/Kanton","Pacific/Kiritimati","Pacific/Kosrae","Pacific/Kwajalein","Pacific/Majuro","Pacific/Marquesas","Pacific/Midway","Pacific/Nauru","Pacific/Niue","Pacific/Norfolk","Pacific/Noumea","Pacific/Pago_Pago","Pacific/Palau","Pacific/Pitcairn","Pacific/Pohnpei","Pacific/Ponape","Pacific/Port_Moresby","Pacific/Rarotonga","Pacific/Saipan","Pacific/Samoa","Pacific/Tahiti","Pacific/Tarawa","Pacific/Tongatapu","Pacific/Truk","Pacific/Wake","Pacific/Wallis","Pacific/Yap","Poland","Portugal","ROC","ROK","Singapore","Turkey","UCT","US/Alaska","US/Aleutian","US/Arizona","US/Central","US/East-Indiana","US/Eastern","US/Hawaii","US/Indiana-Starke","US/Michigan","US/Mountain","US/Pacific","US/Samoa","UTC","Universal","W-SU","WET","Zulu"]
    if (!zones.includes(body.timezone)) return invalid()
    const revision = c => $security.sha256(JSON.stringify([c.id,c.getString('updated'),c.getString('primary_dns'),c.getString('random_dns'),c.getString('timezone'),c.getInt('display_order'),c.getInt('max_client_connections'),c.getInt('max_server_clients'),c.getString('template_language'),c.getString('trial_template')]))
    let result = null
    e.app.runInTransaction(tx => {
      if (read('gx036-panel-bindings.json') !== raw || clock() >= expires || Math.abs(clock()-at)>5) throw new Error('authorization changed')
      const rows = tx.findRecordsByFilter('xui_panel_configuration','panel = {:value}','',2,0,{value:body.panelId})
      if (rows.length !== 1 || rows[0].getString('panel') !== body.panelId) throw new Error('invalid configuration')
      const c = rows[0]
      if (revision(c) !== body.revision) return
      c.set('primary_dns',primary)
      c.set('random_dns',alternate)
      c.set('timezone',body.timezone)
      c.set('display_order',body.displayOrder)
      tx.save(c)
      result = {id:body.panelId,revision:revision(c)}
    })
    if (!result) return e.json(409,{success:false,code:'STALE_REVISION'})
    return e.json(200,{success:true,data:result})
  } catch (_) { return deny() }
}, $apis.requireAuth('users'), $apis.bodyLimit(16384))

// Local profile settings only; does not enforce upstream limits.
routerAdd('POST', '/backend/v1/xui/tenant/panels/profile', (e) => {
  e.response.header().set('Cache-Control', 'no-store')
  const deny = () => e.json(403, {success:false, code:'ACCESS_DENIED'})
  try {
    const account = e.auth
    if (!account || account.collection().name !== 'users' || !account.getBool('verified')) return deny()
    const principal = $security.sha256(account.collection().id+'\n'+account.id)
    const read = name => toString($os.readFile(e.app.dataDir()+'/'+name)).trim()
    const key = read('identity-pb.key')
    if (!/^[0-9a-f]{64}$/.test(key)) return deny()
    // Operator-provisioned file only; never accept assignments from request data.
    const raw = read('gx036-panel-bindings.json')
    if (raw.length > 262144) return deny()
    const grants = JSON.parse(raw)
    if (!Array.isArray(grants) || grants.length > 1000) return deny()
    const owners = new Set(), companies = new Set(), panels = new Set()
    let grant = null
    for (const g of grants) {
      if (!g || Object.keys(g).sort().join(',') !== 'company,panels,principal' ||
          !/^[0-9a-f]{64}$/.test(g.principal) || !/^[0-9a-f]{32}$/.test(g.company) ||
          typeof g.principal !== 'string' || typeof g.company !== 'string' ||
          !Array.isArray(g.panels) || g.panels.length > 100 ||
          owners.has(g.principal) || companies.has(g.company)) return deny()
      owners.add(g.principal); companies.add(g.company)
      for (const id of g.panels) {
        if (typeof id !== 'string' || !/^[a-z0-9]{15}$/.test(id) || panels.has(id)) return deny()
        panels.add(id)
      }
      if (g.principal === principal) grant = g
    }
    if (!grant) return deny()
    const one = (name, field, value) => {
      const rows = e.app.findRecordsByFilter(name, field+' = {:value}', '', 2, 0, {value})
      if (rows.length !== 1) throw new Error('invalid replica')
      return rows[0]
    }
    const cid = grant.company
    const company = one('gx212_companies','portal_id',cid)
    const license = one('gx212_licenses','company',company.id)
    const holder = one('gx212_holders','company',company.id)
    const clock = () => Math.floor(Date.now()/1000)
    const at = clock(), expires = license.getInt('expires_epoch')
    if (license.getBool('suspended') || expires <= at) return deny()
    const email = account.getString('email').trim().toLowerCase()
    const subject = $security.sha256('gx212.holder\n'+cid+'\n'+holder.getString('portal_username').toLowerCase())
    if (!/^[!-~]+@[!-~]+$/.test(email) || subject !== holder.getString('subject_ref')) return deny()
    const payload = JSON.stringify([at,$security.sha256($security.randomString(48)),cid,
      principal,$security.hs256('contact\n'+email,key),company.getInt('revision'),
      company.getString('body_digest'),license.getInt('generation'),expires,
      license.getString('portal_plan'),license.getBool('trial'),subject])
    const port = $os.getenv('GESTOR_LICENSE_LOCAL_PORT') || '19372'
    if (!/^[1-9][0-9]{3,4}$/.test(port) || Number(port)>65535) return deny()
    const mac = $security.hs256('gx036.check\n'+payload,key)
    const reply = $http.send({method:'POST',url:'http://127.0.0.1:'+port+'/internal/gx-license-v2',
      headers:{'Content-Type':'application/json','Cache-Control':'no-store'},
      body:JSON.stringify({payload,mac}),timeout:2})
    if (reply.statusCode !== 200 || typeof reply.json.receipt !== 'string' ||
        !$security.equal(reply.json.receipt,$security.hs256('gx036.allow\n'+mac,key))) return deny()
    const body = new DynamicModel({panelId:'',revision:'',maxClientConnections:-1,maxServerClients:-1,templateLanguage:'',trialTemplate:'!missing!'})
    e.bindBody(body)
    if (!/^[a-z0-9]{15}$/.test(body.panelId) || !grant.panels.includes(body.panelId)) return deny()
    const invalid = () => e.json(400,{success:false,code:'INVALID_CONFIGURATION'})
    if (!/^[0-9a-f]{64}$/.test(body.revision) ||
        !Number.isInteger(body.maxClientConnections) || body.maxClientConnections < 0 || body.maxClientConnections > 1000000 ||
        !Number.isInteger(body.maxServerClients) || body.maxServerClients < 0 || body.maxServerClients > 100000000 ||
        typeof body.templateLanguage !== 'string' || body.templateLanguage.length > 30 || !/^[a-zA-Z]{2,8}(-[a-zA-Z0-9]{1,8})*$/.test(body.templateLanguage) ||
        typeof body.trialTemplate !== 'string' || body.trialTemplate === '!missing!' || body.trialTemplate.length > 20000 || /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(body.trialTemplate)) return invalid()
    const revision = c => $security.sha256(JSON.stringify([c.id,c.getString('updated'),c.getString('primary_dns'),c.getString('random_dns'),c.getString('timezone'),c.getInt('display_order'),c.getInt('max_client_connections'),c.getInt('max_server_clients'),c.getString('template_language'),c.getString('trial_template')]))
    let result = null
    e.app.runInTransaction(tx => {
      if (read('gx036-panel-bindings.json') !== raw || clock() >= expires || Math.abs(clock()-at)>5) throw new Error('authorization changed')
      const rows = tx.findRecordsByFilter('xui_panel_configuration','panel = {:value}','',2,0,{value:body.panelId})
      if (rows.length !== 1 || rows[0].getString('panel') !== body.panelId) throw new Error('invalid configuration')
      const c = rows[0]
      if (revision(c) !== body.revision) return
      c.set('max_client_connections',body.maxClientConnections)
      c.set('max_server_clients',body.maxServerClients)
      c.set('template_language',body.templateLanguage)
      c.set('trial_template',body.trialTemplate)
      tx.save(c)
      result = {id:body.panelId,revision:revision(c)}
    })
    if (!result) return e.json(409,{success:false,code:'STALE_REVISION'})
    return e.json(200,{success:true,data:result})
  } catch (_) { return deny() }
}, $apis.requireAuth('users'), $apis.bodyLimit(131072))
