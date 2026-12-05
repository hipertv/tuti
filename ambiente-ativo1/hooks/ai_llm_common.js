/// <reference path="../pb_data/types.d.ts" />

/**
 * Helper compartilhado de LLM (JSVM — carregado antes dos hooks de IA).
 *
 * Estratégia "chave própria primeiro, nativo como fallback":
 * 1. Se a coleção ai_settings tem a chave do provedor preferido (GEMINI/OpenAI),
 *    usamos essa chave direto na API do provedor (override do usuário);
 * 2. Caso contrário, geramos pelo gateway nativo do Skip Cloud
 *    (SKIP_AI_GATEWAY_URL + SKIP_AI_GATEWAY_API_KEY via $os.getenv).
 *
 * Funções públicas:
 *   aiLlmNativeAvailable()            → bool
 *   aiLlmEffectiveProvider(saved, s)  → 'NATIVO' | 'OPENAI' | 'GEMINI'
 *   aiLlmChat({systemPrompt, messages, maxTokens, temperature}) → {ok, content, model, error}
 *   aiLlmStatus()                     → {effective, saved, native}
 */

// IMPORTANTE: usar `function` declarations (não const/arrow) — na JSVM do
// PocketBase só declarações de função de nível superior viram globais
// compartilhadas entre os arquivos de hook (ai_motors, ai_sdr etc.).
function aiLlmNativeUrl() {
  return String($os.getenv('SKIP_AI_GATEWAY_URL') || '').replace(/\/+$/, '')
}

function aiLlmNativeKey() {
  return String($os.getenv('SKIP_AI_GATEWAY_API_KEY') || '').trim()
}

function aiLlmNativeAvailable() {
  return !!(aiLlmNativeUrl() && aiLlmNativeKey())
}

function aiLlmEffectiveProvider(savedProvider, settingsRecord) {
  const saved = String(savedProvider || '')
    .trim()
    .toUpperCase()
  const has = (v) => !!String(v || '').trim()
  if (saved === 'OPENAI' && settingsRecord && has(settingsRecord.getString('openai_api_key')))
    return 'OPENAI'
  if (saved === 'GEMINI' && settingsRecord && has(settingsRecord.getString('gemini_api_key')))
    return 'GEMINI'
  if (aiLlmNativeAvailable()) return 'NATIVO'
  return saved || 'NATIVO'
}

function aiLlmStatus() {
  let s = null
  try {
    s = $app.findFirstRecordByFilter('ai_settings', "id != ''")
  } catch (_) {}
  const saved = s ? String(s.getString('llm_provider') || '').trim() : ''
  return {
    saved: saved,
    effective: aiLlmEffectiveProvider(saved, s),
    native: aiLlmNativeAvailable(),
  }
}

// Chamada OpenAI-shape. Gateway nativo e API da OpenAI compartilham o formato.
function aiLlmChatOpenaiShape(url, apiKey, model, opts) {
  const body = {
    model: model,
    messages: opts.systemPrompt
      ? [{role: 'system', content: opts.systemPrompt}].concat(opts.messages)
      : opts.messages,
  }
  if (opts.maxTokens) body.max_tokens = opts.maxTokens
  if (opts.temperature != null) body.temperature = opts.temperature
  const res = $http.send({
    url: url,
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: 'Bearer ' + apiKey,
    },
    body: JSON.stringify(body),
    timeout: 60,
  })
  if (res.statusCode !== 200) {
    throw new Error('HTTP ' + res.statusCode + ': ' + String(res.raw || '').slice(0, 300))
  }
  const data = JSON.parse(res.raw)
  const choice = data.choices && data.choices[0]
  const content = choice && choice.message ? String(choice.message.content || '') : ''
  if (!content) throw new Error('Resposta vazia do LLM')
  return { content: content, model: String(data.model || model) }
}

// Chamada Google Gemini (generateContent)
function aiLlmChatGemini(apiKey, model, opts) {
  const contents = []
  for (const m of opts.messages) {
    contents.push({ role: m.role === 'assistant' ? 'model' : 'user', parts: [{ text: m.content }] })
  }
  const bodyPayload = { contents: contents }
  if (opts.systemPrompt) {
    bodyPayload.systemInstruction = { parts: [{ text: opts.systemPrompt }] }
  }
  const res = $http.send({
    url:
      'https://generativelanguage.googleapis.com/v1beta/models/' +
      encodeURIComponent(model) +
      ':generateContent?key=' +
      encodeURIComponent(apiKey),
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(bodyPayload),
    timeout: 60,
  })
  if (res.statusCode !== 200) {
    throw new Error('HTTP ' + res.statusCode + ': ' + String(res.raw || '').slice(0, 300))
  }
  const data = JSON.parse(res.raw)
  const parts = data.candidates && data.candidates[0] && data.candidates[0].content
  const text = parts && parts.parts ? parts.parts.map((p) => String(p.text || '')).join('') : ''
  if (!text) throw new Error('Resposta vazia do Gemini')
  return { content: text, model: model }
}

