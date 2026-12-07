// 0012 — campo last_sync_at em xui_servers (clients já tem remote_id desde 0002).
// Idempotente: guarda getByName antes de cada alteração; nunca toca em registros.
/// <reference path="../types.d.ts" />
migrate(
  (app) => {
    const collection = app.findCollectionByNameOrId('xui_servers')
    if (!collection.fields.getByName('last_sync_at')) {
      collection.fields.add(new Field({ type: 'date', name: 'last_sync_at' }))
    }
    app.save(collection)
  },
  (app) => {
    try {
      const collection = app.findCollectionByNameOrId('xui_servers')
      if (collection.fields.getByName('last_sync_at')) {
        collection.fields.removeByName('last_sync_at')
      }
      app.save(collection)
    } catch (_) {}
  },
)
