migrate((app) => {

  function createPrivateCollection(name, fields) {

    const collection = new Collection({
      type: "base",
      name: name
    })

    collection.listRule = null
    collection.viewRule = null
    collection.createRule = null
    collection.updateRule = null
    collection.deleteRule = null

    for (const field of fields) {
      collection.fields.add(field)
    }

    app.save(collection)

    return app.findCollectionByNameOrId(name)
  }

  const panels = createPrivateCollection(
    "xui_panels",
    [
      new TextField({
        name: "name",
        required: true,
        max: 150
      }),

      new TextField({
        name: "base_url",
        required: true,
        max: 500
      }),

      new TextField({
        name: "api_type",
        required: true,
        max: 30
      }),

      new TextField({
        name: "master_username",
        max: 150
      }),

      new TextField({
        name: "credential_ref",
        max: 255
      }),

      new TextField({
        name: "xui_version",
        max: 100
      }),

      new TextField({
        name: "xui_build",
        max: 100
      }),

      new TextField({
        name: "connection_status",
        max: 50
      }),

      new BoolField({
        name: "enabled"
      }),

      new BoolField({
        name: "auto_sync_enabled"
      }),

      new NumberField({
        name: "sync_interval_minutes"
      }),

      new TextField({
        name: "last_verified_at"
      }),

      new TextField({
        name: "last_sync_at"
      }),

      new AutodateField({
        name: "created",
        onCreate: true
      }),

      new AutodateField({
        name: "updated",
        onCreate: true,
        onUpdate: true
      })
    ]
  )

  const capabilities = createPrivateCollection(
    "xui_capabilities",
    [
      new RelationField({
        name: "panel",
        collectionId: panels.id,
        required: true,
        maxSelect: 1,
        cascadeDelete: false
      }),

      new TextField({
        name: "operation",
        required: true,
        max: 100
      }),

      new TextField({
        name: "api_action",
        max: 150
      }),

      new TextField({
        name: "http_method",
        max: 10
      }),

      new TextField({
        name: "verification_status",
        max: 50
      }),

      new BoolField({
        name: "supported"
      }),

      new BoolField({
        name: "write_operation"
      }),

      new TextField({
        name: "verified_at"
      }),

      new TextField({
        name: "notes",
        max: 2000
      })
    ]
  )

  capabilities.addIndex(
    "idx_xui_capability_unique",
    true,
    "panel, operation",
    ""
  )

  app.save(capabilities)

  const syncRuns = createPrivateCollection(
    "xui_sync_runs",
    [
      new RelationField({
        name: "panel",
        collectionId: panels.id,
        required: true,
        maxSelect: 1,
        cascadeDelete: false
      }),

      new TextField({
        name: "operation",
        required: true,
        max: 100
      }),

      new TextField({
        name: "status",
        max: 50
      }),

      new TextField({
        name: "started_at"
      }),

      new TextField({
        name: "finished_at"
      }),

      new NumberField({
        name: "records_read"
      }),

      new NumberField({
        name: "records_created"
      }),

      new NumberField({
        name: "records_updated"
      }),

      new NumberField({
        name: "records_failed"
      }),

      new BoolField({
        name: "complete_snapshot"
      }),

      new TextField({
        name: "error_summary",
        max: 2000
      })
    ]
  )

  syncRuns.addIndex(
    "idx_xui_sync_panel",
    false,
    "panel",
    ""
  )

  app.save(syncRuns)

})
