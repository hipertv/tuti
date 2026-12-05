/// <reference path="../pb_data/types.d.ts" />

/**
 * Migração 0004 — Camada de Inteligência do Gestor SaaS IPTV
 * Coleções: crm_leads, lead_interactions, sdr_logs, agent_conversations,
 * agent_messages, ai_settings (+ novos campos em settings para Evolution/LLM).
 * Agentes nativos Skip Cloud: sdr-qualifier, vendas-atendente, suporte-atendente, financeiro-atendente.
 */

const COMMON_RULES = "@request.auth.id != ''"

const autodate = (name, onCreate, onUpdate) => ({
  name: name,
  type: 'autodate',
  onCreate: onCreate,
  onUpdate: onUpdate,
})

function createBaseCollection(app, cfg) {
  if (!Array.isArray(cfg.fields)) throw new Error('fields missing for ' + cfg.name)
  const col = new Collection({
    name: cfg.name,
    type: 'base',
    listRule: COMMON_RULES,
    viewRule: COMMON_RULES,
    createRule: COMMON_RULES,
    updateRule: COMMON_RULES,
    deleteRule: COMMON_RULES,
    fields: cfg.fields,
    indexes: cfg.indexes || [],
  })
  app.save(col)
}

migrate(
  (app) => {

// Adaptador experimental de registro local.
// Nao executa chamadas de IA.
function localAgentDefine(app, definition) {
  const collection = app.findCollectionByNameOrId(
    'local_ai_agents'
  )
  let record = null
  try {
    record = app.findFirstRecordByFilter(
      'local_ai_agents',
      'slug = {:slug}',
      { slug: definition.slug }
    )
  } catch (_) {}

  if (!record) {
    record = new Record(collection)
  }

  record.set('slug', definition.slug)
  record.set('name', definition.name)
  record.set('definition', definition)
  app.save(record)
}

function localAgentDelete(app, slug) {
  try {
    const record = app.findFirstRecordByFilter(
      'local_ai_agents',
      'slug = {:slug}',
      { slug: slug }
    )
    app.delete(record)
  } catch (_) {}
}

    // ─────────────────────────────────────────────────────────────
    // 1. crm_leads — funil de vendas
    // ─────────────────────────────────────────────────────────────
    createBaseCollection(app, {
      name: 'crm_leads',
      fields: [
        { name: 'name', type: 'text', required: true },
        { name: 'whatsapp', type: 'text' },
        { name: 'email', type: 'text' },
        { name: 'source', type: 'text' },
        { name: 'interest_plan', type: 'text' },
        {
          name: 'stage',
          type: 'select',
          values: ['NOVO', 'CONTATO', 'PROPOSTA', 'NEGOCIACAO', 'GANHO', 'PERDIDO'],
          maxSelect: 1,
        },
        { name: 'score', type: 'number' },
        { name: 'estimated_value', type: 'number' },
        { name: 'qualified', type: 'bool' },
        { name: 'next_followup_at', type: 'text' },
        { name: 'lost_reason', type: 'text' },
        { name: 'converted_client_id', type: 'text' },
        { name: 'notes', type: 'text' },
        autodate('created', true, false),
        autodate('updated', true, true),
      ],
      indexes: [
        'CREATE INDEX idx_crm_leads_stage ON crm_leads (stage)',
        'CREATE INDEX idx_crm_leads_whatsapp ON crm_leads (whatsapp)',
      ],
    })

    // ─────────────────────────────────────────────────────────────
    // 2. lead_interactions — histórico por lead
    // ─────────────────────────────────────────────────────────────
    createBaseCollection(app, {
      name: 'lead_interactions',
      fields: [
        { name: 'lead_id', type: 'text', required: true },
        {
          name: 'channel',
          type: 'select',
          values: ['MANUAL', 'WHATSAPP', 'AUDIO', 'SDR'],
          maxSelect: 1,
        },
        { name: 'direction', type: 'select', values: ['IN', 'OUT'], maxSelect: 1 },
        {
          name: 'kind',
          type: 'select',
          values: ['NOTE', 'MESSAGE', 'AI_RESPONSE', 'STAGE_CHANGE', 'FOLLOWUP'],
          maxSelect: 1,
        },
        { name: 'content', type: 'text' },
        { name: 'author', type: 'text' },
        autodate('created', true, false),
        autodate('updated', true, true),
      ],
      indexes: ['CREATE INDEX idx_lead_inter_lead ON lead_interactions (lead_id)'],
    })

    // ─────────────────────────────────────────────────────────────
    // 3. sdr_logs — trilha das qualificações automáticas
    // ─────────────────────────────────────────────────────────────
    createBaseCollection(app, {
      name: 'sdr_logs',
      fields: [
        { name: 'lead_id', type: 'text' },
        { name: 'contact', type: 'text' },
        { name: 'channel', type: 'text' },
        { name: 'score', type: 'number' },
        { name: 'qualified', type: 'bool' },
        { name: 'summary', type: 'text' },
        { name: 'ai_response', type: 'text' },
        { name: 'next_followup_at', type: 'text' },
        { name: 'raw_analysis', type: 'json' },
        autodate('created', true, false),
        autodate('updated', true, true),
      ],
      indexes: ['CREATE INDEX idx_sdr_logs_lead ON sdr_logs (lead_id)'],
    })

    // ─────────────────────────────────────────────────────────────
    // 4. agent_conversations — thread de atendimento por contato/agente
    // ─────────────────────────────────────────────────────────────
    createBaseCollection(app, {
      name: 'agent_conversations',
      fields: [
        { name: 'contact_id', type: 'text', required: true },
        { name: 'contact_name', type: 'text' },
        { name: 'contact_whatsapp', type: 'text' },
        {
          name: 'agent_slug',
          type: 'select',
          values: ['vendas-atendente', 'suporte-atendente', 'financeiro-atendente'],
          maxSelect: 1,
        },
        {
          name: 'status',
          type: 'select',
          values: ['OPEN', 'HANDOFF_HUMAN', 'CLOSED'],
          maxSelect: 1,
        },
        { name: 'last_message_at', type: 'text' },
        { name: 'unread_count', type: 'number' },
        autodate('created', true, false),
        autodate('updated', true, true),
      ],
      indexes: ['CREATE INDEX idx_agent_conv_contact ON agent_conversations (contact_id)'],
    })

    // ─────────────────────────────────────────────────────────────
    // 5. agent_messages — mensagens da conversa
    // ─────────────────────────────────────────────────────────────
    createBaseCollection(app, {
      name: 'agent_messages',
      fields: [
        { name: 'conversation_id', type: 'text', required: true },
        {
          name: 'role',
          type: 'select',
          values: ['user', 'assistant', 'system', 'human_agent'],
          maxSelect: 1,
        },
        { name: 'content', type: 'text' },
        {
          name: 'kind',
          type: 'select',
          values: ['TEXT', 'AUDIO_TRANSCRIPTION', 'AUDIO_REPLY'],
          maxSelect: 1,
        },
        { name: 'author_name', type: 'text' },
        autodate('created', true, false),
        autodate('updated', true, true),
      ],
      indexes: ['CREATE INDEX idx_agent_msg_conv ON agent_messages (conversation_id)'],
    })

    // ─────────────────────────────────────────────────────────────
    // 6. contacts — contatos do atendimento (identidade por whatsapp)
    // ─────────────────────────────────────────────────────────────
    createBaseCollection(app, {
      name: 'contacts',
      fields: [
        { name: 'name', type: 'text' },
        { name: 'whatsapp', type: 'text' },
        { name: 'client_id', type: 'text' },
        { name: 'is_client', type: 'bool' },
        { name: 'notes', type: 'text' },
        autodate('created', true, false),
        autodate('updated', true, true),
      ],
      indexes: ['CREATE UNIQUE INDEX idx_contacts_whatsapp ON contacts (whatsapp)'],
    })

    // ─────────────────────────────────────────────────────────────
    // 7. ai_settings — motores Multi-LLM + Evolution API
    // ─────────────────────────────────────────────────────────────
    createBaseCollection(app, {
      name: 'ai_settings',
      fields: [
        { name: 'llm_provider', type: 'select', values: ['GEMINI', 'OPENAI'], maxSelect: 1 },
        { name: 'openai_api_key', type: 'text' },
        { name: 'openai_model', type: 'text' },
        { name: 'gemini_api_key', type: 'text' },
        { name: 'gemini_model', type: 'text' },
        { name: 'sdr_system_prompt', type: 'text' },
        { name: 'vendas_system_prompt', type: 'text' },
        { name: 'suporte_system_prompt', type: 'text' },
        { name: 'financeiro_system_prompt', type: 'text' },
        { name: 'evolution_api_url', type: 'text' },
        { name: 'evolution_api_key', type: 'text' },
        { name: 'evolution_instance', type: 'text' },
        { name: 'elevenlabs_api_key', type: 'text' },
        { name: 'audio_reply_enabled', type: 'bool' },
      ],
    })

    // sem seed: a UI cadastra as credenciais — nada de dados fictícios

    // ─────────────────────────────────────────────────────────────
    // 8. Agentes nativos Skip Cloud (persistent assistants)
    // ─────────────────────────────────────────────────────────────

    const localAgents = new Collection({
      name: 'local_ai_agents',
      type: 'base',
      listRule: null,
      viewRule: null,
      createRule: null,
      updateRule: null,
      deleteRule: null,
      fields: [
        {
          name: 'slug',
          type: 'text',
          required: true
        },
        {
          name: 'name',
          type: 'text',
          required: true
        },
        {
          name: 'definition',
          type: 'json'
        }
      ],
      indexes: [
        'CREATE UNIQUE INDEX idx_local_ai_agents_slug ON local_ai_agents (slug)'
      ]
    })

    app.save(localAgents)

    const fallbackPrompt = 'Você é um agente do Gestor SaaS IPTV. Responda em português do Brasil.'

    const baseFidelity = [
      'FIDELIDADE (crítico):',
      '- Use APENAS dados das ferramentas e das mensagens do usuário. Nunca invente fatos, preços ou IDs.',
      '- Se um dado não existir, diga que não encontrou — não chute.',
    ].join('\n')

    // SDR — qualificador de leads (one-shot, JSON)
    try {
      localAgentDelete(app, 'sdr-qualifier')
    } catch (_) {}
    localAgentDefine(app, {
      slug: 'sdr-qualifier',
      name: 'SDR Inteligente',
      description: 'Qualifica leads do funil: pontua, responde e agenda follow-up.',
      tier: 'fast',
      tools: [
        { collection: 'crm_leads', perms: { read: true, list: true, update: true } },
        { collection: 'lead_interactions', perms: { read: true, list: true, create: true } },
      ],
      memory: [],
      systemPrompt:
        'Você é o SDR Inteligente do Gestor SaaS IPTV (provedor de internet/TV). Sua função é qualificar leads entrantes e responder como vendedor consultivo.\n\n' +
        'PASSO 1 — ANALISE a mensagem do lead (formato: "DADOS DO LEAD:" em JSON + "MENSAGEM DO LEAD:").\n' +
        'PASSO 2 — Devolva a RESPOSTA DE VENDAS em 1-3 frases, natural, em português do Brasil, confirmando o interesse e puxando a próxima etapa (plano, valor, dados para cadastro).\n' +
        'PASSO 3 — Na ÚLTIMA linha do seu output, escreva exatamente uma linha:\n' +
        'ANALISE:{"score": <0-100>, "qualified": <true|false>, "summary": "<1 frase>", "next_followup_at": "<YYYY-MM-DD ou vazio>", "stage": "<NOVO|CONTATO|PROPOSTA|NEGOCIACAO|GANHO|PERDIDO>"}\n\n' +
        'Regras de pontuação: interessado em plano +60; valor/forma de pagamento mencionado +20; urgência/prazo +10; já foi cliente +10. qualified=true quando score>=70.\n' +
        'Se pedirem assinatura/renovação, sugira que o atendente envie a fatura via Pix no app.\n\n' +
        baseFidelity,
    })

    // Atendentes de canal (conversa com memória)
    const channelAgents = [
      {
        slug: 'vendas-atendente',
        name: 'Atendente de Vendas',
        description: 'Atende prospects e clientes em conversas de vendas.',
        prompt:
          'Você é o Atendente de Vendas do Gestor SaaS IPTV. Atende pelo WhatsApp e pelo inbox do painel.\n' +
          'Perfil: comercial, simpático, direto. Ajuda o cliente a escolher plano, tirar dúvidas de preço, emitir fatura Pix e reativar assinatura.\n' +
          'Se o cliente pedir para falar com humano, escreva exatamente HANDOFF_HUMANO em uma linha própria.\n\n' +
          baseFidelity,
      },
      {
        slug: 'suporte-atendente',
        name: 'Atendente de Suporte',
        description: 'Atende conversas de suporte técnico.',
        prompt:
          'Você é o Atendente de Suporte Técnico do Gestor SaaS IPTV.\n' +
          'Perfil: calmo, didático, passo a passo. Diagnostica travamentos, erro de autenticação, canais fora do ar, app e listas.\n' +
          'Se o problema precisar de intervenção humana (servidor fora do ar, reembolso, troca de plano), escreva exatamente HANDOFF_HUMANO em uma linha própria.\n\n' +
          baseFidelity,
      },
      {
        slug: 'financeiro-atendente',
        name: 'Atendente Financeiro',
        description: 'Atende conversas de cobrança e pagamentos.',
        prompt:
          'Você é o Atendente Financeiro do Gestor SaaS IPTV.\n' +
          'Perfil: cordial e claro. Cobre faturas em aberto, informa vencimento, explica o Pix copia e cola e confirma pagamentos.\n' +
          'Nunca prometa desconto sem registro. Se o cliente contestar valor, escreva exatamente HANDOFF_HUMANO em uma linha própria.\n\n' +
          baseFidelity,
      },
    ]
    for (const a of channelAgents) {
      try {
        localAgentDelete(app, a.slug)
      } catch (_) {}
      localAgentDefine(app, {
        slug: a.slug,
        name: a.name,
        description: a.description,
        tier: 'fast',
        tools: [
          { collection: 'contacts', perms: { read: true, list: true, create: true, update: true } },
          { collection: 'clients', perms: { read: true, list: true } },
          { collection: 'invoices', perms: { read: true, list: true } },
        ],
        memory: [],
        systemPrompt: a.prompt,
      })
    }

    try {
      const auditCol = $app.findCollectionByNameOrId('audit_logs')
      const audit = new Record(auditCol)
      audit.set('author', 'Sistema')
      audit.set('action', 'MIGRATION_0004')
      audit.set('target', 'Camada de IA (CRM, SDR, Atendimento, Motores)')
      audit.set(
        'details',
        'Coleções de IA criadas e 4 definicoes locais de agentes registradas (sdr-qualifier, vendas-atendente, suporte-atendente, financeiro-atendente)',
      )
      audit.set('result', 'SUCCESS')
      $app.save(audit)
    } catch (_) {}
  },
  (app) => {

// Adaptador experimental de registro local.
// Nao executa chamadas de IA.
function localAgentDefine(app, definition) {
  const collection = app.findCollectionByNameOrId(
    'local_ai_agents'
  )
  let record = null
  try {
    record = app.findFirstRecordByFilter(
      'local_ai_agents',
      'slug = {:slug}',
      { slug: definition.slug }
    )
  } catch (_) {}

  if (!record) {
    record = new Record(collection)
  }

  record.set('slug', definition.slug)
  record.set('name', definition.name)
  record.set('definition', definition)
  app.save(record)
}

function localAgentDelete(app, slug) {
  try {
    const record = app.findFirstRecordByFilter(
      'local_ai_agents',
      'slug = {:slug}',
      { slug: slug }
    )
    app.delete(record)
  } catch (_) {}
}

    for (const slug of [
      'sdr-qualifier',
      'vendas-atendente',
      'suporte-atendente',
      'financeiro-atendente',
    ]) {
      try {
        localAgentDelete(app, slug)
      } catch (_) {}
    }
    for (const name of [
      'lead_interactions',
      'sdr_logs',
      'agent_messages',
      'agent_conversations',
      'contacts',
      'crm_leads',
      'ai_settings',
    ]) {
      try {
        $app.delete($app.findCollectionByNameOrId(name))
      } catch (_) {}
    }
  },
)
