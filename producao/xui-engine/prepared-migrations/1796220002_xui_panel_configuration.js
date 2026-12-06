migrate((app) => {

  const panels = app.findCollectionByNameOrId(
    "xui_panels"
  )

  const collection = new Collection({
    type: "base",
    name: "xui_panel_configuration",

    listRule: null,
    viewRule: null,
    createRule: null,
    updateRule: null,
    deleteRule: null,

    fields: [

      {
        name: "panel",
        type: "relation",
        collectionId: panels.id,
        required: true,
        maxSelect: 1,
        cascadeDelete: false
      },

      {
        name: "group_id",
        type: "text",
        max: 19,
        required: true
      },
      {
        name: "group_name",
        type: "text",
        max: 255
      },
      {
        name: "access_type",
        type: "select",
        values: ["admin", "reseller"],
        maxSelect: 1,
        required: true
      },
      {
        name: "api_version",
        type: "select",
        values: ["1", "2"],
        maxSelect: 1
      },
      {
        name: "use_proxy",
        type: "bool"
      },
      {
        name: "display_order",
        type: "number",
        min: 0,
        onlyInt: true
      },
      {
        name: "visibility",
        type: "select",
        values: ["active", "inactive", "hidden"],
        maxSelect: 1
      },
      {
        name: "timezone",
        type: "text",
        max: 100
      },
      {
        name: "save_action",
        type: "text",
        max: 100
      },
      {
        name: "primary_dns",
        type: "text",
        max: 500
      },
      {
        name: "random_dns",
        type: "json",
        maxSize: 16384
      },
      {
        name: "default_password_ciphertext",
        type: "text",
        max: 8192,
        hidden: true
      },
      {
        name: "trial_template",
        type: "text",
        max: 20000
      },
      {
        name: "template_language",
        type: "text",
        max: 30
      },
      {
        name: "bill_membership_clients",
        type: "bool"
      },
      {
        name: "connections_to_discount",
        type: "number",
        min: 0,
        onlyInt: true
      },
      {
        name: "single_reseller",
        type: "bool"
      },
      {
        name: "single_reseller_id",
        type: "text",
        max: 100
      },
      {
        name: "allow_restreamer",
        type: "bool"
      },
      {
        name: "allow_bulk_migration",
        type: "bool"
      },
      {
        name: "allow_multi_server",
        type: "bool"
      },
      {
        name: "max_client_connections",
        type: "number",
        min: 0,
        onlyInt: true
      },
      {
        name: "max_server_clients",
        type: "number",
        min: 0,
        onlyInt: true
      },
      {
        name: "created",
        type: "autodate",
        onCreate: true
      },
      {
        name: "updated",
        type: "autodate",
        onCreate: true,
        onUpdate: true
      }

    ],

    indexes: [
      "CREATE UNIQUE INDEX idx_xui_panel_config_panel ON xui_panel_configuration (panel)"
    ]

  })

  app.save(collection)

}, (app) => {

  const collection = app.findCollectionByNameOrId(
    "xui_panel_configuration"
  )

  app.delete(collection)

})
