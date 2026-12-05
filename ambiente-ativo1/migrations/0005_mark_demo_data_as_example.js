migrate(
  (app) => {
    // Marca os registros da seed de demonstração (migration 0003) com o prefixo [EXEMPLO],
    // para que nunca se passem por dados reais de produção.
    const marks = [
      { col: 'clients', fields: ['name', 'email'] },
      { col: 'resellers', fields: ['name', 'contact_email'] },
      { col: 'servers', fields: ['name'] },
      { col: 'plans', fields: ['name'] },
      { col: 'invoices', fields: ['client_name'] },
    ]
    for (const m of marks) {
      let col
      try {
        col = app.findCollectionByNameOrId(m.col)
      } catch (_) {
        continue
      }
      const records = app.findRecordsByFilter(col, 'id != ""', '-created', 500, 0)
      for (const rec of records) {
        let touched = false
        for (const f of m.fields) {
          const original = rec.getString(f)
          if (original && !original.startsWith('[EXEMPLO]')) {
            rec.set(f, '[EXEMPLO] ' + original)
            touched = true
          }
        }
        if (touched) app.save(rec)
      }
    }
  },
  (app) => {},
)
