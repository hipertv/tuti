import { useState, useEffect, useRef } from 'react'
import {
  listXuiPanels,
  testXuiConnection,
  type XuiPanel
} from '@/services/xui'

import {
  listXuiCommercialPlans,
  deactivateXuiCommercialPlan,
  formatXuiDuration,
  type XuiCommercialPlan
} from '@/services/xuiPlans'

import XuiPlanForm from '@/components/XuiPlanForm'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableCaption,
} from '@/components/ui/table'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Server as ServerIcon,
  Package,
  Activity,
  RefreshCw,
  Loader2,
  Plus,
  Pencil,
  Ban,
} from 'lucide-react'
import { toast } from 'sonner'

export default function PlanosServidores() {
  const [plans, setPlans] = useState<XuiCommercialPlan[]>([])
  const [servers, setServers] = useState<XuiPanel[]>([])
  const [loading, setLoading] = useState(true)
  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] =
    useState<XuiCommercialPlan | null>(null)
  const [loadError, setLoadError] = useState('')
  const [checking, setChecking] = useState('')
  const [deactivating, setDeactivating] = useState('')
  const [connections, setConnections] = useState<
    Record<string, { online: boolean; checkedAt: number }>
  >({})

  const loadSequence = useRef(0)
  const checkLock = useRef(false)
  const actionLock = useRef(false)

  useEffect(() => {
    document.title = 'Planos e Servidores | Gestor SaaS IPTV'
    loadData()

    const onSync = () => loadData()
    window.addEventListener('iptv:sync_completed', onSync)
    return () => window.removeEventListener('iptv:sync_completed', onSync)
  }, [])

  async function loadData() {

    const sequence = ++loadSequence.current

    setLoading(true)
    setLoadError('')

    try {

      const [firstPage, panels] = await Promise.all([
        listXuiCommercialPlans(100, 0),
        listXuiPanels()
      ])

      const allPlans = [...firstPage]

      let page = firstPage
      let offset = 100

      while (page.length === 100) {

        if (offset >= 10000) {
          throw new Error('Limite de consulta atingido.')
        }

        page = await listXuiCommercialPlans(
          100,
          offset
        )

        allPlans.push(...page)

        offset += 100

      }

      if (sequence !== loadSequence.current) return

      setPlans(allPlans)
      setServers(panels)

      setConnections({})

    } catch (error: unknown) {

      if (sequence !== loadSequence.current) return

      const message =
        error instanceof Error
          ? error.message
          : 'Falha ao carregar dados.'

      setLoadError(message)

      toast.error(message)

    } finally {

      if (sequence === loadSequence.current) {
        setLoading(false)
      }

    }

  }

  function openNewPlan() {

    setEditing(null)
    setFormOpen(true)

  }

  function openEditPlan(plan: XuiCommercialPlan) {

    setEditing(plan)
    setFormOpen(true)

  }

  async function checkServer(panelId: string) {

    if (checkLock.current) return

    checkLock.current = true
    setChecking(panelId)

    try {

      const result =
        await testXuiConnection(panelId)

      const online =
        result.success === true &&
        result.verified === true

      setConnections(current => ({
        ...current,
        [panelId]: {
          online,
          checkedAt: Date.now()
        }
      }))

      if (online) {
        toast.success('Conexão XUI confirmada.')
      } else {
        toast.error('Conexão XUI não confirmada.')
      }

    } catch (_) {

      setConnections(current => ({
        ...current,
        [panelId]: {
          online: false,
          checkedAt: Date.now()
        }
      }))

      toast.error('Falha na verificação.')

    } finally {

      checkLock.current = false
      setChecking('')

    }

  }

  async function deactivatePlan(
    plan: XuiCommercialPlan
  ) {

    if (actionLock.current) return

    if (!window.confirm(
      'Desativar o plano "' + plan.name + '"?'
    )) return

    actionLock.current = true
    setDeactivating(plan.id)

    try {

      const result =
        await deactivateXuiCommercialPlan(plan.id)

      setPlans(current =>
        current.map(item =>
          item.id === result.id ? result : item
        )
      )

      toast.success('Plano desativado.')

    } catch (error: unknown) {

      toast.error(
        error instanceof Error
          ? error.message
          : 'Falha ao desativar plano.'
      )

    } finally {

      actionLock.current = false
      setDeactivating('')

    }

  }

  const money = (value: number) =>
    value.toLocaleString('pt-BR', {
      style: 'currency',
      currency: 'BRL'
    })

  const availablePanels = servers.filter(
    panel =>
      panel.hasCredentials &&
      panel.status === 'CONNECTION_VERIFIED'
  )


  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="gradient-text text-2xl font-bold tracking-tight text-foreground">
            Planos & Servidores
          </h1>
          <p className="text-sm text-muted-foreground">
            Catálogo comercial vinculado aos servidores XUI.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            onClick={openNewPlan}
            disabled={
              loading ||
              Boolean(loadError) ||
              availablePanels.length === 0
            }
            size="sm"
            className="gap-2 rounded-xl font-semibold"
          >
            <Plus className="size-4" />
            Adicionar plano
          </Button>
        <Button
          disabled={loading || Boolean(checking)}
          onClick={loadData}
          variant="outline"
          size="sm"
          className="gap-2 rounded-xl font-semibold transition-all hover:border-orange-500/50 hover:text-orange-300"
        >
          <RefreshCw className={`size-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
          Atualizar Dados
        </Button>
        </div>
      </div>

      {loadError && (
        <div
          role="alert"
          className="rounded-xl border border-destructive/40 p-3 text-sm text-destructive"
        >
          {loadError}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* SERVIDORES */}
        <div className="lg:col-span-1 space-y-4">
          <Card className="card-hover stagger-in">
            <CardHeader className="pb-3 border-b">
              <CardTitle className="text-base flex items-center gap-2">
                <ServerIcon className="size-4 text-cyan-400" aria-hidden="true" />
                Situação dos Servidores
              </CardTitle>
              <CardDescription className="text-xs">
                Servidores XUI cadastrados. Verificação sob demanda.
              </CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              {loading ? (
                <div className="p-8 text-center text-muted-foreground">
                  <Loader2
                    className="size-6 animate-spin mx-auto text-cyan-400"
                    aria-hidden="true"
                  />
                </div>
              ) : servers.length === 0 ? (
                <div className="p-8 text-center text-muted-foreground text-xs">
                  Nenhum servidor XUI cadastrado.
                </div>
              ) : (
                <div className="divide-y">
                  {servers.map((srv) => (
                    <div
                      key={srv.id}
                      className="p-4 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0 space-y-1">
                        <p className="font-semibold text-sm text-foreground truncate">
                          {srv.name}
                        </p>

                        {connections[srv.id] ? (
                          <Badge
                            variant="outline"
                            className={
                              connections[srv.id].online
                                ? 'text-lime-400 border-lime-500/40'
                                : 'text-amber-400 border-amber-500/40'
                            }
                          >
                            {connections[srv.id].online
                              ? 'Conexão confirmada'
                              : 'Não confirmado'}
                          </Badge>
                        ) : (
                          <Badge variant="outline">
                            Não verificado agora
                          </Badge>
                        )}

                        {connections[srv.id] && (
                          <p className="text-[10px] text-muted-foreground">
                            {new Date(
                              connections[srv.id].checkedAt
                            ).toLocaleTimeString('pt-BR')}
                          </p>
                        )}
                      </div>

                      <Button
                        variant="outline"
                        size="sm"
                        disabled={
                          Boolean(checking) ||
                          loading ||
                          !srv.hasCredentials
                        }
                        onClick={() => void checkServer(srv.id)}
                        className="gap-1"
                      >
                        <Activity className="size-3" />
                        {checking === srv.id
                          ? 'Testando'
                          : 'Verificar'}
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* PLANOS / PACOTES */}
        <div className="lg:col-span-2 space-y-4">
          <Card className="card-hover stagger-in" style={{ animationDelay: '80ms' }}>
            <CardHeader className="pb-3 border-b">
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="text-base flex items-center gap-2">
                    <Package className="size-4 text-orange-400" aria-hidden="true" />
                    Catálogo de Pacotes & Preços
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Planos comerciais associados aos packages originais do XUI.
                  </CardDescription>
                </div>
                <Badge variant="outline">{plans.filter(plan => plan.status === 'active').length} planos ativos</Badge>
              </div>
            </CardHeader>

            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <Table>
                  <TableCaption className="py-2 text-xs">
                    Planos locais vinculados aos packages reais dos servidores XUI.
                  </TableCaption>
                  <TableHeader>
                    <TableRow>
                      <TableHead scope="col">Plano</TableHead>
                      <TableHead scope="col">Servidor</TableHead>
                      <TableHead scope="col">Preço</TableHead>
                      <TableHead scope="col">Package ID</TableHead>
                      <TableHead scope="col">Duração</TableHead>
                      <TableHead scope="col">Créditos</TableHead>
                      <TableHead scope="col">Conexões</TableHead>
                      <TableHead scope="col">Situação</TableHead>
                      <TableHead scope="col" className="text-right">
                        Ações
                      </TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {loading ? (
                      <TableRow>
                        <TableCell colSpan={9} className="text-center py-8 text-muted-foreground">
                          <Loader2
                            className="size-6 animate-spin mx-auto text-orange-400"
                            aria-hidden="true"
                          />
                        </TableCell>
                      </TableRow>
                    ) : plans.length === 0 ? (
                      <TableRow>
                        <TableCell
                          colSpan={9}
                          className="text-center py-8 text-muted-foreground text-xs"
                        >
                          Nenhum plano cadastrado. Clique em Adicionar plano.
                        </TableCell>
                      </TableRow>
                    ) : (
                      plans.map((plan) => (
                        <TableRow
                          key={plan.id}
                          className="transition-colors hover:bg-muted/50"
                        >
                          <TableCell>
                            <p className="font-semibold text-sm">
                              {plan.name}
                            </p>
                            <div className="mt-1 flex flex-wrap gap-1">
                              <Badge variant="outline">
                                {plan.adultContent
                                  ? 'Com adulto'
                                  : 'Sem adulto'}
                              </Badge>
                              {plan.isTest && (
                                <Badge variant="secondary">
                                  Teste
                                </Badge>
                              )}
                              {plan.showQuickTest && (
                                <Badge variant="outline">
                                  Teste rápido
                                </Badge>
                              )}
                            </div>
                          </TableCell>

                          <TableCell className="text-xs">
                            {servers.find(
                              srv => srv.id === plan.panelId
                            )?.name ?? 'Servidor indisponível'}
                          </TableCell>

                          <TableCell>
                            <span className="font-semibold text-sm">
                              {plan.isTest
                                ? '—'
                                : money(
                                    plan.hasCustomPrice
                                      ? plan.myPrice
                                      : plan.price
                                  )}
                            </span>
                          </TableCell>

                          <TableCell className="text-xs">
                            <p className="font-mono">
                              ID {plan.remotePackageId}
                            </p>
                            <p className="text-muted-foreground">
                              {plan.remotePackageName}
                            </p>
                          </TableCell>

                          <TableCell className="whitespace-nowrap text-xs">
                            {formatXuiDuration(
                              plan.durationValue,
                              plan.durationUnit
                            )}
                          </TableCell>

                          <TableCell>{plan.credits}</TableCell>
                          <TableCell>{plan.connections}</TableCell>

                          <TableCell>
                            <Badge
                              variant="outline"
                              className={
                                plan.status === 'active'
                                  ? 'text-lime-400 border-lime-500/40 bg-lime-500/10'
                                  : 'text-muted-foreground'
                              }
                            >
                              {plan.status === 'active'
                                ? 'Ativo'
                                : 'Inativo'}
                            </Badge>

                            {plan.executionStatus !== 'verified' && (
                              <p className="mt-1 text-[10px] text-muted-foreground">
                                Geração bloqueada
                              </p>
                            )}
                          </TableCell>

                          <TableCell>
                            <div className="flex justify-end gap-1">
                              <Button
                                variant="outline"
                                size="sm"
                                disabled={Boolean(deactivating)}
                                onClick={() => openEditPlan(plan)}
                                aria-label={'Editar ' + plan.name}
                              >
                                <Pencil className="size-3.5" />
                              </Button>

                              <Button
                                variant="ghost"
                                size="sm"
                                disabled={
                                  Boolean(deactivating) ||
                                  plan.status === 'inactive'
                                }
                                onClick={() => void deactivatePlan(plan)}
                                aria-label={'Desativar ' + plan.name}
                              >
                                <Ban className="size-3.5" />
                              </Button>
                            </div>
                          </TableCell>
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <XuiPlanForm
        open={formOpen}
        onOpenChange={setFormOpen}
        panels={availablePanels}
        editing={editing}
        onSaved={() => {
          setEditing(null)
          void loadData()
        }}
      />

    </div>
  )
}
