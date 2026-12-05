migrate(
  (app) => {
    // A conta administrativa deve ser provisionada no ambiente isolado.
    // 2. Configuração inicial padrão
    const settingsCol = app.findCollectionByNameOrId('settings')
    try {
      app.findFirstRecordByFilter('settings', "id != ''")
    } catch (_) {
      const s = new Record(settingsCol)
      s.set('sigma_api_url', '')
      s.set('sigma_api_key', '')
      s.set('sigma_panel_token', '')
      s.set('sigma_domain', '')
      s.set('sigma_master_user', '')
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
