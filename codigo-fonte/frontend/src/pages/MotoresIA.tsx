import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { PageHeader } from '@/components/PageHeader'
import {
  getMotors,
  saveMotors,
  setProvider,
  testEvolution,
  testMotor,
  type EffectiveProvider,
  type LlmProvider,
  type MotorsInfo,
} from '@/services/ai'

const PROVIDER_CARDS: {
  key: EffectiveProvider
  name: string
  desc: string
  accent: string
  ring: string
}[] = [
  {
    key: 'NATIVO',
    name: 'Nativo (Skip Cloud)',
    desc: 'Gateway de IA gerenciado pelo Skip Cloud — funciona sem nenhuma chave própria, sem custo extra de configuração.',
    accent: 'from-amber-500 to-orange-600',
    ring: 'ring-amber-500/60',
  },
  {
    key: 'GEMINI',
    name: 'Google Gemini',
    desc: 'Modelos gemini-2.5-flash / pro — custo-benefício e contexto longo.',
    accent: 'from-sky-500 to-blue-600',
    ring: 'ring-sky-500/60',
  },
  {
    key: 'OPENAI',
    name: 'OpenAI GPT',
    desc: 'Modelos gpt-4.1-mini / gpt-4o — referência em raciocínio e tool use.',
    accent: 'from-lime-500 to-emerald-600',
    ring: 'ring-lime-500/60',
  },
]

const AGENT_PROMPTS: {
  key: 'sdr' | 'vendas' | 'suporte' | 'financeiro'
  label: string
  hint: string
}[] = [
  { key: 'sdr', label: 'SDR (qualificação)', hint: 'Pontua e qualifica leads entrantes.' },
  {
    key: 'vendas',
    label: 'Atendente de Vendas',
    hint: 'Apresenta planos, preços e fecha renovações.',
  },
  { key: 'suporte', label: 'Atendente de Suporte', hint: 'Resolve dúvidas técnicas e de acesso.' },
  { key: 'financeiro', label: 'Atendente Financeiro', hint: 'Cobranças, faturas e pagamentos.' },
]

const FIELD_BY_AGENT: Record<string, keyof import('@/services/ai').AiSettingsPayload> = {
  sdr: 'sdr_system_prompt',
  vendas: 'vendas_system_prompt',
  suporte: 'suporte_system_prompt',
  financeiro: 'financeiro_system_prompt',
}

