/// <reference path="../pb_data/types.d.ts" />
// A ATUALIZA — campos de créditos de revendedor na fatura (lançamento só
// depois da confirmação do Pix no Mercado Pago) + campo de rastreio.
migrate(
  (app) => {
    const col = app.findCollectionByNameOrId('invoices')

    function hasField(name) {
      const fields = col.fields
      for (let i = 0; i < fields.length; i++) {
        if (fields[i].name === name) return true
      }
      return false
    }

    if (!hasField('credits_amount')) {
      col.fields.add(new Field({ name: 'credits_amount', type: 'number' }))
    }
    if (!hasField('credits_applied')) {
      col.fields.add(new Field({ name: 'credits_applied', type: 'bool' }))
    }
    if (!hasField('mp_preference_id')) {
      col.fields.add(new Field({ name: 'mp_preference_id', type: 'text' }))
    }
    app.save(col)
  },
  (app) => {
    const col = app.findCollectionByNameOrId('invoices')
    const keep = []
    const fields = col.fields
    for (let i = 0; i < fields.length; i++) {
      const f = fields[i]
      if (['credits_amount', 'credits_applied', 'mp_preference_id'].indexOf(f.name) === -1) {
        keep.push(f)
      }
    }
    col.setFields(keep)
    app.save(col)
  },
)
