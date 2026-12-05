/// <reference path="../pb_data/types.d.ts" />
// Migração: campos de remoção (soft-delete) na sync para servidores e planos.
// A sync automática marca com sigma_removed=true (e is_active=false nos planos)
// tudo que não vier mais da API Sigma — o painel deixa de exibi-los em tempo
// real sem apagar o histórico.
// Idempotente: só adiciona o campo se ele ainda não existir na coleção.

migrate(
  (app) => {
    const targets = ['servers', 'plans']
    for (const name of targets) {
      let col
      try {
        col = app.findCollectionByNameOrId(name)
      } catch (e) {
        continue // coleção não existe ainda — nada a fazer
      }
      const hasField = col.fields.some((f) => f.name === 'sigma_removed')
      if (hasField) continue
      col.fields.add(new Field({ name: 'sigma_removed', type: 'bool' }))
      app.save(col)
    }
  },
  (app) => {
    // rollback: remove os campos se existirem
    for (const name of ['servers', 'plans']) {
      let col
      try {
        col = app.findCollectionByNameOrId(name)
      } catch (e) {
        continue
      }
      const hasField = col.fields.some((f) => f.name === 'sigma_removed')
      if (!hasField) continue
      col.fields.removeByName('sigma_removed')
      app.save(col)
    }
  },
)