/**
 * Gera uma resposta com a chave própria do provedor preferido quando
 * cadastrada; senão, pelo gateway nativo do Skip Cloud.
 *
 * opts: { systemPrompt, messages: [{role:'user'|'assistant', content}], maxTokens?, temperature? }
 * retorno: { ok: bool, content?: string, model?: string, error?: string, provider?: string }
 */
function aiLlmChat(opts) {
  const systemPrompt = String(opts.systemPrompt || '')
  const messages = (opts.messages || []).map((m) => ({
    role: String(m.role || 'user'),
    content: String(m.content || ''),
  }))
  if (!messages.length) return { ok: false, error: 'Nenhuma mensagem enviada ao LLM.' }

  let s = null
  try {
    s = $app.findFirstRecordByFilter('ai_settings', "id != ''")
  } catch (_) {}

  const saved = s
    ? String(s.getString('llm_provider') || '')
        .trim()
        .toUpperCase()
    : ''
  const tryOwn = (provider) => {
    try {
      if (provider === 'OPENAI') {
        const key = String(s.getString('openai_api_key') || '').trim()
        if (!key) return null
        const model = String(s.getString('openai_model') || '').trim() || 'gpt-4.1-mini'
        const out = aiLlmChatOpenaiShape('https://api.openai.com/v1/chat/completions', key, model, {
          systemPrompt: systemPrompt,
          messages: messages,
          maxTokens: opts.maxTokens,
          temperature: opts.temperature,
        })
        return { ok: true, content: out.content, model: out.model, provider: 'OPENAI' }
      }
      if (provider === 'GEMINI') {
        const key = String(s.getString('gemini_api_key') || '').trim()
        if (!key) return null
        const model = String(s.getString('gemini_model') || '').trim() || 'gemini-2.5-flash'
        const out = aiLlmChatGemini(key, model, {
          systemPrompt: systemPrompt,
          messages: messages,
          maxTokens: opts.maxTokens,
          temperature: opts.temperature,
        })
        return { ok: true, content: out.content, model: out.model, provider: 'GEMINI' }
      }
    } catch (err) {
      return { ok: false, error: provider + ' falhou: ' + (err.message || String(err)) }
    }
    return null
  }

  // 1) Override: chave própria do provedor preferido
  if (s && (saved === 'OPENAI' || saved === 'GEMINI')) {
    const own = tryOwn(saved)
    // falha de rede/401 não deve derrubar o atendimento: cai para o nativo
    if (own && own.ok) return own
  }

  // 2) Gateway nativo do Skip Cloud
  const nativeUrl = aiLlmNativeUrl()
  const nativeKey = aiLlmNativeKey()
  if (nativeUrl && nativeKey) {
    try {
      const out = aiLlmChatOpenaiShape(nativeUrl + '/v1/chat/completions', nativeKey, '', {
        systemPrompt: systemPrompt,
        messages: messages,
        maxTokens: opts.maxTokens,
        temperature: opts.temperature,
      })
      return {
        ok: true,
        content: out.content,
        model: out.model || 'skip-gateway',
        provider: 'NATIVO',
      }
    } catch (err) {
      return { ok: false, error: 'Gateway nativo falhou: ' + (err.message || String(err)) }
    }
  }

  // 3) Sem nativo e sem chave própria: propaga o erro da chave própria, se houver
  if (s && (saved === 'OPENAI' || saved === 'GEMINI')) {
    const own = tryOwn(saved)
    if (own && !own.ok) return own
  }

  return {
    ok: false,
    error:
      'Nenhum motor de IA disponível: gateway nativo ausente e sem chave própria de ' +
      (saved || 'GEMINI/OpenAI') +
      ' cadastrada em Motores IA.',
  }
}


module.exports = {
  aiLlmChat: aiLlmChat,
  aiLlmChatGemini: aiLlmChatGemini,
  aiLlmChatOpenaiShape: aiLlmChatOpenaiShape,
  aiLlmEffectiveProvider: aiLlmEffectiveProvider,
  aiLlmNativeAvailable: aiLlmNativeAvailable,
  aiLlmNativeKey: aiLlmNativeKey,
  aiLlmNativeUrl: aiLlmNativeUrl,
  aiLlmStatus: aiLlmStatus,
};
