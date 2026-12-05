import { useState, useEffect, useMemo } from 'react'
import { getPayments, getExpenses, createExpense, deleteExpense } from '@/services/billing'
import type { Payment, Expense } from '@/types/iptv'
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
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog'
import { Badge } from '@/components/ui/badge'
import { toast } from 'sonner'
import { cn } from '@/lib/utils'
import {
  DollarSign,
  TrendingUp,
  TrendingDown,
  Percent,
  PlusCircle,
  Trash2,
  RefreshCw,
  Loader2,
  Calendar,
  ArrowUpRight,
  ArrowDownRight,
} from 'lucide-react'

export default function Financeiro() {
  const [payments, setPayments] = useState<Payment[]>([])
  const [expenses, setExpenses] = useState<Expense[]>([])
  const [loading, setLoading] = useState(true)

  // Modal nova despesa
  const [expenseModalOpen, setExpenseModalOpen] = useState(false)
  const [supplier, setSupplier] = useState('')
  const [category, setCategory] = useState('Servidor')
  const [amount, setAmount] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [recurrence, setRecurrence] = useState<'NONE' | 'MONTHLY' | 'ANNUAL'>('MONTHLY')
  const [notes, setNotes] = useState('')
  const [savingExpense, setSavingExpense] = useState(false)

  useEffect(() => {
    document.title = 'Financeiro & Resultado | Gestor SaaS IPTV'
    loadData()
  }, [])

  async function loadData() {
    setLoading(true)
    try {
      const [p, e] = await Promise.all([getPayments(), getExpenses()])
      setPayments(p)
      setExpenses(e)
    } catch (err: any) {
      toast.error('Erro ao carregar dados financeiros: ' + (err?.message || 'Falha'))
    } finally {
      setLoading(false)
    }
  }

  // Totais
  const totalReceived = useMemo(() => {
    return payments.reduce((acc, p) => acc + (p.amount || 0), 0)
  }, [payments])

  const totalFees = useMemo(() => {
    return payments.reduce((acc, p) => acc + (p.fee || 0), 0)
  }, [payments])

  const totalExpenses = useMemo(() => {
    return expenses.reduce((acc, e) => acc + (e.amount || 0), 0)
  }, [expenses])

  const netProfit = useMemo(() => {
    return totalReceived - totalFees - totalExpenses
  }, [totalReceived, totalFees, totalExpenses])

  async function handleCreateExpense(e: React.FormEvent) {
    e.preventDefault()
    if (!supplier || !amount || !dueDate) {
      toast.error('Preencha os campos obrigatórios.')
      return
    }

    setSavingExpense(true)
    try {
      await createExpense({
        supplier,
        category,
        amount: parseFloat(amount) || 0,
        due_date: dueDate,
        recurrence,
        notes,
        status: 'PAID',
      })
      toast.success('Despesa cadastrada!')
      setExpenseModalOpen(false)
      setSupplier('')
      setAmount('')
      loadData()
    } catch (err: any) {
      toast.error('Erro ao salvar despesa: ' + (err?.message || 'Falha'))
    } finally {
      setSavingExpense(false)
    }
  }

  async function handleDeleteExpense(id: string) {
    if (!confirm('Deseja realmente excluir esta despesa?')) return
    try {
      await deleteExpense(id)
      toast.success('Despesa removida.')
      loadData()
    } catch (err: any) {
      toast.error('Erro ao excluir: ' + err?.message)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Painel Financeiro & DRE
          </h1>
          <p className="text-sm text-muted-foreground">
            Acompanhe recebimentos Pix, deduções de taxas do gateway, despesas de servidores e o
            lucro líquido da operação.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            onClick={loadData}
            variant="outline"
            size="sm"
            className="gap-2 rounded-xl font-semibold transition-all hover:border-orange-500/50 hover:text-orange-300"
          >
            <RefreshCw className={`size-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Atualizar
          </Button>
          <Button
            onClick={() => setExpenseModalOpen(true)}
            size="sm"
            className="btn-bold gap-2 rounded-xl"
          >
            <PlusCircle className="size-4" aria-hidden="true" />
            Lançar Despesa
          </Button>
        </div>
      </div>

      {/* Cards de Indicadores — cores chapadas Bold Colors */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="stagger-in rounded-2xl border-border/70 bg-card transition-colors hover:border-primary/30">
          <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-xs font-bold uppercase tracking-wider text-white/85">
              Total Recebido
            </CardTitle>
            <div className="flex size-9 items-center justify-center rounded-xl bg-white/20 ring-1 ring-white/25">
              <TrendingUp className="size-4" aria-hidden="true" />
            </div>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="text-2xl font-extrabold tabular-nums">
              R$ {totalReceived.toFixed(2)}
            </div>
            <p className="text-[11px] font-medium text-white/80 mt-1">
              {payments.length} pagamento(s) Pix confirmados
            </p>
          </CardContent>
        </Card>

        <Card
          className="stagger-in rounded-2xl border-border/70 bg-card transition-colors hover:border-primary/30"
          style={{ animationDelay: '60ms' }}
        >
          <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-xs font-bold uppercase tracking-wider text-white/85">
              Taxas Mercado Pago (0.99%)
            </CardTitle>
            <div className="flex size-9 items-center justify-center rounded-xl bg-white/20 ring-1 ring-white/25">
              <Percent className="size-4" aria-hidden="true" />
            </div>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="text-2xl font-extrabold tabular-nums">R$ {totalFees.toFixed(2)}</div>
            <p className="text-[11px] font-medium text-white/80 mt-1">Descontos de intermediação</p>
          </CardContent>
        </Card>

        <Card
          className="stagger-in rounded-2xl border-border/70 bg-card transition-colors hover:border-primary/30"
          style={{ animationDelay: '120ms' }}
        >
          <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-xs font-bold uppercase tracking-wider text-white/85">
              Despesas Operacionais
            </CardTitle>
            <div className="flex size-9 items-center justify-center rounded-xl bg-white/20 ring-1 ring-white/25">
              <TrendingDown className="size-4" aria-hidden="true" />
            </div>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="text-2xl font-extrabold tabular-nums">
              R$ {totalExpenses.toFixed(2)}
            </div>
            <p className="text-[11px] font-medium text-white/80 mt-1">
              {expenses.length} despesa(s) cadastradas
            </p>
          </CardContent>
        </Card>

        <Card
          className={cn(
            'stagger-in rounded-2xl border-border/70 bg-card transition-colors hover:border-primary/30',
          )}
          style={{ animationDelay: '180ms' }}
        >
          <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between space-y-0">
            <CardTitle className="text-xs font-bold uppercase tracking-wider text-white/85">
              Resultado Líquido
            </CardTitle>
            <div className="flex size-9 items-center justify-center rounded-xl bg-white/20 ring-1 ring-white/25">
              <DollarSign className="size-4" aria-hidden="true" />
            </div>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="text-2xl font-extrabold tabular-nums">R$ {netProfit.toFixed(2)}</div>
            <p className="text-[11px] font-medium text-white/80 mt-1">
              Lucro líquido após taxas e custos
            </p>
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* ENTRADAS / RECEBIMENTOS */}
        <Card className="card-hover stagger-in">
          <CardHeader className="px-6 py-4 border-b">
            <CardTitle className="text-base font-semibold flex items-center gap-2">
              <ArrowUpRight className="size-4 text-lime-400" aria-hidden="true" />
              Recebimentos Confirmados (Pix)
            </CardTitle>
            <CardDescription className="text-xs">
              Histórico de pagamentos baixados e taxas retidas.
            </CardDescription>
          </CardHeader>

          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                <TableCaption className="py-2 text-xs">
                  Entradas confirmadas via Mercado Pago.
                </TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">Pagador</TableHead>
                    <TableHead scope="col">Data</TableHead>
                    <TableHead scope="col">Valor Bruto</TableHead>
                    <TableHead scope="col">Líquido</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {loading ? (
                    <TableRow>
                      <TableCell colSpan={4} className="text-center py-8 text-muted-foreground">
                        <Loader2
                          className="size-5 animate-spin mx-auto text-lime-400"
                          aria-hidden="true"
                        />
                      </TableCell>
                    </TableRow>
                  ) : payments.length === 0 ? (
                    <TableRow>
                      <TableCell
                        colSpan={4}
                        className="text-center py-8 text-muted-foreground text-xs"
                      >
                        Nenhum pagamento registrado ainda.
                      </TableCell>
                    </TableRow>
                  ) : (
                    payments.map((p) => (
                      <TableRow key={p.id} className="transition-colors hover:bg-muted/50">
                        <TableCell className="font-medium text-xs">
                          {p.payer_name || 'Cliente'}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                          {p.confirmed_at
                            ? new Date(p.confirmed_at).toLocaleDateString('pt-BR')
                            : 'N/A'}
                        </TableCell>
                        <TableCell className="text-xs font-semibold text-lime-400">
                          R$ {p.amount.toFixed(2)}
                        </TableCell>
                        <TableCell className="text-xs font-medium text-foreground">
                          R$ {p.net_amount ? p.net_amount.toFixed(2) : p.amount.toFixed(2)}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>

        {/* SAÍDAS / DESPESAS */}
        <Card className="card-hover stagger-in" style={{ animationDelay: '120ms' }}>
          <CardHeader className="px-6 py-4 border-b flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base font-semibold flex items-center gap-2">
                <ArrowDownRight className="size-4 text-rose-400" aria-hidden="true" />
                Despesas Operacionais
              </CardTitle>
              <CardDescription className="text-xs">
                Servidores, infraestrutura, domínios e fornecedores.
              </CardDescription>
            </div>
            <Button
              size="sm"
              variant="outline"
              className="h-8 gap-1 text-xs"
              onClick={() => setExpenseModalOpen(true)}
            >
              <PlusCircle className="size-3.5" aria-hidden="true" />
              Adicionar
            </Button>
          </CardHeader>

          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <Table>
                <TableCaption className="py-2 text-xs">
                  Lista de custos operacionais da infraestrutura.
                </TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">Fornecedor / Categoria</TableHead>
                    <TableHead scope="col">Vencimento</TableHead>
                    <TableHead scope="col">Valor</TableHead>
                    <TableHead scope="col" className="text-right">
                      Ação
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {loading ? (
                    <TableRow>
                      <TableCell colSpan={4} className="text-center py-8 text-muted-foreground">
                        <Loader2
                          className="size-5 animate-spin mx-auto text-rose-400"
                          aria-hidden="true"
                        />
                      </TableCell>
                    </TableRow>
                  ) : expenses.length === 0 ? (
                    <TableRow>
                      <TableCell
                        colSpan={4}
                        className="text-center py-8 text-muted-foreground text-xs"
                      >
                        Nenhuma despesa cadastrada.
                      </TableCell>
                    </TableRow>
                  ) : (
                    expenses.map((e) => (
                      <TableRow key={e.id} className="transition-colors hover:bg-muted/50">
                        <TableCell>
                          <div className="flex flex-col text-xs">
                            <span className="font-semibold text-foreground">{e.supplier}</span>
                            <span className="text-muted-foreground">
                              {e.category} ({e.recurrence === 'MONTHLY' ? 'Mensal' : 'Único'})
                            </span>
                          </div>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                          {e.due_date}
                        </TableCell>
                        <TableCell className="text-xs font-semibold text-rose-400">
                          - R$ {e.amount.toFixed(2)}
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            variant="ghost"
                            size="icon"
                            className="size-8 text-muted-foreground hover:text-destructive"
                            onClick={() => handleDeleteExpense(e.id)}
                            aria-label={`Excluir despesa de ${e.supplier}`}
                          >
                            <Trash2 className="size-4" aria-hidden="true" />
                          </Button>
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

      {/* MODAL LANÇAR DESPESA */}
      <Dialog open={expenseModalOpen} onOpenChange={setExpenseModalOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <DollarSign className="size-5 text-fuchsia-400" aria-hidden="true" />
              Lançar Despesa Operacional
            </DialogTitle>
            <DialogDescription>
              Cadastre custos com VPS, servidores de stream, CDN ou licenças.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleCreateExpense} className="space-y-4 py-2">
            <div className="space-y-2">
              <Label htmlFor="supplier" className="text-xs">
                Fornecedor / Serviço
              </Label>
              <Input
                id="supplier"
                placeholder="ex: Hetzner, Servidor Alpha, Cloudflare"
                required
                value={supplier}
                onChange={(e) => setSupplier(e.target.value)}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-2">
                <Label htmlFor="category" className="text-xs">
                  Categoria
                </Label>
                <Input
                  id="category"
                  placeholder="Servidor, Painel, Domínio"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="amount" className="text-xs">
                  Valor (R$)
                </Label>
                <Input
                  id="amount"
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  placeholder="150.00"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-2">
                <Label htmlFor="expense-due" className="text-xs">
                  Data de Vencimento
                </Label>
                <Input
                  id="expense-due"
                  type="date"
                  required
                  value={dueDate}
                  onChange={(e) => setDueDate(e.target.value)}
                />
              </div>

              <div className="space-y-2">
                <Label className="text-xs">Recorrência</Label>
                <Select value={recurrence} onValueChange={(val: any) => setRecurrence(val)}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="MONTHLY">Mensal</SelectItem>
                    <SelectItem value="ANNUAL">Anual</SelectItem>
                    <SelectItem value="NONE">Pontual (Única)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="space-y-2">
              <Label htmlFor="notes" className="text-xs">
                Observações (Opcional)
              </Label>
              <Input
                id="notes"
                placeholder="Detalhes adicionais..."
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>

            <DialogFooter className="pt-2">
              <Button type="button" variant="outline" onClick={() => setExpenseModalOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={savingExpense} className="btn-bold rounded-xl">
                {savingExpense ? 'Salvando…' : 'Salvar Despesa'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
