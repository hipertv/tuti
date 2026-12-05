///
/// Migration 1754000001: modelos de mensagem de cobrança (`billing_templates`)
/// com os 4 gatilhos padrão e o histórico de envios (`billing_messages`).
/// Idempotente: só cria o que ainda não existe.
///

migrate(
  (app) => {
    let templates
    try {
      templates = app.findCollectionByNameOrId('billing_templates')
    } catch (err) {
      templates = null
    }
    if (!templates) {
      templates = new Collection({
        name: 'billing_templates',
        type: 'base',
        listRule: "@request.auth.id = \"u4xy37nvq6o4gpz\"",
        viewRule: "@request.auth.id = \"u4xy37nvq6o4gpz\"",
        createRule: null,
        updateRule: "@request.auth.id = \"u4xy37nvq6o4gpz\"",
        deleteRule: null,
        fields: [
          new TextField({ name: 'trigger', required: true }),
          new TextField({ name: 'title' }),
          new TextField({ name: 'body' }),
          new BoolField({ name: 'active' }),
        ],
      })
      app.save(templates)
    }

    let messages
    try {
      messages = app.findCollectionByNameOrId('billing_messages')
    } catch (err) {
      messages = null
    }
    if (!messages) {
      messages = new Collection({
        name: 'billing_messages',
        type: 'base',
        listRule: "@request.auth.id = \"u4xy37nvq6o4gpz\"",
        viewRule: "@request.auth.id = \"u4xy37nvq6o4gpz\"",
        createRule: null,
        updateRule: null,
        deleteRule: null,
        fields: [
          new TextField({ name: 'dedupe_key' }),
          new TextField({ name: 'trigger' }),
          new TextField({ name: 'client_id' }),
          new TextField({ name: 'client_username' }),
          new TextField({ name: 'client_name' }),
          new TextField({ name: 'whatsapp' }),
          new TextField({ name: 'message' }),
          new TextField({ name: 'status' }),
          new TextField({ name: 'error' }),
          new TextField({ name: 'due_date' }),
          new TextField({ name: 'sent_at' }),
        ],
      })
      app.save(messages)
    }


    function ensureField(col, name, kind, required) {
      let existing = null

      try {
        existing = col.fields.getByName(name)
      } catch (_) {}

      if (existing) return

      if (kind === 'bool') {
        col.fields.add(new BoolField({
          name: name
        }))
      } else {
        col.fields.add(new TextField({
          name: name,
          required: required === true
        }))
      }
    }

    const adminRule = "@request.auth.id = \"u4xy37nvq6o4gpz\""

    templates = app.findCollectionByNameOrId(
      'billing_templates'
    )

    ensureField(templates, 'trigger', 'text', true)
    ensureField(templates, 'title', 'text', false)
    ensureField(templates, 'body', 'text', false)
    ensureField(templates, 'active', 'bool', false)

    templates.listRule = adminRule
    templates.viewRule = adminRule
    templates.createRule = null
    templates.updateRule = adminRule
    templates.deleteRule = null

    app.save(templates)

    messages = app.findCollectionByNameOrId(
      'billing_messages'
    )

    for (const field of [
      'dedupe_key',
      'trigger',
      'client_id',
      'client_username',
      'client_name',
      'whatsapp',
      'message',
      'status',
      'error',
      'due_date',
      'sent_at'
    ]) {
      ensureField(messages, field, 'text', false)
    }

    messages.listRule = adminRule
    messages.viewRule = adminRule
    messages.createRule = null
    messages.updateRule = null
    messages.deleteRule = null

    app.save(messages)

    const credits = app.findCollectionByNameOrId(
      'credit_transactions'
    )

    credits.listRule = adminRule
    credits.viewRule = adminRule
    credits.createRule = null
    credits.updateRule = null
    credits.deleteRule = null

    app.save(credits)

    const settings = app.findCollectionByNameOrId(
      'settings'
    )

    const records = app.findRecordsByFilter(
      settings.name, '', '', 100, 0
    )

    for (const rec of records) {
      rec.set('auto_sync_enabled', false)
      app.save(rec)
    }

    templates = app.findCollectionByNameOrId(
      'billing_templates'
    )

    const defaults = [
      {
        trigger: 'BEFORE_3D',
        title: 'Lembrete: vence em 3 dias',
        body: 'Olá {{nome}}! Seu plano {{plano}} vence em 3 dias, no dia {{vencimento}}. Valor: {{valor}}. Qualquer dúvida, estamos à disposição.',
      },
      {
        trigger: 'DUE_DAY',
        title: 'Vencimento hoje',
        body: 'Olá {{nome}}, seu plano {{plano}} vence hoje ({{vencimento}}). Valor: {{valor}}. Efetue o pagamento para não ter interrupção.',
      },
      {
        trigger: 'SUSPENDED',
        title: 'Serviço suspenso',
        body: 'Olá {{nome}}, seu acesso ao plano {{plano}} foi suspenso por falta de pagamento (vencimento {{vencimento}}). Regularize o valor de {{valor}} para reativar.',
      },
      {
        trigger: 'AFTER_3D',
        title: 'Sentimos sua falta',
        body: 'Olá {{nome}}, seu plano {{plano}} venceu em {{vencimento}} e ainda não identificamos o pagamento. Queremos você de volta: renove por {{valor}} e continue aproveitando.',
      },
    ]

    for (const d of defaults) {
      let exists = false
      try {
        app.findFirstRecordByFilter('billing_templates', "trigger = '" + d.trigger + "'")
        exists = true
      } catch (err) {
        exists = false
      }
      if (!exists) {
        const rec = new Record(templates)
        rec.set('trigger', d.trigger)
        rec.set('title', d.title)
        rec.set('body', d.body)
        rec.set('active', false)
        app.save(rec)
      }
    }
  },
  (app) => {
    for (const name of ['billing_messages', 'billing_templates']) {
      try {
        app.delete(app.findCollectionByNameOrId(name))
      } catch (err) {
        // já removida
      }
    }
  },
)
