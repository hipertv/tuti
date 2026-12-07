// Planos e pacotes de crédito: CRUD real nas coleções plans / credit_packages.
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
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
  createPackage,
  createPlan,
  deletePackage,
  deletePlan,
  listPackages,
  listPlans,
  listServers,
  updatePackage,
  updatePlan,
} from '@/lib/gestor/api'
import { useSession } from '@/lib/gestor/session'
import { formatCurrency } from '@/lib/gestor/format'
import type { CreditPackage, NewPlan, Plan, Server } from '@/lib/gestor/types'
import { Package, Pencil, Plus, Trash2 } from 'lucide-react'

const emptyPlan = {
  name: '',
  price: 0,
  duration_days: 30,
  max_connections: 1,
  server_id: '',
  display_order: 0,
}
const emptyPackage = { name: '', credits: 0, price: 0, display_order: 0 }

const Plans = () => {
  const { user } = useSession()
  const { toast } = useToast()
  const [plans, setPlans] = useState<Plan[]>([])
  const [packages, setPackages] = useState<CreditPackage[]>([])
  const [servers, setServers] = useState<Server[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [planDialog, setPlanDialog] = useState(false)
  const [pkgDialog, setPkgDialog] = useState(false)
  const [editingPlan, setEditingPlan] = useState<Plan | null>(null)
  const [editingPkg, setEditingPkg] = useState<CreditPackage | null>(null)
  const [planForm, setPlanForm] = useState(emptyPlan)
  const [pkgForm, setPkgForm] = useState(emptyPackage)
  const [planDelete, setPlanDelete] = useState<Plan | null>(null)
  const [pkgDelete, setPkgDelete] = useState<CreditPackage | null>(null)

  const load = async () => {
    setLoading(true)
    try {
      const [p, k, s] = await Promise.all([listPlans(), listPackages(), listServers()])
      setPlans(p)
      setPackages(k)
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

  const savePlan = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      const payload: NewPlan = {
        name: planForm.name,
        price: Number(planForm.price) || 0,
        duration_days: Number(planForm.duration_days) || 30,
        connections: String(Math.max(1, Math.min(5, Number(planForm.max_connections) || 1))),
        server_id: planForm.server_id || null,
        display_order: Number(planForm.display_order) || 0,
        active: true,
      }
      if (editingPlan) {
        await updatePlan(editingPlan.id, payload)
      } else {
        await createPlan({ ...payload, tenant_id: user?.tenant_id || '' })
      }
      toast({ title: editingPlan ? 'Plano atualizado' : 'Plano criado' })
      setPlanDialog(false)
      await load()
    } catch (err) {
      toast({
        title: 'Erro ao salvar plano',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setBusy(false)
    }
  }

  const savePackage = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      if (editingPkg) {
        await updatePackage(editingPkg.id, {
          name: pkgForm.name,
          credits: Number(pkgForm.credits) || 0,
          price: Number(pkgForm.price) || 0,
          display_order: Number(pkgForm.display_order) || 0,
        })
      } else {
        await createPackage({
          name: pkgForm.name,
          credits: Number(pkgForm.credits) || 0,
          price: Number(pkgForm.price) || 0,
          display_order: Number(pkgForm.display_order) || 0,
          active: true,
          tenant_id: user?.tenant_id || '',
        })
      }
      toast({ title: editingPkg ? 'Pacote atualizado' : 'Pacote criado' })
      setPkgDialog(false)
      await load()
    } catch (err) {
      toast({
        title: 'Erro ao salvar pacote',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setBusy(false)
    }
  }

  const removePlan = async () => {
    if (!planDelete) return
    setBusy(true)
    try {
      await deletePlan(planDelete.id)
      toast({ title: 'Plano excluído' })
      setPlanDelete(null)
      await load()
    } catch (err) {
      toast({
        title: 'Erro ao excluir plano',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setBusy(false)
    }
  }

  const removePackage = async () => {
    if (!pkgDelete) return
    setBusy(true)
    try {
      await deletePackage(pkgDelete.id)
      toast({ title: 'Pacote excluído' })
      setPkgDelete(null)
      await load()
    } catch (err) {
      toast({
        title: 'Erro ao excluir pacote',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setBusy(false)
    }
  }

  const openPlan = (p?: Plan) => {
    setEditingPlan(p || null)
    setPlanForm(
      p
        ? {
            name: p.name,
            price: p.price,
            duration_days: p.duration_days,
            max_connections: Number(p.connections) || 1,
            server_id: p.server_id || '',
            display_order: p.display_order || 0,
          }
        : emptyPlan,
    )
    setPlanDialog(true)
  }

  const openPackage = (k?: CreditPackage) => {
    setEditingPkg(k || null)
    setPkgForm(
      k
        ? { name: k.name, credits: k.credits, price: k.price, display_order: k.display_order || 0 }
        : emptyPackage,
    )
    setPkgDialog(true)
  }

  return (
    <div className="space-y-6">
      <section aria-labelledby="plans-title" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="plans-title" className="text-2xl font-bold">
            Planos
          </h2>
          <Button onClick={() => openPlan()}>
            <Plus className="h-4 w-4 mr-2" aria-hidden /> Novo plano
          </Button>
        </div>
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Nome</TableHead>
                  <TableHead>Preço</TableHead>
                  <TableHead>Duração</TableHead>
                  <TableHead>Conexões</TableHead>
                  <TableHead>Servidor</TableHead>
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
                {!loading && plans.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                      Nenhum plano.
                    </TableCell>
                  </TableRow>
                )}
                {plans.map((p) => (
                  <TableRow key={p.id} className="motion-safe:animate-fade-in">
                    <TableCell className="font-medium">{p.name}</TableCell>
                    <TableCell>{formatCurrency(p.price)}</TableCell>
                    <TableCell>{p.duration_days} dias</TableCell>
                    <TableCell>{p.connections}</TableCell>
                    <TableCell>{p.expand?.server_id?.name || 'todos'}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => openPlan(p)}
                          aria-label={`Editar plano ${p.name}`}
                        >
                          <Pencil className="h-4 w-4" aria-hidden />
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          onClick={() => setPlanDelete(p)}
                          aria-label={`Excluir plano ${p.name}`}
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
      </section>

      <section aria-labelledby="packages-title" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="packages-title" className="text-2xl font-bold">
            Pacotes de crédito
          </h2>
          <Button
            onClick={() => openPackage()}
            disabled={!user?.role || (user.role !== 'admin' && user.role !== 'superadmin')}
          >
            <Package className="h-4 w-4 mr-2" aria-hidden /> Novo pacote
          </Button>
        </div>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm font-medium text-muted-foreground">
              Pacotes que os revendedores podem comprar (integração de pagamento: aguardando
              credencial).
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Nome</TableHead>
                  <TableHead>Créditos</TableHead>
                  <TableHead>Preço</TableHead>
                  <TableHead className="text-right">Ações</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {!loading && packages.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={4} className="text-center text-muted-foreground py-8">
                      Nenhum pacote.
                    </TableCell>
                  </TableRow>
                )}
                {packages.map((k) => (
                  <TableRow key={k.id} className="motion-safe:animate-fade-in">
                    <TableCell className="font-medium">{k.name}</TableCell>
                    <TableCell>{k.credits}</TableCell>
                    <TableCell>{formatCurrency(k.price)}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => openPackage(k)}
                          aria-label={`Editar pacote ${k.name}`}
                        >
                          <Pencil className="h-4 w-4" aria-hidden />
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          onClick={() => setPkgDelete(k)}
                          aria-label={`Excluir pacote ${k.name}`}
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
      </section>

      {/* Dialog plano */}
      <Dialog open={planDialog} onOpenChange={setPlanDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editingPlan ? 'Editar plano' : 'Novo plano'}</DialogTitle>
            <DialogDescription>Plano usado nas renovações (validade e conexões).</DialogDescription>
          </DialogHeader>
          <form onSubmit={savePlan} className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="p-name">Nome</Label>
              <Input
                id="p-name"
                required
                autoComplete="off"
                value={planForm.name}
                onChange={(e) => setPlanForm({ ...planForm, name: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="p-price">Preço (R$)</Label>
              <Input
                id="p-price"
                type="number"
                min={0}
                step="0.01"
                inputMode="decimal"
                value={planForm.price}
                onChange={(e) => setPlanForm({ ...planForm, price: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="p-duration">Duração (dias)</Label>
              <Input
                id="p-duration"
                type="number"
                min={1}
                inputMode="numeric"
                value={planForm.duration_days}
                onChange={(e) =>
                  setPlanForm({ ...planForm, duration_days: Number(e.target.value) })
                }
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="p-conn">Conexões</Label>
              <Input
                id="p-conn"
                type="number"
                min={1}
                inputMode="numeric"
                value={planForm.max_connections}
                onChange={(e) =>
                  setPlanForm({ ...planForm, max_connections: Number(e.target.value) })
                }
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="p-server">Servidor</Label>
              <Select
                value={planForm.server_id || undefined}
                onValueChange={(v) => setPlanForm({ ...planForm, server_id: v })}
              >
                <SelectTrigger id="p-server">
                  <SelectValue placeholder="Todos" />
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
            <DialogFooter className="sm:col-span-2">
              <Button type="button" variant="ghost" onClick={() => setPlanDialog(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={busy}>
                {busy ? 'Salvando…' : 'Salvar'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Dialog pacote */}
      <Dialog open={pkgDialog} onOpenChange={setPkgDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editingPkg ? 'Editar pacote' : 'Novo pacote de crédito'}</DialogTitle>
            <DialogDescription>
              Créditos que o revendedor recebe ao comprar este pacote.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={savePackage} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="k-name">Nome</Label>
              <Input
                id="k-name"
                required
                autoComplete="off"
                value={pkgForm.name}
                onChange={(e) => setPkgForm({ ...pkgForm, name: e.target.value })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="k-credits">Créditos</Label>
              <Input
                id="k-credits"
                type="number"
                min={0}
                inputMode="numeric"
                value={pkgForm.credits}
                onChange={(e) => setPkgForm({ ...pkgForm, credits: Number(e.target.value) })}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="k-price">Preço (R$)</Label>
              <Input
                id="k-price"
                type="number"
                min={0}
                step="0.01"
                inputMode="decimal"
                value={pkgForm.price}
                onChange={(e) => setPkgForm({ ...pkgForm, price: Number(e.target.value) })}
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={() => setPkgDialog(false)}>
                Cancelar
              </Button>
              <Button type="submit" disabled={busy}>
                {busy ? 'Salvando…' : 'Salvar'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Dialogs excluir */}
      <Dialog open={!!planDelete} onOpenChange={(o) => !o && setPlanDelete(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Excluir plano</DialogTitle>
            <DialogDescription>
              Excluir “{planDelete?.name}”? Não pode ser desfeito.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setPlanDelete(null)}>
              Cancelar
            </Button>
            <Button variant="destructive" onClick={removePlan} disabled={busy}>
              {busy ? 'Excluindo…' : 'Excluir'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={!!pkgDelete} onOpenChange={(o) => !o && setPkgDelete(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Excluir pacote</DialogTitle>
            <DialogDescription>
              Excluir “{pkgDelete?.name}”? Não pode ser desfeito.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setPkgDelete(null)}>
              Cancelar
            </Button>
            <Button variant="destructive" onClick={removePackage} disabled={busy}>
              {busy ? 'Excluindo…' : 'Excluir'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

export default Plans
