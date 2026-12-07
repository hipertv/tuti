// CRUD de Clientes: lista com busca/filtro, criar, editar, excluir, renovar.
import { useEffect, useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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
import { getErrorMessage } from '@/lib/pocketbase/errors'
import {
  applyRenewal,
  createClient,
  deleteClient,
  listClients,
  listPlans,
  listServers,
  updateClient,
} from '@/lib/gestor/api'
import { useSession } from '@/lib/gestor/session'
import { daysUntil, formatDate, useCountdown } from '@/lib/gestor/format'
import type { Client, NewClient, Plan, Server } from '@/lib/gestor/types'
import { Pencil, Plus, Search, Timer, Trash2 } from 'lucide-react'

const emptyForm = {
  name: '',
  username: '',
  password: '',
  whatsapp: '',
  email: '',
  price: 0,
  max_connections: 1,
  status: 'active',
  server_id: '',
  plan_id: '',
  expires_at: '',
  notes: '',
}

function ClientCountdown({ expiresAt }: { expiresAt?: string | null }) {
  const cd = useCountdown(expiresAt)
  if (!cd) return <span className="text-muted-foreground">sem vencimento</span>
  const label = `${cd.days}d ${String(cd.hours).padStart(2, '0')}:${String(cd.minutes).padStart(2, '0')}:${String(cd.seconds).padStart(2, '0')}`
  return (
    <span
      className={
        'inline-flex items-center gap-1 tabular-nums ' +
        (cd.expired ? 'text-destructive' : 'text-primary')
      }
    >
      <Timer className="h-3.5 w-3.5" aria-hidden />
      {cd.expired ? 'vencido há ' + label : label}
    </span>
  )
}

const Clients = () => {
  const { user } = useSession()
  const { toast } = useToast()
  const [rows, setRows] = useState<Client[]>([])
  const [plans, setPlans] = useState<Plan[]>([])
  const [servers, setServers] = useState<Server[]>([])
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [loading, setLoading] = useState(true)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<Client | null>(null)
  const [form, setForm] = useState(emptyForm)
  const [busy, setBusy] = useState(false)
  const [deleting, setDeleting] = useState<Client | null>(null)
  const [renewTarget, setRenewTarget] = useState<Client | null>(null)
  const [renewPlanId, setRenewPlanId] = useState('')

  const load = async () => {
    setLoading(true)
    try {
      const [c, p, s] = await Promise.all([listClients(), listPlans(), listServers()])
      setRows(c)
      setPlans(p)
      setServers(s)
    } catch (err) {
      toast({
        title: 'Erro ao carregar',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const filtered = useMemo(
    () =>
      rows.filter((r) => {
        const q = query.trim().toLowerCase()
        const matchQ =
          !q ||
          r.name.toLowerCase().includes(q) ||
          r.username.toLowerCase().includes(q) ||
          (r.whatsapp || '').includes(q)
        const matchS = statusFilter === 'all' || r.status === statusFilter
        return matchQ && matchS
      }),
    [rows, query, statusFilter],
  )

  const openCreate = () => {
    setEditing(null)
    setForm({ ...emptyForm, plan_id: plans[0]?.id || '', server_id: servers[0]?.id || '' })
    setDialogOpen(true)
  }

  const openEdit = (c: Client) => {
    setEditing(c)
    setForm({
      name: c.name,
      username: c.username,
      password: '',
      whatsapp: c.whatsapp || '',
      email: c.email || '',
      price: c.price || 0,
      max_connections: c.max_connections || 1,
      status: c.status || 'active',
      server_id: c.server_id || '',
      plan_id: c.plan_id || '',
      expires_at: c.expires_at ? c.expires_at.slice(0, 10) : '',
      notes: c.notes || '',
    })
    setDialogOpen(true)
  }

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      const payload: NewClient = {
        is_trial: form.status === 'trial',
        name: form.name,
        username: form.username,
        whatsapp: form.whatsapp,
        email: form.email,
        price: Number(form.price) || 0,
        max_connections: Number(form.max_connections) || 1,
        status: form.status as Client['status'],
        server_id: form.server_id || null,
        plan_id: form.plan_id || null,
        expires_at: form.expires_at || null,
        notes: form.notes,
      }
      if (editing) {
        if (form.password) payload.password = form.password
        await updateClient(editing.id, payload)
      } else {
        payload.password = form.password
        payload.tenant_id = user?.tenant_id || ''
        payload.owner_id = user?.id || ''
        await createClient(payload)
      }
      toast({ title: editing ? 'Cliente atualizado' : 'Cliente criado' })
      setDialogOpen(false)
      await load()
    } catch (err) {
      toast({
        title: 'Erro ao salvar cliente',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (!deleting) return
    setBusy(true)
    try {
      await deleteClient(deleting.id)
      toast({ title: 'Cliente excluído' })
      setDeleting(null)
      await load()
    } catch (err) {
      toast({ title: 'Erro ao excluir', description: getErrorMessage(err), variant: 'destructive' })
    } finally {
      setBusy(false)
    }
  }

  const renew = async () => {
    if (!renewTarget || !renewPlanId) return
    setBusy(true)
    try {
      const res = await applyRenewal(renewTarget.id, renewPlanId)
      if (res.success && res.data) {
        toast({
          title: 'Renovação aplicada',
          description: `+${res.data.daysAdded} dias · válida até ${formatDate(res.data.validUntil)} · ${res.data.creditsSpent} créditos`,
        })
        setRenewTarget(null)
        await load()
      } else {
        toast({
          title: 'Renovação não aplicada',
          description: res.message || 'Erro',
          variant: 'destructive',
        })
      }
    } catch (err) {
      toast({
        title: 'Erro na renovação',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-2xl font-bold">Clientes</h2>
        <Button onClick={openCreate} disabled={!user?.role || user.role === 'support'}>
          <Plus className="h-4 w-4 mr-2" aria-hidden /> Novo cliente
        </Button>
      </div>

      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-56">
          <Search
            className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground"
            aria-hidden
          />
          <Input
            className="pl-9"
            placeholder="Buscar por nome, usuário ou WhatsApp…"
            aria-label="Buscar clientes"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <Select value={statusFilter} onValueChange={setStatusFilter}>
          <SelectTrigger className="w-44" aria-label="Filtrar por status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Todos os status</SelectItem>
            <SelectItem value="active">Ativos</SelectItem>
            <SelectItem value="expired">Vencidos</SelectItem>
            <SelectItem value="suspended">Suspensos</SelectItem>
            <SelectItem value="trial">Teste</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Nome</TableHead>
                <TableHead>Usuário</TableHead>
                <TableHead>Plano / Servidor</TableHead>
                <TableHead>Vencimento</TableHead>
                <TableHead>Contagem</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Ações</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading && (
                <TableRow>
                  <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                    Carregando…
                  </TableCell>
                </TableRow>
              )}
              {!loading && filtered.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                    Nenhum cliente encontrado.
                  </TableCell>
                </TableRow>
              )}
              {filtered.map((c) => (
                <TableRow key={c.id} className="motion-safe:animate-fade-in">
                  <TableCell className="font-medium">{c.name}</TableCell>
                  <TableCell>{c.username}</TableCell>
                  <TableCell>
                    {c.expand?.plan_id?.name || '—'} · {c.expand?.server_id?.name || '—'}
                  </TableCell>
                  <TableCell>{formatDate(c.expires_at)}</TableCell>
                  <TableCell>
                    <ClientCountdown expiresAt={c.expires_at} />
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        c.status === 'active'
                          ? 'default'
                          : c.status === 'expired'
                            ? 'destructive'
                            : 'outline'
                      }
                    >
                      {c.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-1">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setRenewTarget(c)
                          setRenewPlanId(c.plan_id || '')
                        }}
                        aria-label={`Renovar ${c.name}`}
                      >
                        <Timer className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => openEdit(c)}
                        aria-label={`Editar ${c.name}`}
                      >
                        <Pencil className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() => setDeleting(c)}
                        aria-label={`Excluir ${c.name}`}
                      >
                        <Trash2 className="h-4 w-4" aria-hidden />
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Dialog criar/editar */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-h-dvh overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{editing ? 'Editar cliente' : 'Novo cliente'}</DialogTitle>
            <DialogDescription>Dados gravados direto no banco da sua empresa.</DialogDescription>
          </DialogHeader>
          <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="c-name">Nome</Label>
              <Input
                id="c-name"
                required
                autoComplete="off"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-username">Usuário</Label>
              <Input
                id="c-username"
                required
                autoComplete="off"
                value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-password">{editing ? 'Nova senha (opcional)' : 'Senha'}</Label>
              <Input
                id="c-password"
                type="password"
                autoComplete="new-password"
                required={!editing}
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-whatsapp">WhatsApp</Label>
              <Input
                id="c-whatsapp"
                type="tel"
                autoComplete="tel"
                value={form.whatsapp}
                onChange={(e) => setForm({ ...form, whatsapp: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-email">E-mail</Label>
              <Input
                id="c-email"
                type="email"
                autoComplete="off"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-price">Preço mensal (R$)</Label>
              <Input
                id="c-price"
                type="number"
                min={0}
                step="0.01"
                inputMode="decimal"
                value={form.price}
                onChange={(e) => setForm({ ...form, price: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-server">Servidor</Label>
              <Select
                value={form.server_id || undefined}
                onValueChange={(v) => setForm({ ...form, server_id: v })}
              >
                <SelectTrigger id="c-server">
                  <SelectValue placeholder="Selecione" />
                </SelectTrigger>
                <SelectContent>
                  {servers.map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-plan">Plano</Label>
              <Select
                value={form.plan_id || undefined}
                onValueChange={(v) => setForm({ ...form, plan_id: v })}
              >
                <SelectTrigger id="c-plan">
                  <SelectValue placeholder="Selecione" />
                </SelectTrigger>
                <SelectContent>
                  {plans.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-status">Status</Label>
              <Select value={form.status} onValueChange={(v) => setForm({ ...form, status: v })}>
                <SelectTrigger id="c-status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="active">Ativo</SelectItem>
                  <SelectItem value="expired">Vencido</SelectItem>
                  <SelectItem value="suspended">Suspenso</SelectItem>
                  <SelectItem value="trial">Teste</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="c-expires">Vencimento</Label>
              <Input
                id="c-expires"
                type="date"
                value={form.expires_at}
                onChange={(e) => setForm({ ...form, expires_at: e.target.value })}
              />
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="c-notes">Observações</Label>
              <Input
                id="c-notes"
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
              />
            </div>
            <DialogFooter className="sm:col-span-2">
              <Button type="button" variant="ghost" onClick={() => setDialogOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={busy}>
                {busy ? 'Salvando…' : 'Salvar'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Dialog excluir */}
      <Dialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Excluir cliente</DialogTitle>
            <DialogDescription>
              Excluir definitivamente “{deleting?.name}”? Esta ação não pode ser desfeita.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleting(null)}>
              Cancelar
            </Button>
            <Button variant="destructive" onClick={remove} disabled={busy}>
              {busy ? 'Excluindo…' : 'Excluir'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Dialog renovação */}
      <Dialog open={!!renewTarget} onOpenChange={(o) => !o && setRenewTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Renovar {renewTarget?.name}</DialogTitle>
            <DialogDescription>
              Vence em {formatDate(renewTarget?.expires_at)} (
              {daysUntil(renewTarget?.expires_at) ?? '—'} dias). A renovação debita créditos reais
              do revendedor e estende a validade.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <Label htmlFor="renew-plan">Plano de renovação</Label>
            <Select value={renewPlanId || undefined} onValueChange={setRenewPlanId}>
              <SelectTrigger id="renew-plan">
                <SelectValue placeholder="Selecione o plano" />
              </SelectTrigger>
              <SelectContent>
                {plans.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.name} · {p.duration_days}d
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRenewTarget(null)}>
              Cancelar
            </Button>
            <Button onClick={renew} disabled={busy || !renewPlanId}>
              {busy ? 'Aplicando…' : 'Aplicar renovação'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

export default Clients
