// 0013 — campos api_key e master_password em xui_servers.
// Sem eles, o teste de conexão real nunca sai do estado "aguardando credencial"
// (a lib de sync exige api_key OU master_username/master_password).
// Idempotente: guard getByName antes de cada alteração; nunca toca em registros.
/// <reference path="../types.d.ts" />
migrate(
  (app) => {
    const collection = app.findCollectionByNameOrId('xui_servers')
    if (!collection.fields.getByName('api_key')) {
      collection.fields.add(new Field({ type: 'text', name: 'api_key' }))
    }
    if (!collection.fields.getByName('master_password')) {
      collection.fields.add(new Field({ type: 'text', name: 'master_password' }))
    }
    app.save(collection)
  },
  (app) => {
    try {
      const collection = app.findCollectionByNameOrId('xui_servers')
      if (collection.fields.getByName('api_key')) {
        collection.fields.removeByName('api_key')
      }
      if (collection.fields.getByName('master_password')) {
        collection.fields.removeByName('master_password')
      }
      app.save(collection)
    } catch (_) {}
  },
)
