// Tela Financeiro: cobranças (invoices) da coleção real, sem gateway simulado.
// Lista com filtros por status, totais, baixa de pagamento e nova cobrança —
// todas as escritas passam pelo hook /backend/v1/finance/* (validação + auditoria).
import { useCallback, useEffect, useMemo, useState } from 'react'
import pb from '@/lib/pocketbase/client'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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
} from '@/components/ui/table'
import { useToast } from '@/hooks/use-toast'
import { extractFieldErrors, getErrorMessage } from '@/lib/pocketbase/errors'
import { formatCurrency, formatDate } from '@/lib/gestor/format'
import { useSession } from '@/lib/gestor/session'
import {
  cancelInvoice,
  createInvoice,
  listClients,
  listInvoices,
  payInvoice,
} from '@/lib/gestor/api'
import type { Client, Invoice } from '@/lib/gestor/types'

const STATUS_LABEL: Record<Invoice['status'], string> = {
  pending: 'Pendente',
  paid: 'Paga',
  overdue: 'Vencida',
  canceled: 'Cancelada',
}

const statusVariant = (s: Invoice['status']) =>
  s === 'paid'
    ? 'default'
    : s === 'overdue'
      ? 'destructive'
      : s === 'canceled'
        ? 'secondary'
        : 'outline'

