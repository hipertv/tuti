///
/// Migration 1753948905: alinha a coleção `credit_transactions` com o upsert da
/// sigma_sync.pb.js e marca remoções reais da Sigma sem apagar histórico.
///
migrate(
  (app) => {
    // ---- credit_transactions: campos usados pelo sigmaUpsertCreditTransaction ----
    const col = app.findCollectionByNameOrId('credit_transactions')

    function hasField(c, name) {
      try {
        return c.fields.getByName(name) != null
      } catch (err) {
        return false
      }
    }

    const wanted = [
      ['dedupe_key', 'text'],
      ['credits', 'number'],
      ['action', 'text'],
      ['type', 'text'],
      ['source_user', 'text'],
      ['destination_user', 'text'],
      ['customer', 'text'],
      ['note', 'text'],
      ['reference', 'text'],
      ['sigma_created_at', 'text'],
      ['source_credits_before', 'number'],
      ['source_credits_after', 'number'],
      ['destination_credits_before', 'number'],
      ['destination_credits_after', 'number'],
      ['customer_username', 'text'],
      ['private_note', 'text'],
      ['transaction_at', 'text'],
    ]

    if (!hasField(col, 'raw')) {
      col.fields.add(new JSONField({ name: 'raw', maxSize: 2000000 }))
    }
    if (!hasField(col, 'sigma_removed')) {
      col.fields.add(new BoolField({ name: 'sigma_removed' }))
    }

    for (const pair of wanted) {
      if (!hasField(col, pair[0])) {
        if (pair[1] === 'number') {
          col.fields.add(new NumberField({ name: pair[0] }))
        } else {
          col.fields.add(new TextField({ name: pair[0] }))
        }
      }
    }
    app.save(col)

    // ---- resellers: mesma flag de remoção (preserva histórico) ----
    const resellers = app.findCollectionByNameOrId('resellers')
    if (!hasField(resellers, 'sigma_removed')) {
      resellers.fields.add(new BoolField({ name: 'sigma_removed' }))
    }
    app.save(resellers)
  },
  (app) => {
    // down idempotente: nada a desfazer que não seja risco de perda de dados
  },
)
