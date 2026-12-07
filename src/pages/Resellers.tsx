// CRUD de Revendedores: lista, criar, editar, excluir, créditos reais.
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
import { createUser, listUsers, updateUser } from '@/lib/gestor/api'
import { useSession } from '@/lib/gestor/session'
import type { NewUser, Role, User } from '@/lib/gestor/types'
import { Pencil, Plus, Search, Trash2, Wallet } from 'lucide-react'

const emptyForm: { name: string; email: string; password: string; role: Role; credits: number } = {
  name: '',
  email: '',
  password: '',
  role: 'reseller',
  credits: 0,
}

const Resellers = () => {
  const { user } = useSession()
  const { toast } = useToast()
  const [rows, setRows] = useState<User[]>([])
  const [query, setQuery] = useState('')
  const [roleFilter, setRoleFilter] = useState('reseller')
  const [loading, setLoading] = useState(true)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<User | null>(null)
  const [form, setForm] = useState(emptyForm)
  const [busy, setBusy] = useState(false)
  const [deleting, setDeleting] = useState<User | null>(null)

  const load = async () => {
    setLoading(true)
    try {
      setRows(await listUsers())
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
        if (roleFilter === 'reseller' && r.role !== 'reseller') return false
        if (roleFilter === 'support' && r.role !== 'support') return false
        if (roleFilter === 'admin' && r.role !== 'admin' && r.role !== 'superadmin') return false
        const q = query.trim().toLowerCase()
        return !q || r.name.toLowerCase().includes(q) || r.email.toLowerCase().includes(q)
      }),
    [rows, query, roleFilter],
  )

  const openCreate = () => {
    setEditing(null)
    setForm({
      ...emptyForm,
      role: (roleFilter === 'all' ? 'reseller' : roleFilter) as Role,
    })
    setDialogOpen(true)
  }

  const openEdit = (u: User) => {
    setEditing(u)
    setForm({ name: u.name, email: u.email, password: '', role: u.role, credits: u.credits || 0 })
    setDialogOpen(true)
  }

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      if (editing) {
        const payload: Partial<NewUser> = {
          name: form.name,
          role: form.role,
          credits: Number(form.credits) || 0,
        }
        if (form.password) payload.password = form.password
        await updateUser(editing.id, payload)
      } else {
        await createUser({
          name: form.name,
          email: form.email,
          password: form.password,
          passwordConfirm: form.password,
          role: form.role,
          credits: Number(form.credits) || 0,
          tenant_id: user?.tenant_id || '',
        })
      }
      toast({ title: editing ? 'Usuário atualizado' : 'Usuário criado' })
      setDialogOpen(false)
      await load()
    } catch (err) {
      toast({ title: 'Erro ao salvar', description: getErrorMessage(err), variant: 'destructive' })
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (!deleting) return
    setBusy(true)
    try {
      await pbDelete(deleting.id)
      toast({ title: 'Usuário excluído' })
      setDeleting(null)
      await load()
    } catch (err) {
      toast({ title: 'Erro ao excluir', description: getErrorMessage(err), variant: 'destructive' })
    } finally {
      setBusy(false)
    }
  }

  const pbDelete = async (id: string) => {
    const pb = (await import('@/lib/pocketbase/client')).default
    await pb.collection('users').delete(id)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-2xl font-bold">Revendedores & equipe</h2>
        <Button
          onClick={openCreate}
          disabled={!user?.role || (user.role !== 'admin' && user.role !== 'superadmin')}
        >
          <Plus className="h-4 w-4 mr-2" aria-hidden /> Novo revendedor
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
            placeholder="Buscar por nome ou e-mail…"
            aria-label="Buscar revendedores"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <Select value={roleFilter} onValueChange={setRoleFilter}>
          <SelectTrigger className="w-48" aria-label="Filtrar por papel">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="reseller">Revendedores</SelectItem>
            <SelectItem value="support">Atendentes</SelectItem>
            <SelectItem value="admin">Administradores</SelectItem>
            <SelectItem value="all">Todos os papéis</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Nome</TableHead>
                <TableHead>E-mail</TableHead>
                <TableHead>Papel</TableHead>
                <TableHead>Créditos</TableHead>
                <TableHead>Criado em</TableHead>
                <TableHead className="text-right">Ações</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                    Carregando…
                  </TableCell>
                </TableRow>
              )}
              {!loading && filtered.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                    Nenhum registro.
                  </TableCell>
                </TableRow>
              )}
              {filtered.map((u) => (
                <TableRow key={u.id} className="motion-safe:animate-fade-in">
                  <TableCell className="font-medium">{u.name}</TableCell>
                  <TableCell>{u.email}</TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        u.role === 'admin' || u.role === 'superadmin' ? 'default' : 'outline'
                      }
                    >
                      {u.role}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <span className="inline-flex items-center gap-1 tabular-nums">
                      <Wallet className="h-3.5 w-3.5 text-primary" aria-hidden />
                      {u.credits ?? 0}
                    </span>
                  </TableCell>
                  <TableCell>{u.email}</TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-1">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => openEdit(u)}
                        aria-label={`Editar ${u.name}`}
                      >
                        <Pencil className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() => setDeleting(u)}
                        aria-label={`Excluir ${u.name}`}
                        disabled={u.id === user?.id}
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

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing ? 'Editar usuário' : 'Novo revendedor/atendente'}</DialogTitle>
            <DialogDescription>
              O usuário é criado na sua empresa (tenant) com o papel e os créditos informados.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={save} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="u-name">Nome</Label>
              <Input
                id="u-name"
                required
                autoComplete="name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="u-email">E-mail</Label>
              <Input
                id="u-email"
                type="email"
                required
                autoComplete="off"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                disabled={!!editing}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="u-password">{editing ? 'Nova senha (opcional)' : 'Senha'}</Label>
              <Input
                id="u-password"
                type="password"
                autoComplete="new-password"
                required={!editing}
                minLength={8}
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="u-role">Papel</Label>
              <Select
                value={form.role}
                onValueChange={(v) => setForm({ ...form, role: v as Role })}
              >
                <SelectTrigger id="u-role">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="reseller">Revendedor</SelectItem>
                  <SelectItem value="support">Atendente</SelectItem>
                  <SelectItem value="admin">Administrador</SelectItem>
                  <SelectItem value="superadmin" disabled>
                    Superadmin (sistema)
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="u-credits">Créditos</Label>
              <Input
                id="u-credits"
                type="number"
                min={0}
                inputMode="numeric"
                value={form.credits}
                onChange={(e) => setForm({ ...form, credits: Number(e.target.value) })}
              />
            </div>
            <DialogFooter>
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

      <Dialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Excluir usuário</DialogTitle>
            <DialogDescription>
              Excluir definitivamente “{deleting?.name}”? Não pode ser desfeito.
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
    </div>
  )
}

export default Resellers
