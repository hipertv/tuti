migrate((app) => {

  const users =
    app.findCollectionByNameOrId('users')

  const panels =
    app.findCollectionByNameOrId('xui_panels')

  const plans =
    app.findCollectionByNameOrId('xui_plans')

  const collection = new Collection({

    type: 'base',

    name: 'xui_trial_requests',

    listRule: null,
    viewRule: null,
    createRule: null,
    updateRule: null,
    deleteRule: null,

    fields: [

      {
        name: 'owner',
        type: 'relation',
        collectionId: users.id,
        required: true,
        maxSelect: 1,
        cascadeDelete: false
      },

      {
        name: 'panel',
        type: 'relation',
        collectionId: panels.id,
        required: true,
        maxSelect: 1,
        cascadeDelete: false
      },

      {
        name: 'plan',
        type: 'relation',
        collectionId: plans.id,
        required: true,
        maxSelect: 1,
        cascadeDelete: false
      },

      {
        name: 'request_key',
        type: 'text',
        required: true,
        max: 64,
        pattern: '^[a-zA-Z0-9_-]{16,64}$'
      },

      {
        name: 'status',
        type: 'select',
        required: true,
        maxSelect: 1,
        values: [
          'pending',
          'sending',
          'confirmed',
          'rejected',
          'uncertain'
        ]
      },

      {
        name: 'generated_username',
        type: 'text',
        required: true,
        max: 32,
        pattern: '^[a-zA-Z0-9]{8,32}$'
      },

      {
        name: 'credentials_ciphertext',
        type: 'text',
        hidden: true,
        max: 16384
      },

      {
        name: 'remote_package_id',
        type: 'text',
        required: true,
        max: 10,
        pattern: '^[1-9][0-9]{0,9}$'
      },

      {
        name: 'remote_line_id',
        type: 'text',
        max: 10,
        pattern: '^[1-9][0-9]{0,9}$'
      },

      {
        name: 'duration_seconds',
        type: 'number',
        required: true,
        onlyInt: true,
        min: 60,
        max: 604800
      },

      {
        name: 'connections',
        type: 'number',
        required: true,
        onlyInt: true,
        min: 1,
        max: 1000
      },

      {
        name: 'adult_content',
        type: 'bool'
      },

      {
        name: 'expected_expiry',
        type: 'number',
        onlyInt: true,
        min: 0,
        max: 4102444800
      },

      {
        name: 'confirmed_expiry',
        type: 'number',
        onlyInt: true,
        min: 0,
        max: 4102444800
      },

      {
        name: 'plan_snapshot',
        type: 'json',
        maxSize: 131072
      },

      {
        name: 'error_code',
        type: 'text',
        max: 100,
        pattern: '^[A-Z0-9_]*$'
      },

      {
        name: 'started_at',
        type: 'text',
        max: 50
      },

      {
        name: 'confirmed_at',
        type: 'text',
        max: 50
      },

      {
        name: 'created',
        type: 'autodate',
        onCreate: true,
        onUpdate: false
      },

      {
        name: 'updated',
        type: 'autodate',
        onCreate: true,
        onUpdate: true
      }

    ],

    indexes: [

      'CREATE UNIQUE INDEX idx_xui_trial_request_key ON xui_trial_requests (owner, request_key)',

      'CREATE UNIQUE INDEX idx_xui_trial_username ON xui_trial_requests (panel, generated_username)',

      "CREATE UNIQUE INDEX idx_xui_trial_pending ON xui_trial_requests (owner, plan) WHERE status IN ('pending', 'sending', 'uncertain')",

      'CREATE INDEX idx_xui_trial_panel ON xui_trial_requests (panel)',

      'CREATE INDEX idx_xui_trial_status ON xui_trial_requests (status)',

      'CREATE INDEX idx_xui_trial_created ON xui_trial_requests (created)'

    ]

  })

  app.save(collection)

}, (app) => {

  throw new Error(
    'TRIAL_HISTORY_REMOVAL_BLOCKED'
  )

})
