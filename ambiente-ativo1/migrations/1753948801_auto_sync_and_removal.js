/// <reference path="../pb_data/types.d.ts" />
// Sincronização automática com a API Sigma + flag de "removido no Sigma".
//
// - settings.auto_sync_enabled (bool, padrão true)
// - settings.auto_sync_interval_minutes (number, padrão 15; opções 5/15/30/60)
// - clients.sigma_removed (bool) — quando o Sigma deixa de devolver um cliente,
//   ele é MARCADO (e não apagado) para preservar o histórico de faturas/renovações.
//
// A sincronização em si vive em iptv_saas.pb.js como a função global
// sigmaSyncAll (declarações `function` no topo do arquivo viram globais no JSVM;
// `const` arrow functions NÃO — ver ReferenceError histórico v0.0.19).
migrate(
  (app) => {
    const settingsCol = app.findCollectionByNameOrId('settings')

    function hasField(col, name) {
      const fields = col.fields
      for (let i = 0; i < fields.length; i++) {
        if (fields[i].name === name) return true
      }
      return false
    }

    if (!hasField(settingsCol, 'auto_sync_enabled')) {
      settingsCol.fields.add(new Field({ name: 'auto_sync_enabled', type: 'bool' }))
    }
    if (!hasField(settingsCol, 'auto_sync_interval_minutes')) {
      settingsCol.fields.add(new Field({ name: 'auto_sync_interval_minutes', type: 'number' }))
    }
    app.save(settingsCol)

    const clientsCol = app.findCollectionByNameOrId('clients')
    if (!hasField(clientsCol, 'sigma_removed')) {
      clientsCol.fields.add(new Field({ name: 'sigma_removed', type: 'bool' }))
    }
    app.save(clientsCol)

    // Padrões: auto-sync ligado a cada 15 min; nada marcado como removido ainda.
    try {
      const s = app.findFirstRecordByFilter('settings', "id != ''")
      if (s.getBool('auto_sync_enabled') === false) {
        s.set('auto_sync_enabled', false)
      }
      if (s.getInt('auto_sync_interval_minutes') <= 0) {
        s.set('auto_sync_interval_minutes', 15)
      }
      app.save(s)
    } catch (_) {}

    // Clientes não vistos por nenhuma sincronização que ainda não tenham a flag:
    // mantém false (nada foi removido até prova em contrário).
    try {
      const unseen = app.findRecordsByFilter(
        'clients',
        'sigma_removed = "" && sigma_removed != true',
        '-created',
        0,
        0,
      )
      for (const rec of unseen) {
        rec.set('sigma_removed', false)
        app.save(rec)
      }
    } catch (_) {}
  },
  (app) => {
    const clientsCol = app.findCollectionByNameOrId('clients')
    const keep = []
    const fields = clientsCol.fields
    for (let i = 0; i < fields.length; i++) {
      if (fields[i].name !== 'sigma_removed') keep.push(fields[i])
    }
    clientsCol.setFields(keep)
    app.save(clientsCol)

    const settingsCol = app.findCollectionByNameOrId('settings')
    const keepS = []
    const sFields = settingsCol.fields
    for (let i = 0; i < sFields.length; i++) {
      if (['auto_sync_enabled', 'auto_sync_interval_minutes'].indexOf(sFields[i].name) === -1) {
        keepS.push(sFields[i])
      }
    }
    settingsCol.setFields(keepS)
    app.save(settingsCol)
  },
)
