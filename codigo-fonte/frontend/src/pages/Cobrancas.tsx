import { useState, useEffect, useMemo } from 'react'
import { getInvoices, confirmAndRenewInvoice, createInvoice } from '@/services/billing'
import { getClients, getResellers } from '@/services/data'
import type { Invoice, Client, Reseller } from '@/types/iptv'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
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
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog'
import { toast } from 'sonner'
import { cn } from '@/lib/utils'
import { PageHeader } from '@/components/PageHeader'
import { KpiCard } from '@/components/KpiCard'
import {
  Receipt,
  QrCode,
  Copy,
  CheckCircle,
  Clock,
  AlertCircle,
  PlusCircle,
  RefreshCw,
  Loader2,
  Search,
  DollarSign,
  ArrowUpRight,
  ShieldCheck,
} from 'lucide-react'
import { BillingMessagesList } from '@/components/billing/BillingMessagesList'

export default function Cobrancas() {
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [loading, setLoading] = useState(true)

  // Filtros
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [searchTerm, setSearchTerm] = useState('')

  // Modal Pix QR Code
  const [pixModalOpen, setPixModalOpen] = useState(false)
  const [activeInvoice, setActiveInvoice] = useState<Invoice | null>(null)

  // Confirmação de renovação
  const [renewingId, setRenewingId] = useState<string | null>(null)

  // Nova fatura modal
  const [newInvoiceOpen, setNewInvoiceOpen] = useState(false)
  const [clients, setClients] = useState<Client[]>([])
  const [resellers, setResellers] = useState<Reseller[]>([])
  const [targetType, setTargetType] = useState<'client' | 'reseller'>('client')
  const [selectedTargetId, setSelectedTargetId] = useState('')
  const [newAmount, setNewAmount] = useState('25.00')
  const [newDueDate, setNewDueDate] = useState('')
  const [creating, setCreating] = useState(false)

  useEffect(() => {
    document.title = 'Cobranças & Pix Mercado Pago | Gestor SaaS IPTV'
    loadInvoices()
  }, [])

  async function loadInvoices() {
    setLoading(true)
    try {
      const data = await getInvoices()
      setInvoices(data)
    } catch (err: any) {
      toast.error('Erro ao carregar faturas: ' + (err?.message || 'Falha'))
    } finally {
      setLoading(false)
    }
  }

  async function loadTargets() {
    try {
      const [c, r] = await Promise.all([getClients(), getResellers()])
      setClients(c)
      setResellers(r)
      if (c.length > 0 && !selectedTargetId) {
        setSelectedTargetId(c[0].id)
      }
    } catch {
      /* intentionally ignored */
    }
  }

  function handleOpenNewModal() {
    loadTargets()
    const d = new Date()
    d.setDate(d.getDate() + 3)
    setNewDueDate(d.toISOString().split('T')[0])
    setNewInvoiceOpen(true)
  }

  async function handleCreateInvoiceSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedTargetId) {
      toast.error('Selecione um cliente ou revendedor.')
      return
    }

    setCreating(true)
    try {
      const res = await createInvoice({
        target_type: targetType,
        target_id: selectedTargetId,
        amount: parseFloat(newAmount) || 25,
        due_date: newDueDate,
      })

      if (res.success) {
        toast.success('Fatura emitida com sucesso!')
        setNewInvoiceOpen(false)
        loadInvoices()
        if (res.invoice.pix_copy_paste || res.invoice.pix_qr_code) {
          setActiveInvoice(res.invoice)
          setPixModalOpen(true)
        }
      } else {
        toast.error('Erro: ' + res.message)
      }
    } catch (err: any) {
      toast.error('Erro ao emitir fatura: ' + (err?.message || 'Falha'))
    } finally {
      setCreating(false)
    }
  }

  async function handleConfirmAndRenew(inv: Invoice) {
    setRenewingId(inv.id)
    try {
      const res = await confirmAndRenewInvoice(inv.id)
      if (res.success) {
        toast.success(res.message)
        loadInvoices()
      } else {
        toast.error('Aviso: ' + res.message)
      }
    } catch (err: any) {
      toast.error('Erro na renovação: ' + (err?.message || 'Falha'))
    } finally {
      setRenewingId(null)
    }
  }

  function handleCopyPix(code: string) {
    navigator.clipboard.writeText(code)
    toast.success('Código Pix Copia e Cola copiado para a área de transferência!')
  }

  const filteredInvoices = useMemo(() => {
    return invoices.filter((inv) => {
      const matchSearch =
        inv.invoice_number.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (inv.client_username &&
          inv.client_username.toLowerCase().includes(searchTerm.toLowerCase())) ||
        (inv.reseller_username &&
          inv.reseller_username.toLowerCase().includes(searchTerm.toLowerCase()))

      const matchStatus = statusFilter === 'ALL' ? true : inv.status === statusFilter

      return matchSearch && matchStatus
    })
  }, [invoices, searchTerm, statusFilter])

  const kpiOpen = useMemo(
    () =>
      invoices
        .filter((inv) => inv.status === 'PENDING' || inv.status === 'OVERDUE')
        .reduce((acc, inv) => acc + (inv.amount || 0), 0),
    [invoices],
  )
  const kpiPaid = useMemo(
    () =>
      invoices
        .filter((inv) => inv.status === 'PAID')
        .reduce((acc, inv) => acc + (inv.amount || 0), 0),
    [invoices],
  )
  const kpiOverdue = useMemo(
    () =>
      invoices
        .filter((inv) => inv.status === 'OVERDUE')
        .reduce((acc, inv) => acc + (inv.amount || 0), 0),
    [invoices],
  )
  const countByStatus = useMemo(() => {
    const c = { PENDING: 0, PAID: 0, OVERDUE: 0 }
    invoices.forEach((inv) => {
      if (inv.status === 'PENDING') c.PENDING++
      else if (inv.status === 'PAID') c.PAID++
      else if (inv.status === 'OVERDUE') c.OVERDUE++
    })
    return c
  }, [invoices])

  const BRL = (v: number) => v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Financeiro"
        title="Cobranças & Pix"
        description="Emita faturas de renovação, gere QR Code Pix com Mercado Pago e renove automaticamente no Sigma."
        actions={
          <>
            <Button
              onClick={loadInvoices}
              variant="outline"
              size="sm"
              className="gap-2 rounded-xl font-semibold"
            >
              <RefreshCw className={cn('size-4', loading && 'animate-spin')} aria-hidden="true" />
              Atualizar
            </Button>
            <Button onClick={handleOpenNewModal} size="sm" className="btn-bold gap-2 rounded-xl">
              <PlusCircle className="size-4" aria-hidden="true" />
              Nova Fatura
            </Button>
          </>
        }
      />

      {/* KPIs de cobrança — calculados das faturas reais */}
      <div className="grid gap-4 sm:grid-cols-3">
        <KpiCard
          label="Total a receber (em aberto)"
          value={BRL(kpiOpen)}
          hint={`${countByStatus.PENDING} pendente(s), ${countByStatus.OVERDUE} atrasada(s)`}
          icon={<DollarSign className="size-5" />}
        />
        <KpiCard
          label="Pagas / Renovadas"
          value={BRL(kpiPaid)}
          hint={`${countByStatus.PAID} fatura(s) confirmada(s)`}
          tone="positive"
          icon={<CheckCircle className="size-5" />}
        />
        <KpiCard
          label="Vencidas"
          value={BRL(kpiOverdue)}
          hint={`${countByStatus.OVERDUE} fatura(s) em atraso`}
          tone="negative"
          icon={<AlertCircle className="size-5" />}
        />
      </div>

      {/* Filtros */}
      <Card className="stagger-in">
        <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1">
            <Label htmlFor="search-inv" className="text-xs">
              Buscar por Número / Usuário
            </Label>
            <div className="relative">
              <Search
                className="absolute left-3 top-2.5 size-4 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                id="search-inv"
                placeholder="FAT-000000 ou login do cliente…"
                className="pl-9 text-sm"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-1">
            <Label className="text-xs">Situação do Pagamento</Label>
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger>
                <SelectValue placeholder="Todos os status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">Todas as situações</SelectItem>
                <SelectItem value="PENDING">Pendentes</SelectItem>
                <SelectItem value="PAID">Pagas / Renovadas</SelectItem>
                <SelectItem value="OVERDUE">Atrasadas</SelectItem>
                <SelectItem value="CANCELED">Canceladas</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      {/* Tabela de Faturas */}
      <Card className="card-hover stagger-in" style={{ animationDelay: '80ms' }}>
        <CardHeader className="px-6 py-4 border-b">
          <CardTitle className="text-base font-semibold">Histórico de Faturas e Ciclos</CardTitle>
          <CardDescription className="text-xs">
            Acompanhe o status do pagamento e a execução da renovação no Sigma.
          </CardDescription>
        </CardHeader>

        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <Table>
              <TableCaption className="py-2 text-xs">
                Faturas emitidas com integração Mercado Pago Pix.
              </TableCaption>
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">Fatura</TableHead>
                  <TableHead scope="col">Destinatário</TableHead>
                  <TableHead scope="col">Plano / Detalhe</TableHead>
                  <TableHead scope="col">Valor</TableHead>
                  <TableHead scope="col">Vencimento</TableHead>
                  <TableHead scope="col">Situação</TableHead>
                  <TableHead scope="col">Status Sigma</TableHead>
                  <TableHead scope="col" className="text-right">
                    Ações
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {loading ? (
                  <TableRow>
                    <TableCell colSpan={8} className="text-center py-12 text-muted-foreground">
                      <Loader2
                        className="size-6 animate-spin mx-auto text-orange-400"
                        aria-hidden="true"
                      />
                    </TableCell>
                  </TableRow>
                ) : filteredInvoices.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8} className="text-center py-12 text-muted-foreground">
                      <Receipt className="size-8 mx-auto mb-2 opacity-40" aria-hidden="true" />
                      <p className="font-medium text-foreground">Nenhuma fatura encontrada</p>
                      <p className="text-xs mt-1">
                        Emita uma fatura de renovação para gerar o código Pix e renovar acessos.
                      </p>
                    </TableCell>
                  </TableRow>
                ) : (
                  filteredInvoices.map((inv) => (
                    <TableRow key={inv.id} className="transition-colors hover:bg-muted/50">
                      <TableCell className="font-mono text-xs font-semibold">
                        {inv.invoice_number}
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col text-xs">
                          <span className="font-bold text-foreground">
                            {inv.target_type === 'client'
                              ? inv.client_username
                              : inv.reseller_username}
                          </span>
                          <span className="text-muted-foreground capitalize">
                            {inv.target_type === 'client' ? 'Cliente Direto' : 'Revendedor Direto'}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-xs">{inv.plan_name || 'Renovação'}</TableCell>
                      <TableCell className="font-semibold text-sm whitespace-nowrap">
                        R$ {inv.amount.toFixed(2)}
                      </TableCell>
                      <TableCell className="text-xs whitespace-nowrap">{inv.due_date}</TableCell>
                      <TableCell>
                        {inv.status === 'PAID' ? (
                          <Badge variant="default" className="bg-lime-500 text-black">
                            Pago
                          </Badge>
                        ) : inv.status === 'OVERDUE' ? (
                          <Badge variant="destructive">Vencido</Badge>
                        ) : (
                          <Badge variant="outline" className="border-amber-500 text-amber-400">
                            Pendente
                          </Badge>
                        )}
                      </TableCell>
                      <TableCell className="text-xs">
                        {inv.renewal_status === 'RENEWED' ? (
                          <Badge
                            variant="outline"
                            className="border-violet-500/40 bg-violet-500/10 text-violet-400"
                          >
                            Renovado
                          </Badge>
                        ) : inv.renewal_status === 'FAILED' ? (
                          <Badge variant="destructive">Erro Sigma</Badge>
                        ) : (
                          <span className="text-muted-foreground">Aguardando</span>
                        )}
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          {(inv.pix_copy_paste || inv.pix_qr_code) && inv.status !== 'PAID' && (
                            <Button
                              variant="outline"
                              size="sm"
                              className="h-8 gap-1 text-xs"
                              onClick={() => {
                                setActiveInvoice(inv)
                                setPixModalOpen(true)
                              }}
                              aria-label={`Ver Pix da fatura ${inv.invoice_number}`}
                            >
                              <QrCode className="size-3.5 text-lime-400" aria-hidden="true" />
                              Pix
                            </Button>
                          )}

                          {inv.status !== 'PAID' && (
                            <Button
                              variant="default"
                              size="sm"
                              className="btn-bold h-8 gap-1 text-xs rounded-lg"
                              disabled={renewingId === inv.id}
                              onClick={() => handleConfirmAndRenew(inv)}
                              aria-label={`Confirmar pagamento e renovar fatura ${inv.invoice_number}`}
                            >
                              {renewingId === inv.id ? (
                                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                              ) : (
                                <CheckCircle className="size-3.5" aria-hidden="true" />
                              )}
                              Confirmar & Renovar
                            </Button>
                          )}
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

      {/* MODAL QR CODE PIX MERCADO PAGO */}
      <Dialog open={pixModalOpen} onOpenChange={setPixModalOpen}>
        <DialogContent className="max-w-md text-center">
          <DialogHeader>
            <DialogTitle className="flex items-center justify-center gap-2">
              <QrCode className="size-5 text-lime-400" aria-hidden="true" />
              Pagamento Pix: {activeInvoice?.invoice_number}
            </DialogTitle>
            <DialogDescription>
              Escaneie o QR Code no app do seu banco ou use a chave Copia e Cola para pagar.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4 py-4 flex flex-col items-center">
            {activeInvoice?.pix_qr_code ? (
              <div className="p-3 bg-white rounded-xl shadow-inner border inline-block">
                <img
                  src={`data:image/png;base64,${activeInvoice.pix_qr_code}`}
                  alt="QR Code Pix do Mercado Pago"
                  className="size-48 object-contain"
                  width={192}
                  height={192}
                />
              </div>
            ) : (
              <div className="p-6 bg-muted rounded-lg text-xs text-muted-foreground">
                QR Code visual não retornado pela API. Utilize o Copia e Cola abaixo.
              </div>
            )}

            <div className="text-center">
              <p className="text-2xl font-bold text-foreground">
                R$ {activeInvoice?.amount.toFixed(2)}
              </p>
              <p className="text-xs text-muted-foreground">
                Destinatário: {activeInvoice?.client_username || activeInvoice?.reseller_username}
              </p>
            </div>

            {activeInvoice?.pix_copy_paste && (
              <div className="w-full space-y-2">
                <Label htmlFor="pix-copia-cola" className="text-xs text-left block">
                  Pix Copia e Cola
                </Label>
                <div className="flex gap-2">
                  <Input
                    id="pix-copia-cola"
                    readOnly
                    value={activeInvoice.pix_copy_paste}
                    className="font-mono text-xs select-all"
                  />
                  <Button
                    size="sm"
                    className="btn-bold gap-1 shrink-0 rounded-lg"
                    onClick={() => handleCopyPix(activeInvoice.pix_copy_paste || '')}
                    aria-label="Copiar código Pix"
                  >
                    <Copy className="size-4" aria-hidden="true" />
                    Copiar
                  </Button>
                </div>
              </div>
            )}
          </div>

          <DialogFooter className="flex justify-between sm:justify-between w-full">
            <Button variant="outline" onClick={() => setPixModalOpen(false)}>
              Fechar
            </Button>
            {activeInvoice && (
              <Button
                className="btn-bold gap-1 rounded-xl"
                onClick={() => {
                  setPixModalOpen(false)
                  handleConfirmAndRenew(activeInvoice)
                }}
              >
                <CheckCircle className="size-4" aria-hidden="true" />
                Já Pagou? Renovar Agora
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* MODAL NOVA FATURA */}
      <Dialog open={newInvoiceOpen} onOpenChange={setNewInvoiceOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Receipt className="size-5 text-orange-400" aria-hidden="true" />
              Emitir Nova Fatura
            </DialogTitle>
            <DialogDescription>
              Selecione o cliente direto ou revendedor para gerar a fatura de ciclo.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleCreateInvoiceSubmit} className="space-y-4 py-2">
            <div className="space-y-2">
              <Label className="text-xs">Tipo de Destinatário</Label>
              <Select
                value={targetType}
                onValueChange={(val: 'client' | 'reseller') => {
                  setTargetType(val)
                  setSelectedTargetId(
                    val === 'client' ? clients[0]?.id || '' : resellers[0]?.id || '',
                  )
                }}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="client">Cliente Direto</SelectItem>
                  <SelectItem value="reseller">Revendedor Direto (Mensalista)</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label className="text-xs">
                Selecione o {targetType === 'client' ? 'Cliente' : 'Revendedor'}
              </Label>
              <Select value={selectedTargetId} onValueChange={setSelectedTargetId}>
                <SelectTrigger>
                  <SelectValue placeholder="Selecione o destinatário" />
                </SelectTrigger>
                <SelectContent>
                  {targetType === 'client'
                    ? clients.map((c) => (
                        <SelectItem key={c.id} value={c.id}>
                          {c.username} - {c.name || 'Sem nome'} ({c.plan_name})
                        </SelectItem>
                      ))
                    : resellers.map((r) => (
                        <SelectItem key={r.id} value={r.id}>
                          {r.username} - {r.name || 'Sem nome'} (Créditos: {r.credits})
                        </SelectItem>
                      ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label htmlFor="new-amount" className="text-xs">
                Valor (R$)
              </Label>
              <Input
                id="new-amount"
                type="number"
                step="0.01"
                min="1"
                required
                value={newAmount}
                onChange={(e) => setNewAmount(e.target.value)}
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="new-due" className="text-xs">
                Data de Vencimento
              </Label>
              <Input
                id="new-due"
                type="date"
                required
                value={newDueDate}
                onChange={(e) => setNewDueDate(e.target.value)}
              />
            </div>

            <DialogFooter className="pt-2">
              <Button type="button" variant="outline" onClick={() => setNewInvoiceOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={creating} className="btn-bold rounded-xl">
                {creating ? (
                  <>
                    <Loader2 className="mr-2 size-4 animate-spin" aria-hidden="true" />
                    Gerando Fatura Pix…
                  </>
                ) : (
                  'Gerar Fatura'
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <BillingMessagesList />
    </div>
  )
}