const Finance = () => {
  const { user } = useSession()
  const { toast } = useToast()

  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [clients, setClients] = useState<Client[]>([])
  const [loading, setLoading] = useState(true)
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [search, setSearch] = useState('')

  const [createOpen, setCreateOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState({
    description: '',
    amount: '',
    due_date: '',
    client_id: '',
    notes: '',
  })
  const [formErrors, setFormErrors] = useState<Record<string, string>>({})

  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const [inv, cli] = await Promise.all([listInvoices(), listClients()])
      setInvoices(inv)
      setClients(cli)
    } catch (e) {
      toast({
        title: 'Erro ao carregar cobranças',
        description: getErrorMessage(e),
        variant: 'destructive',
      })
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    load()
    // Atualiza a lista em tempo real quando uma cobrança muda no banco.
    const unsub = pb.collection('invoices').subscribe('*', () => {
      load()
    })
    return () => {
      pb.collection('invoices').unsubscribe('*')
    }
  }, [load])

  const totals = useMemo(() => {
    const acc: Record<Invoice['status'], { count: number; amount: number }> = {
      pending: { count: 0, amount: 0 },
      paid: { count: 0, amount: 0 },
      overdue: { count: 0, amount: 0 },
      canceled: { count: 0, amount: 0 },
    }
    for (const inv of invoices) {
      acc[inv.status].count += 1
      acc[inv.status].amount += inv.amount || 0
    }
    return acc
  }, [invoices])

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase()
    return invoices.filter((inv) => {
      if (statusFilter !== 'all' && inv.status !== statusFilter) return false
      if (!term) return true
      const client = inv.expand?.client_id?.name || ''
      return (
        inv.description.toLowerCase().includes(term) ||
        client.toLowerCase().includes(term) ||
        String(inv.amount).includes(term)
      )
    })
  }, [invoices, statusFilter, search])

  const validate = () => {
    const errs: Record<string, string> = {}
    if (!form.description.trim()) errs.description = 'Informe a descrição da cobrança'
    const amount = Number(form.amount.replace(',', '.'))
    if (!form.amount.trim() || isNaN(amount) || amount <= 0)
      errs.amount = 'Informe um valor maior que zero'
    if (form.due_date && isNaN(new Date(form.due_date).getTime())) errs.due_date = 'Data inválida'
    setFormErrors(errs)
    return Object.keys(errs).length === 0
  }

  const onCreate = async () => {
    if (!validate()) return
    setSaving(true)
    try {
      await createInvoice({
        description: form.description.trim(),
        amount: Number(form.amount.replace(',', '.')),
        due_date: form.due_date || undefined,
        client_id: form.client_id || undefined,
        notes: form.notes.trim() || undefined,
      })
      toast({ title: 'Cobrança criada', description: 'A cobrança foi registrada como pendente.' })
      setCreateOpen(false)
      setForm({ description: '', amount: '', due_date: '', client_id: '', notes: '' })
      load()
    } catch (e) {
      const fieldErrs = extractFieldErrors(e)
      if (Object.keys(fieldErrs).length > 0) {
        setFormErrors(fieldErrs)
      }
      toast({
        title: 'Erro ao criar cobrança',
        description: getErrorMessage(e),
        variant: 'destructive',
      })
    } finally {
      setSaving(false)
    }
  }

  const onPay = async (inv: Invoice) => {
    setBusyId(inv.id)
    try {
      await payInvoice(inv.id)
      toast({ title: 'Pagamento registrado', description: 'Cobrança marcada como paga.' })
      load()
    } catch (e) {
      toast({ title: 'Erro ao dar baixa', description: getErrorMessage(e), variant: 'destructive' })
    } finally {
      setBusyId(null)
    }
  }

  const onCancel = async (inv: Invoice) => {
    setBusyId(inv.id)
    try {
      await cancelInvoice(inv.id)
      toast({ title: 'Cobrança cancelada' })
      load()
    } catch (e) {
      toast({ title: 'Erro ao cancelar', description: getErrorMessage(e), variant: 'destructive' })
    } finally {
      setBusyId(null)
    }
  }

  const canManage = user?.role === 'admin' || user?.role === 'superadmin'

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gold-gradient">Financeiro</h1>
          <p className="text-sm text-muted-foreground">
            Cobranças registradas no banco — sem gateway integrado (aguardando credencial).
          </p>
        </div>
        {canManage && (
          <Button onClick={() => setCreateOpen(true)} aria-label="Nova cobrança">
            Nova cobrança
          </Button>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {(['pending', 'paid', 'overdue', 'canceled'] as const).map((s) => (
          <Card key={s}>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground">
                {STATUS_LABEL[s]}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-2xl font-bold">{formatCurrency(totals[s].amount)}</p>
              <p className="text-xs text-muted-foreground">{totals[s].count} cobrança(s)</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Input
          type="search"
          placeholder="Buscar por descrição, cliente ou valor…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="sm:max-w-xs"
          aria-label="Buscar cobranças"
        />
        <Select value={statusFilter} onValueChange={setStatusFilter}>
          <SelectTrigger className="sm:w-44" aria-label="Filtrar por status">
            <SelectValue placeholder="Status" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Todos os status</SelectItem>
            <SelectItem value="pending">Pendentes</SelectItem>
            <SelectItem value="paid">Pagas</SelectItem>
            <SelectItem value="overdue">Vencidas</SelectItem>
            <SelectItem value="canceled">Canceladas</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <div className="rounded-lg border border-border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Descrição</TableHead>
              <TableHead>Cliente</TableHead>
              <TableHead>Valor</TableHead>
              <TableHead>Vencimento</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Ações</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading && (
              <TableRow>
                <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                  Carregando cobranças…
                </TableCell>
              </TableRow>
            )}
            {!loading && visible.length === 0 && (
              <TableRow>
                <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                  Nenhuma cobrança encontrada. Crie a primeira com “Nova cobrança”.
                </TableCell>
              </TableRow>
            )}
            {visible.map((inv) => (
              <TableRow key={inv.id}>
                <TableCell className="font-medium">{inv.description}</TableCell>
                <TableCell>{inv.expand?.client_id?.name || '—'}</TableCell>
                <TableCell>{formatCurrency(inv.amount)}</TableCell>
                <TableCell>{formatDate(inv.due_date)}</TableCell>
                <TableCell>
                  <Badge variant={statusVariant(inv.status)}>{STATUS_LABEL[inv.status]}</Badge>
                </TableCell>
                <TableCell className="text-right space-x-2">
                  {canManage && (inv.status === 'pending' || inv.status === 'overdue') && (
                    <>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyId === inv.id}
                        onClick={() => onPay(inv)}
                        aria-label={'Dar baixa na cobrança ' + inv.description}
                      >
                        {busyId === inv.id ? 'Registrando…' : 'Dar baixa'}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busyId === inv.id}
                        onClick={() => onCancel(inv)}
                        aria-label={'Cancelar cobrança ' + inv.description}
                      >
                        Cancelar
                      </Button>
                    </>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Nova cobrança</DialogTitle>
            <DialogDescription>
              Registra uma cobrança pendente na coleção invoices do seu tenant.
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-4 py-2">
            <div className="grid gap-2">
              <Label htmlFor="inv-desc">Descrição</Label>
              <Input
                id="inv-desc"
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                aria-invalid={Boolean(formErrors.description)}
              />
              {formErrors.description && (
                <p className="text-sm text-destructive">{formErrors.description}</p>
              )}
            </div>
            <div className="grid gap-2">
              <Label htmlFor="inv-amount">Valor (R$)</Label>
              <Input
                id="inv-amount"
                inputMode="decimal"
                value={form.amount}
                onChange={(e) => setForm({ ...form, amount: e.target.value })}
                aria-invalid={Boolean(formErrors.amount)}
              />
              {formErrors.amount && <p className="text-sm text-destructive">{formErrors.amount}</p>}
            </div>
            <div className="grid gap-2">
              <Label htmlFor="inv-client">Cliente (opcional)</Label>
              <Select
                value={form.client_id}
                onValueChange={(v) => setForm({ ...form, client_id: v })}
              >
                <SelectTrigger id="inv-client">
                  <SelectValue placeholder="Sem cliente vinculado" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">Sem cliente vinculado</SelectItem>
                  {clients.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      {c.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="inv-due">Vencimento (opcional)</Label>
              <Input
                id="inv-due"
                type="date"
                value={form.due_date}
                onChange={(e) => setForm({ ...form, due_date: e.target.value })}
                aria-invalid={Boolean(formErrors.due_date)}
              />
              {formErrors.due_date && (
                <p className="text-sm text-destructive">{formErrors.due_date}</p>
              )}
            </div>
            <div className="grid gap-2">
              <Label htmlFor="inv-notes">Observações (opcional)</Label>
              <Input
                id="inv-notes"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Cancelar
            </Button>
            <Button onClick={onCreate} disabled={saving}>
              {saving ? 'Salvando…' : 'Criar cobrança'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

export default Finance
