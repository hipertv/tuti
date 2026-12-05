migrate(
  (app) => {
    // 1. Criar usuário administrador se não existir
    const users = app.findCollectionByNameOrId('_pb_users_auth_')
    try {
      app.findAuthRecordByEmail('_pb_users_auth_', 'falecomrickysilva@gmail.com')
    } catch (_) {
      const admin = new Record(users)
      admin.setEmail('falecomrickysilva@gmail.com')
      admin.setPassword('Skip@Pass')
      admin.setVerified(true)
      admin.set('name', 'Administrador IPTV')
      app.save(admin)
    }

    // 2. Configuração inicial padrão
    const settingsCol = app.findCollectionByNameOrId('settings')
    try {
      app.findFirstRecordByFilter('settings', "id != ''")
    } catch (_) {
      const s = new Record(settingsCol)
      s.set('sigma_api_url', 'https://apiiptv.quickgestor.com/api')
      s.set('sigma_api_key', '')
      s.set('sigma_panel_token', '')
      s.set('sigma_domain', '')
      s.set('sigma_master_user', 'admin_master')
      s.set('sigma_password', '')
      s.set('sigma_auth_mode', 'token')
      s.set('mp_access_token', '')
      s.set('mp_public_key', '')
      s.set('sync_status', 'pending')
      s.set('last_sync_at', '')
      app.save(s)
    }
  },
  (app) => {
    // rollback
  },
)