export default function MotoresIA() {
  const [info, setInfo] = useState<MotorsInfo | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState<EffectiveProvider | null>(null)
  const [testingEvo, setTestingEvo] = useState(false)
  const [openaiKey, setOpenaiKey] = useState('')
  const [geminiKey, setGeminiKey] = useState('')
  const [openaiModel, setOpenaiModel] = useState('')
  const [geminiModel, setGeminiModel] = useState('')
  const [prompts, setPrompts] = useState<Record<string, string>>({})
  const [evo, setEvo] = useState({ url: '', key: '', instance: '' })
  const [audioReply, setAudioReply] = useState(false)

  const load = async () => {
    try {
      const m = await getMotors()
      setInfo(m)
      setOpenaiModel(m.motors?.OPENAI?.model || 'gpt-4.1-mini')
      setGeminiModel(m.motors?.GEMINI?.model || 'gemini-2.5-flash')
      setPrompts(m.prompts || {})
      setAudioReply(!!m.audio_reply_enabled)
    } catch (err) {
      toast.error('Não foi possível carregar os motores', {
        description: String((err as Error).message),
      })
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  async function handleSelectProvider(p: EffectiveProvider) {
    if (!info || info.provider === p) return
    if (p === 'NATIVO') {
      toast.info('O gateway nativo é o padrão: basta limpar a chave do provedor preferido.')
      return
    }
    try {
      const res = await setProvider(p)
      if (!res.success) {
        toast.error('Não foi possível trocar o motor', { description: res.message })
        return
      }
      toast.success(`Motor preferido: ${PROVIDER_CARDS.find((c) => c.key === p)?.name}`)
      await load()
    } catch (err) {
      toast.error('Erro ao trocar o motor', { description: String((err as Error).message) })
    }
  }

  async function handleTest(p: EffectiveProvider) {
    setTesting(p)
    try {
      const res = await testMotor({
        provider: p,
        openai_api_key: openaiKey || undefined,
        gemini_api_key: geminiKey || undefined,
        model: p === 'OPENAI' ? openaiModel : geminiModel,
      })
      if (res.success) toast.success(res.message)
      else toast.error('Falha no teste', { description: res.message })
    } catch (err) {
      toast.error('Erro no teste', { description: String((err as Error).message) })
    } finally {
      setTesting(null)
    }
  }

  async function handleSave() {
    setSaving(true)
    try {
      const res = await saveMotors({
        openai_api_key: openaiKey || undefined,
        gemini_api_key: geminiKey || undefined,
        openai_model: openaiModel,
        gemini_model: geminiModel,
        sdr_system_prompt: prompts.sdr,
        vendas_system_prompt: prompts.vendas,
        suporte_system_prompt: prompts.suporte,
        financeiro_system_prompt: prompts.financeiro,
        evolution_api_url: evo.url,
        evolution_api_key: evo.key,
        evolution_instance: evo.instance,
        audio_reply_enabled: audioReply,
      })
      if (res.success) {
        toast.success('Configurações salvas')
        setOpenaiKey('')
        setGeminiKey('')
        await load()
      } else {
        toast.error('Falha ao salvar', { description: res.message })
      }
    } catch (err) {
      toast.error('Erro ao salvar', { description: String((err as Error).message) })
    } finally {
      setSaving(false)
    }
  }

  async function handleTestEvolution() {
    setTestingEvo(true)
    try {
      const res = await testEvolution()
      if (res.success) toast.success(res.message)
      else toast.error('Evolution API', { description: res.message })
    } catch (err) {
      toast.error('Erro no teste', { description: String((err as Error).message) })
    } finally {
      setTestingEvo(false)
    }
  }

  if (loading) {
    return (
      <div className="space-y-4 p-6">
        <Skeleton className="h-8 w-64" />
        <div className="grid gap-4 sm:grid-cols-2">
          <Skeleton className="h-36" />
          <Skeleton className="h-36" />
        </div>
        <Skeleton className="h-64" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Comercial & IA"
        title="Motores IA"
        description="Escolha qual provedor responde pelos agentes (SDR, vendas, suporte, financeiro) e teste a conexão."
      />

      <div className="grid gap-4 sm:grid-cols-2">
        {PROVIDER_CARDS.map((p) => {
          const active =
            p.key === 'NATIVO' ? info?.effective_provider === 'NATIVO' : info?.provider === p.key
          const isNative = p.key === 'NATIVO'
          const status = isNative ? null : info?.motors?.[p.key]
          return (
            <Card
              key={p.key}
              onClick={() => handleSelectProvider(p.key)}
              aria-disabled={isNative}
              className={cn(
                'card-hover transition-all',
                isNative ? 'border-white/10' : 'cursor-pointer border-white/10',
                active && 'ring-2 ' + p.ring,
              )}
            >
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
                <CardTitle className="text-base font-semibold">{p.name}</CardTitle>
                {active && (
                  <Badge className="border-orange-500/30 bg-orange-500/15 text-orange-400">
                    Motor ativo
                  </Badge>
                )}
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-sm text-muted-foreground">{p.desc}</p>
                {isNative ? (
                  <>
                    <Badge
                      variant="outline"
                      className={cn(
                        info?.native_available
                          ? 'border-lime-500/30 bg-lime-500/10 text-lime-400'
                          : 'border-zinc-500/30 bg-zinc-500/10 text-zinc-400',
                      )}
                    >
                      {info?.native_available ? 'Disponível no backend' : 'Indisponível no backend'}
                    </Badge>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={testing === 'NATIVO'}
                      onClick={(e) => {
                        e.stopPropagation()
                        handleTest('NATIVO')
                      }}
                    >
                      {testing === 'NATIVO' ? 'Testando…' : 'Testar conexão'}
                    </Button>
                  </>
                ) : (
                  <>
                    <Badge
                      variant="outline"
                      className={cn(
                        status?.configured
                          ? 'border-lime-500/30 bg-lime-500/10 text-lime-400'
                          : 'border-zinc-500/30 bg-zinc-500/10 text-zinc-400',
                      )}
                    >
                      {status?.configured ? 'Chave configurada' : 'Chave não cadastrada'}
                    </Badge>
                    <div className="space-y-2">
                      <Label htmlFor={`key-${p.key}`} className="text-xs">
                        {status?.configured ? 'Trocar chave (opcional)' : 'API Key'}
                      </Label>
                      <Input
                        id={`key-${p.key}`}
                        type="password"
                        value={p.key === 'OPENAI' ? openaiKey : geminiKey}
                        onChange={(e) =>
                          p.key === 'OPENAI'
                            ? setOpenaiKey(e.target.value)
                            : setGeminiKey(e.target.value)
                        }
                        placeholder={
                          status?.configured ? '•••••••• (deixe vazio para manter)' : 'sk-… / AIza…'
                        }
                        autoComplete="off"
                      />
                      <Label htmlFor={`model-${p.key}`} className="text-xs">
                        Modelo
                      </Label>
                      <Input
                        id={`model-${p.key}`}
                        value={p.key === 'OPENAI' ? openaiModel : geminiModel}
                        onChange={(e) =>
                          p.key === 'OPENAI'
                            ? setOpenaiModel(e.target.value)
                            : setGeminiModel(e.target.value)
                        }
                        placeholder={p.key === 'OPENAI' ? 'gpt-4.1-mini' : 'gemini-2.5-flash'}
                        autoComplete="off"
                      />
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={testing === p.key}
                        onClick={(e) => {
                          e.stopPropagation()
                          handleTest(p.key)
                        }}
                      >
                        {testing === p.key ? 'Testando…' : 'Testar conexão'}
                      </Button>
                    </div>
                  </>
                )}
              </CardContent>
            </Card>
          )
        })}
      </div>

      <Card className="card-hover">
        <CardHeader>
          <CardTitle>Prompt de sistema por agente</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {AGENT_PROMPTS.map((a) => (
            <div key={a.key} className="space-y-2">
              <Label htmlFor={`prompt-${a.key}`} className="text-sm font-medium">
                {a.label} <span className="font-normal text-muted-foreground">— {a.hint}</span>
              </Label>
              <Textarea
                id={`prompt-${a.key}`}
                rows={3}
                value={prompts[a.key] || ''}
                onChange={(e) => setPrompts({ ...prompts, [a.key]: e.target.value })}
                placeholder="Você é o atendente de IA do Gestor SaaS IPTV…"
                autoComplete="off"
              />
            </div>
          ))}
        </CardContent>
      </Card>

      <Card className="card-hover">
        <CardHeader>
          <CardTitle>Evolution API (WhatsApp) e Áudio</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-2 sm:col-span-3">
              <Label htmlFor="evo-url">URL da Evolution API</Label>
              <Input
                id="evo-url"
                value={evo.url}
                onChange={(e) => setEvo({ ...evo, url: e.target.value })}
                placeholder="URL da instância autorizada"
                autoComplete="url"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="evo-key">Chave (apikey)</Label>
              <Input
                id="evo-key"
                type="password"
                value={evo.key}
                onChange={(e) => setEvo({ ...evo, key: e.target.value })}
                placeholder="••••••••"
                autoComplete="off"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="evo-inst">Instância</Label>
              <Input
                id="evo-inst"
                value={evo.instance}
                onChange={(e) => setEvo({ ...evo, instance: e.target.value })}
                placeholder="gestor-iptv"
                autoComplete="off"
              />
            </div>
            <div className="flex items-end">
              <Button variant="outline" disabled={testingEvo} onClick={handleTestEvolution}>
                {testingEvo ? 'Testando…' : 'Testar conexão'}
              </Button>
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={audioReply}
              onChange={(e) => setAudioReply(e.target.checked)}
              className="h-4 w-4 accent-orange-500"
            />
            Atendimento por áudio ativo (transcrição e voz via ElevenLabs)
          </label>
        </CardContent>
      </Card>

      <div className="flex justify-end">
        <Button onClick={handleSave} disabled={saving} className="btn-bold">
          {saving ? 'Salvando…' : 'Salvar configurações'}
        </Button>
      </div>
    </div>
  )
}
