migrate((app) => {

  const panels =
    app.findCollectionByNameOrId(
      'xui_panels'
    )

  const users =
    app.findCollectionByNameOrId(
      'users'
    )

  const collection = new Collection({

    type: 'base',

    name: 'xui_plans',

    listRule: null,

    viewRule: null,

    createRule: null,

    updateRule: null,

    deleteRule: null

  })

  collection.fields.add(
    new RelationField({

      name: 'panel',

      required: true,

      collectionId: panels.id,

      maxSelect: 1,

      cascadeDelete: false

    })
  )

  collection.fields.add(
    new RelationField({

      name: 'owner',

      required: true,

      collectionId: users.id,

      maxSelect: 1,

      cascadeDelete: false

    })
  )

  collection.fields.add(
    new TextField({

      name: 'name',

      required: true,

      max: 150

    })
  )

  collection.fields.add(
    new TextField({

      name: 'remote_package_id',

      required: true,

      max: 10,

      pattern: '^[1-9][0-9]{0,9}$'

    })
  )

  collection.fields.add(
    new TextField({

      name: 'remote_package_name',

      required: true,

      max: 255

    })
  )

  collection.fields.add(
    new JSONField({

      name: 'remote_bouquets_json',

      maxSize: 131072

    })
  )

  collection.fields.add(
    new JSONField({

      name: 'remote_package_json',

      maxSize: 131072

    })
  )

  collection.fields.add(
    new NumberField({

      name: 'sort_order',

      onlyInt: true,

      min: -1000000,

      max: 1000000

    })
  )

  collection.fields.add(
    new SelectField({

      name: 'status',

      required: true,

      maxSelect: 1,

      values: [
        'active',
        'inactive'
      ]

    })
  )

  collection.fields.add(
    new BoolField({

      name: 'is_test'

    })
  )

  collection.fields.add(
    new BoolField({

      name: 'show_quick_test'

    })
  )

  collection.fields.add(
    new BoolField({

      name: 'adult_content'

    })
  )

  collection.fields.add(
    new NumberField({

      name: 'price',

      min: 0,

      max: 1000000

    })
  )

  collection.fields.add(
    new NumberField({

      name: 'my_price',

      min: 0,

      max: 1000000

    })
  )

  collection.fields.add(
    new BoolField({

      name: 'has_custom_price'

    })
  )

  collection.fields.add(
    new NumberField({

      name: 'credits',

      onlyInt: true,

      min: 0,

      max: 1000000

    })
  )

  collection.fields.add(
    new NumberField({

      name: 'connections',

      required: true,

      onlyInt: true,

      min: 1,

      max: 1000

    })
  )

  collection.fields.add(
    new NumberField({

      name: 'duration_value',

      required: true,

      onlyInt: true,

      min: 1,

      max: 1000000

    })
  )

  collection.fields.add(
    new SelectField({

      name: 'duration_unit',

      required: true,

      maxSelect: 1,

      values: [

        'minutes',

        'hours',

        'days',

        'months',

        'years'

      ]

    })
  )

  collection.fields.add(
    new TextField({

      name: 'template_text',

      max: 20000

    })
  )

  collection.fields.add(
    new TextField({

      name: 'catalogue_verified_at',

      max: 50

    })
  )

  collection.fields.add(
    new SelectField({

      name: 'execution_status',

      required: true,

      maxSelect: 1,

      values: [

        'pending',

        'verified',

        'blocked'

      ]

    })
  )

  collection.fields.add(
    new AutodateField({

      name: 'created',

      onCreate: true

    })
  )

  collection.fields.add(
    new AutodateField({

      name: 'updated',

      onCreate: true,

      onUpdate: true

    })
  )

  collection.indexes = [

    'CREATE INDEX idx_xui_plans_panel ON xui_plans (panel)',

    'CREATE INDEX idx_xui_plans_owner ON xui_plans (owner)',

    'CREATE INDEX idx_xui_plans_package ON xui_plans (panel, remote_package_id)',

    'CREATE INDEX idx_xui_plans_order ON xui_plans (panel, sort_order)',

    'CREATE INDEX idx_xui_plans_quick ON xui_plans (owner, status, is_test, show_quick_test)'

  ]

  app.save(collection)

}, (app) => {

  const collection =
    app.findCollectionByNameOrId(
      'xui_plans'
    )

  const records =
    app.findRecordsByFilter(
      'xui_plans',
      '',
      '',
      1,
      0
    )

  if (records.length > 0) {

    throw new Error(
      'ROLLBACK_BLOCKED_EXISTING_PLANS'
    )

  }

  app.delete(collection)

})
