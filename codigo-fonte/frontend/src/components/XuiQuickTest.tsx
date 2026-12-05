import { useEffect, useState, useRef } from 'react'
import { Link } from 'react-router-dom'
import pb from '@/lib/pocketbase/client'
import CommercialProcessing from '@/components/CommercialProcessing'
import { formatAccessMessage } from '@/services/xuiAccessMessage'

import {
  Zap,
  Server,
  RefreshCw,
  Loader2
} from 'lucide-react'

import {
  Card,
  CardHeader,
  CardTitle,
  CardContent
} from '@/components/ui/card'

import { Button } from '@/components/ui/button'

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription
} from '@/components/ui/dialog'

import {
  listXuiPanels,
  type XuiPanel
} from '@/services/xui'

import {
  listXuiCommercialPlans,
  formatXuiDuration,
  type XuiCommercialPlan
} from '@/services/xuiPlans'

export default function XuiQuickTest() {

  const [plans, setPlans] =
    useState<XuiCommercialPlan[]>([])

  const [panels, setPanels] =
    useState<XuiPanel[]>([])

  const [loading, setLoading] =
    useState(true)

  const [error, setError] =
    useState('')

  const sequence = useRef(0)

  const generationLock = useRef(false)

  const [trialOpen, setTrialOpen] =
    useState(false)

  const requestKeys = useRef<Record<string, string>>({})

  const [generating, setGenerating] = useState('')

  const [trialNotice, setTrialNotice] = useState('')

  const [trialMessage, setTrialMessage] = useState('')

  const [copied, setCopied] = useState(false)

  function storageKey(planId: string) {

    const owner = pb.authStore.record?.id

    if (!owner) {
      throw new Error('Sessão indisponível.')
    }

    return `xui-quick-trial:${owner}:${planId}`

  }

  async function generateTrial(plan: XuiCommercialPlan) {

    if (generationLock.current) return

    generationLock.current = true

    setTrialOpen(true)

    setGenerating(plan.id)
    setTrialNotice('')
    setTrialMessage('')
    setCopied(false)

    let dispatched = false

    try {

      const availability = await pb.send<{
        success: boolean
        creationEnabled: boolean
        reason?: string
      }>('/backend/v1/xui/quick-trial', {

        method: 'POST',

        requestKey: null,

        body: {

          action: 'availability',

          planId: plan.id

        }

      })

      if (
        availability.success !== true ||
        availability.creationEnabled !== true
      ) {

        setTrialNotice(
          'A geração de testes está temporariamente indisponível.'
        )

        return

      }

      const key = storageKey(plan.id)

      let requestKey =
        requestKeys.current[plan.id] ||
        localStorage.getItem(key)

      if (!requestKey) {

        requestKey = window.crypto.randomUUID()

        localStorage.setItem(key, requestKey)

      }

      requestKeys.current[plan.id] = requestKey

      dispatched = true

      const result = await pb.send<{
        success: boolean
        creationVerified: boolean
        username: string
        password: string
        expiresAt: number
        connections: number
        planName: string
        panelName: string
        templateText?: string
        dns?: string
        timezone?: string
        planPrice?: number
        packageName?: string
      }>('/backend/v1/xui/quick-trial', {

        method: 'POST',

        requestKey: null,

        body: {

          action: 'create',

          planId: plan.id,

          requestKey

        }

      })

      if (
        result.success !== true ||
        result.creationVerified !== true ||
        !result.username ||
        !result.password ||
        !Number.isInteger(result.expiresAt) ||
        result.expiresAt <= Math.floor(Date.now() / 1000)
      ) {

        throw new Error('CRIACAO_NAO_CONFIRMADA')

      }

      const rendered = formatAccessMessage({
        ...result,
        adultContent: plan.adultContent,
        isTrial: true
      })

      setTrialMessage(rendered)

      setTrialNotice(
        'Seu teste está pronto para utilização.'
      )

      localStorage.removeItem(key)

      delete requestKeys.current[plan.id]

      window.dispatchEvent(
        new CustomEvent('iptv:sync_completed')
      )

    } catch {

      setTrialNotice(

        dispatched

          ? 'Criação não confirmada. Não gere outro teste até verificar o resultado. O identificador original foi preservado.'

          : 'Não foi possível iniciar o teste neste momento.'

      )

    } finally {

      generationLock.current = false

      setGenerating('')

    }

  }

  async function copyTrial() {

    try {

      await navigator.clipboard.writeText(trialMessage)

      setCopied(true)

    } catch {

      setTrialNotice(
        'Não foi possível copiar automaticamente. Selecione os dados e copie manualmente.'
      )

    }

  }

  async function loadPlans() {

    const request = ++sequence.current

    setLoading(true)
    setError('')

    try {

      const [first, servers] = await Promise.all([

        listXuiCommercialPlans(100, 0),

        listXuiPanels()

      ])

      const records = [...first]

      let page = first
      let offset = 100

      while (page.length === 100) {

        if (request !== sequence.current) return

        if (offset >= 10000) {

          throw new Error(
            'Limite de consulta atingido.'
          )

        }

        page = await listXuiCommercialPlans(
          100,
          offset
        )

        records.push(...page)

        offset += 100

      }

      if (request !== sequence.current) return

      const active = records.filter(plan =>

        plan.status === 'active' &&
        plan.isTest &&
        plan.showQuickTest

      )

      active.sort((a, b) =>

        a.sortOrder - b.sortOrder ||
        a.name.localeCompare(b.name, 'pt-BR')

      )

      setPlans(active)
      setPanels(servers)

    } catch {

      if (request !== sequence.current) return

      setPlans([])
      setPanels([])

      setError(
        'Não foi possível carregar os planos de teste.'
      )

    } finally {

      if (request === sequence.current) {

        setLoading(false)

      }

    }

  }

  useEffect(() => {

    void loadPlans()

    return () => {

      ++sequence.current

    }

  }, [])

  const groups = panels.map(panel => ({

    panel,

    plans: plans.filter(
      plan => plan.panelId === panel.id
    )

  })).filter(group => group.plans.length > 0)

  return (

    <Card className="card-hover stagger-in rounded-2xl border-border/70 bg-card">

      <CardHeader className="flex-row items-center justify-between space-y-0 border-b px-4 py-2">

        <CardTitle className="flex items-center gap-2 text-base font-semibold">

          <Zap className="size-5 text-amber-400" />

          Teste Rápido

        </CardTitle>

        <Button

          variant="ghost"

          size="icon"

          disabled={loading}

          aria-label="Atualizar testes"

          onClick={() => void loadPlans()}

        >

          <RefreshCw className={
            `size-4 ${loading ? 'animate-spin' : ''}`
          } />

        </Button>

      </CardHeader>

      <CardContent className="space-y-2 px-3 pb-3 pt-3">

        {loading ? (

          <div className="flex justify-center py-5">

            <Loader2 className="size-5 animate-spin text-primary" />

          </div>

        ) : error ? (

          <p role="alert" className="text-sm text-destructive">

            {error}

          </p>

        ) : groups.length === 0 ? (

          <div className="space-y-3 py-3 text-center">

            <p className="text-sm text-muted-foreground">

              Nenhum plano de teste habilitado.

            </p>

            <Button asChild size="sm" variant="outline">

              <Link to="/planos-servidores">

                Configurar planos

              </Link>

            </Button>

          </div>

        ) : (
          <div
            className="max-h-[280px] space-y-2 overflow-y-auto overscroll-contain pr-1"
            aria-label="Servidores com testes disponíveis"
          >
            {groups.map(group => (
              <section
                key={group.panel.id}
                className="rounded-xl border border-border/70 bg-muted/10 px-3 py-2"
              >
                <div className="mb-2 flex min-w-0 items-center justify-center gap-1.5">
                  <Server className="size-3.5 shrink-0 text-cyan-400" />
                  <span
                    className="truncate text-xs font-bold uppercase tracking-wide"
                    title={group.panel.name}
                  >
                    {group.panel.name}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  {group.plans.map(plan => (
                    <div
                      key={plan.id}
                      className="col-span-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/50 bg-background/30 px-2 py-1.5"
                    >
                      <div className="min-w-0 flex-1">
                        <p
                          className="truncate text-sm font-extrabold uppercase tracking-wide text-foreground"
                          title={plan.name}
                        >
                          {plan.name}
                        </p>

                        <p className="mt-1 text-[11px] text-muted-foreground">
                          {plan.adultContent
                            ? 'Com adulto'
                            : 'Sem adulto'}
                        </p>

                        <p className="text-[10px] text-muted-foreground">
                          {plan.connections} {plan.connections === 1
                            ? 'conexão'
                            : 'conexões'}
                        </p>
                      </div>

                      <Button
                        size="sm"
                        disabled={!!generating}
                        onClick={() => void generateTrial(plan)}
                        className="h-auto min-h-10 shrink-0 flex-col gap-1 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-bold text-black shadow-sm transition-colors hover:bg-amber-400"
                        title={`Gerar teste em ${group.panel.name} - ${plan.name}`}
                      >
                        <span className="flex items-center justify-center gap-1.5">
                          {generating === plan.id
                            ? <Loader2 className="size-3.5 animate-spin" />
                            : <Zap className="size-3.5" />}
                          {generating === plan.id
                            ? 'Gerando...'
                            : 'Gerar teste'}
                        </span>

                        <span className="rounded-md bg-black/10 px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wider">
                          {formatXuiDuration(
                            plan.durationValue,
                            plan.durationUnit
                          )}
                        </span>
                      </Button>
                    </div>
                  ))}
                </div>
              </section>
            ))}
          </div>
        )}

        {!loading && !error && groups.length > 0 && (

          <p className="text-[11px] text-muted-foreground">

            {groups.length} {groups.length === 1
                ? 'servidor'
                : 'servidores'} · {plans.length} {plans.length === 1
                ? 'plano de teste'
                : 'planos de teste'}

          </p>

        )}

        <Dialog

          open={trialOpen}

          onOpenChange={open => {

            if (!generationLock.current) {

              setTrialOpen(open)

              if (!open) {

                setTrialMessage('')
                setTrialNotice('')
                setCopied(false)

              }

            }

          }}

        >

          <DialogContent className="!top-[5dvh] !translate-y-0 max-h-[90dvh] overflow-y-auto sm:max-w-xl">

            <DialogHeader>

              <DialogTitle className="flex items-center gap-2">

                <Zap className="size-5 text-amber-400" />

                {trialMessage
                  ? 'Teste gerado com sucesso'
                  : 'Gerar teste'}

              </DialogTitle>

              <DialogDescription>

                {trialMessage
                  ? 'Copie seus dados de acesso abaixo.'
                  : 'Estamos preparando seus dados de acesso.'}

              </DialogDescription>

            </DialogHeader>

            {generating && (
              <CommercialProcessing
                title="Estamos preparando seu teste"
                description="Aguarde um instante. Seus dados de acesso estarão disponíveis em breve."
              />
            )}

            {trialNotice && (

              <p role="status" className="rounded-lg border p-3 text-sm">

                {trialNotice}

              </p>

            )}

            {trialMessage && (

              <div className="space-y-3">

                <textarea

                  readOnly

                  value={trialMessage}

                  rows={14}

                  className="w-full rounded-lg border bg-background p-4 text-sm"

                />

                <Button

                  className="w-full bg-amber-500 text-black hover:bg-amber-400"

                  onClick={() => void copyTrial()}

                >

                  {copied
                    ? 'Mensagem copiada!'
                    : 'Copiar mensagem completa'}

                </Button>

              </div>

            )}

          </DialogContent>

        </Dialog>

      </CardContent>

    </Card>

  )

}
