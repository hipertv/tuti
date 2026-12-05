migrate((app) => {

  const panels =
    app.findCollectionByNameOrId(
      'xui_panels'
    )

  const credentials = new Collection({
    type: 'base',
    name: 'xui_credentials'
  })

  credentials.listRule = null
  credentials.viewRule = null
  credentials.createRule = null
  credentials.updateRule = null
  credentials.deleteRule = null

  credentials.fields.add(
    new RelationField({
      name: 'panel',
      collectionId: panels.id,
      required: true,
      maxSelect: 1,
      cascadeDelete: false
    })
  )

  credentials.fields.add(
    new TextField({
      name: 'ciphertext',
      required: true,
      hidden: true,
      max: 8192
    })
  )

  credentials.fields.add(
    new NumberField({
      name: 'key_version',
      required: true,
      min: 1
    })
  )

  credentials.fields.add(
    new AutodateField({
      name: 'created',
      onCreate: true
    })
  )

  credentials.fields.add(
    new AutodateField({
      name: 'updated',
      onCreate: true,
      onUpdate: true
    })
  )

  app.save(credentials)

  const saved =
    app.findCollectionByNameOrId(
      'xui_credentials'
    )

  saved.addIndex(
    'idx_xui_credentials_panel',
    true,
    'panel',
    ''
  )

  app.save(saved)

})
