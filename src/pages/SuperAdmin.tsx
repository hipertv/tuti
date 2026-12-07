// Painel Superadmin: visão multiempresa real (hook /backend/v1/admin/tenants).
// Cadastro automático de empresa: cria o tenant e o usuário admin inicial —
// a senha (gerada no frontend ou informada) é exibida UMA única vez.
import { useCallback, useEffect, useState } from 'react'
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
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useToast } from '@/hooks/use-toast'
import { getErrorMessage } from '@/lib/pocketbase/errors'
import { formatDate, formatCurrency } from '@/lib/gestor/format'
import { listAllTenants, createTenantWithAdmin } from '@/lib/gestor/api'
import type { AdminTenantView } from '@/lib/gestor/types'

const SuperAdmin = () => {
  const { toast } = useToast()

  const [tenants, setTenants] = useState<AdminTenantView[]>([])
  const [loading, setLoading] = useState(true)
  const [createOpen, setCreateOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState({ name: '', admin_name: '', admin_email: '' })
  const [formErrors, setFormErrors] = useState<Record<string, string>>({})
  const [created, setCreated] = useState<{
    name: string
    admin_email: string
    password: string
  } | null>(null)

  const load = useCallback(async () => {
    try {
      setTenants(await listAllTenants())
    } catch (e) {
      toast({
        title: 'Erro ao carregar empresas',
        description: getErrorMessage(e),
        variant: 'destructive',
      })
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    load()
  }, [load])

  const validate = () => {
    const errs: Record<string, string> = {}
    if (!form.name.trim()) errs.name = 'Informe o nome da empresa'
    if (!form.admin_name.trim()) errs.admin_name = 'Informe o nome do responsável'
    if (!form.admin_email.trim() || !/^\S+@\S+\.\S+$/.test(form.admin_email.trim()))
      errs.admin_email = 'Informe um e-mail válido para o admin'
    setFormErrors(errs)
    return Object.keys(errs).length === 0
  }

  const onCreate = async () => {
    if (!validate()) return
    setSaving(true)
    try {
      const result = await createTenantWithAdmin({
        name: form.name.trim(),
        owner_name: form.admin_name.trim(),
        owner_email: form.admin_email.trim().toLowerCase(),
      })
      setCreated({
        name: result.name,
        admin_email: result.owner_email,
        password: result.password,
      })
      setCreateOpen(false)
      setForm({ name: '', admin_name: '', admin_email: '' })
      load()
    } catch (e) {
      toast({
        title: 'Erro ao criar empresa',
        description: getErrorMessage(e),
        variant: 'destructive',
      })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gold-gradient">Superadmin</h1>
          <p className="text-sm text-muted-foreground">
            Visão multiempresa — todas as empresas registradas no banco (coleção tenants).
          </p>
        </div>
        <Button onClick={() => setCreateOpen(true)} aria-label="Nova empresa">
          Nova empresa
        </Button>
      </div>

      <div className="rounded-lg border border-border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Empresa</TableHead>
              <TableHead>Responsável</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Usuários</TableHead>
              <TableHead>Clientes</TableHead>
              <TableHead>Pendente</TableHead>
              <TableHead>Criada em</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading && (
              <TableRow>
                <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                  Carregando empresas…
                </TableCell>
              </TableRow>
            )}
            {!loading && tenants.length === 0 && (
              <TableRow>
                <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                  Nenhuma empresa cadastrada. Crie a primeira com “Nova empresa”.
                </TableCell>
              </TableRow>
            )}
            {tenants.map((t) => (
              <TableRow key={t.id}>
                <TableCell className="font-medium">{t.name}</TableCell>
                <TableCell>
                  {t.owner_name || '—'}
                  <span className="block text-xs text-muted-foreground">{t.owner_email}</span>
                </TableCell>
                <TableCell>
                  <Badge variant={t.active ? 'default' : 'secondary'}>
                    {t.active ? 'Ativa' : 'Inativa'}
                  </Badge>
                </TableCell>
                <TableCell>{t.users}</TableCell>
                <TableCell>{t.clients}</TableCell>
                <TableCell>{formatCurrency(t.invoicesPending)}</TableCell>
                <TableCell>{formatDate(t.created)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium text-muted-foreground">
            Totais da visão multiempresa
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <div>
            <p className="text-xs text-muted-foreground">Empresas</p>
            <p className="text-xl font-bold">{tenants.length}</p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Usuários</p>
            <p className="text-xl font-bold">
              {tenants.reduce((acc, t) => acc + (t.users || 0), 0)}
            </p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Clientes</p>
            <p className="text-xl font-bold">
              {tenants.reduce((acc, t) => acc + (t.clients || 0), 0)}
            </p>
          </div>
        </CardContent>
      </Card>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Nova empresa</DialogTitle>
            <DialogDescription>
              Cria o tenant e um usuário admin inicial. A senha é gerada automaticamente e exibida
              uma única vez após a criação.
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-4 py-2">
            <div className="grid gap-2">
              <Label htmlFor="ten-name">Nome da empresa</Label>
              <Input
                id="ten-name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                autoComplete="off"
                aria-invalid={Boolean(formErrors.name)}
              />
              {formErrors.name && <p className="text-sm text-destructive">{formErrors.name}</p>}
            </div>
            <div className="grid gap-2">
              <Label htmlFor="ten-admin-name">Nome do responsável</Label>
              <Input
                id="ten-admin-name"
                value={form.admin_name}
                onChange={(e) => setForm({ ...form, admin_name: e.target.value })}
                autoComplete="off"
                aria-invalid={Boolean(formErrors.admin_name)}
              />
              {formErrors.admin_name && (
                <p className="text-sm text-destructive">{formErrors.admin_name}</p>
              )}
            </div>
            <div className="grid gap-2">
              <Label htmlFor="ten-admin-email">E-mail do admin</Label>
              <Input
                id="ten-admin-email"
                type="email"
                value={form.admin_email}
                onChange={(e) => setForm({ ...form, admin_email: e.target.value })}
                autoComplete="off"
                aria-invalid={Boolean(formErrors.admin_email)}
              />
              {formErrors.admin_email && (
                <p className="text-sm text-destructive">{formErrors.admin_email}</p>
              )}
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Cancelar
            </Button>
            <Button onClick={onCreate} disabled={saving}>
              {saving ? 'Criando…' : 'Criar empresa'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(created)} onOpenChange={(o) => !o && setCreated(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Empresa criada</DialogTitle>
            <DialogDescription>
              Guarde a senha do admin — ela não será exibida novamente.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2 text-sm">
            <p>
              Empresa: <span className="font-medium">{created?.name}</span>
            </p>
            <p>
              Admin: <span className="font-medium">{created?.admin_email}</span>
            </p>
            <p>
              Senha gerada:{' '}
              <code className="rounded bg-muted px-2 py-0.5 font-mono">{created?.password}</code>
            </p>
          </div>
          <DialogFooter>
            <Button onClick={() => setCreated(null)}>Entendi</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

export default SuperAdmin
