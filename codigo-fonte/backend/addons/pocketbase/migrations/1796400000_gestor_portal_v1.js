// Extensão aditiva do PocketBase já utilizado pelo Gestor.
// Todas as coleções são privadas e do tipo base. Nenhuma autentica pessoas.
migrate((app) => {
  const names = ['gx212_companies', 'gx212_holders', 'gx212_licenses']
  if (app.findAllCollections().some(c => names.includes(c.name))) {
    throw new Error('GX212_COLLECTION_ALREADY_EXISTS')
  }
  function save(name, fields, unique) {
    const c = new Collection({
      name, type: 'base',
      listRule: null, viewRule: null, createRule: null, updateRule: null, deleteRule: null,
      fields, indexes: unique.map(k => 'CREATE UNIQUE INDEX idx_' + name + '_' + k + ' ON ' + name + '(' + k + ')')
    })
    app.save(c)
    return c
  }
  const text = (name, max) => ({name, type: 'text', max, required: true})
  const number = name => ({name, type: 'number', required: true, onlyInt: true, min: 1, max: 9007199254740991})
  const company = save(names[0], [
    text('portal_id',32), text('display_name',120), text('slug',30),
    number('revision'), text('body_digest',64), number('applied_at')
  ], ['portal_id','slug'])
  const link = () => ({name:'company', type:'relation', collectionId:company.id, required:true, maxSelect:1, cascadeDelete:false})
  save(names[1], [link(), text('subject_ref',64), text('portal_username',64)], ['company','subject_ref'])
  save(names[2], [
    link(), text('portal_plan',32), number('generation'), number('expires_epoch'),
    {name:'trial',type:'bool'}, {name:'suspended',type:'bool'}
  ], ['company'])
}, () => {
  // Uma reversão do serviço deve conservar os registros sincronizados.
  throw new Error('GX212_PRESERVE_DATA_DISABLE_SYNC_INSTEAD')
})
