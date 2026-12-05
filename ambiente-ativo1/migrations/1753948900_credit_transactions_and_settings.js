///
/// Migration 1753948900: coleção `credit_transactions` (espelho das transações de
/// créditos da Sigma API) + campos de sync automática em `settings` + flag de
/// remoção em `clients`.
///
/// Obs.: os campos `auto_sync_enabled` / `auto_sync_interval_minutes` podem já
/// existir (migration 1753948801). Aqui a criação é idempotente: só adiciona
/// quando o campo ainda não existe.
///

migrate(
  (app) => {
    // ---- settings: campos de sync automática (idempotente) ----
    const settings = app.findCollectionByNameOrId('settings')

    function hasField(col, name) {
      try {
        return col.fields.getByName(name) != null
      } catch (err) {
        return false
      }
    }

    if (!hasField(settings, 'auto_sync_enabled')) {
      settings.fields.add(new BoolField({ name: 'auto_sync_enabled' }))
    }
    if (!hasField(settings, 'auto_sync_interval_minutes')) {
      settings.fields.add(new NumberField({ name: 'auto_sync_interval_minutes', onlyInt: true }))
    }
    if (!hasField(settings, 'sync_last_error')) {
      settings.fields.add(new TextField({ name: 'sync_last_error' }))
    }
    app.save(settings)

    // ---- clients: flag de remoção no Sigma (preserva histórico) ----
    const clients = app.findCollectionByNameOrId('clients')
    if (!hasField(clients, 'sigma_removed')) {
      clients.fields.add(new BoolField({ name: 'sigma_removed' }))
    }
    app.save(clients)

    // ---- credit_transactions ----
    let col
    try {
      col = app.findCollectionByNameOrId('credit_transactions')
    } catch (err) {
      col = null
    }

    if (!col) {
      const creditTransactions = new Collection({
        name: 'credit_transactions',
        type: 'base',
        listRule: "@request.auth.id = \"u4xy37nvq6o4gpz\"",
        viewRule: "@request.auth.id = \"u4xy37nvq6o4gpz\"",
        createRule: null,
        updateRule: null,
        deleteRule: null,
        fields: [
          new TextField({ name: 'dedupe_key' }),
          new NumberField({ name: 'credits' }),
          new TextField({ name: 'action' }),
          new TextField({ name: 'type' }),
          new TextField({ name: 'source_user' }),
          new TextField({ name: 'destination_user' }),
          new TextField({ name: 'customer' }),
          new TextField({ name: 'note' }),
          new TextField({ name: 'reference' }),
          new TextField({ name: 'sigma_created_at' }),
          new JSONField({ name: 'raw', maxSize: 2000000 }),
          new BoolField({ name: 'sigma_removed' }),
        ],
      })

      app.save(creditTransactions)
    }
  },
  (app) => {
    try {
      const col = app.findCollectionByNameOrId('credit_transactions')
      app.delete(col)
    } catch (err) {
      // coleção já inexistente — down idempotente
    }
  },
)
