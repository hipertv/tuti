// Configurações: permissões granulares por papel (coleção real role_permissions)
// + personalização do tenant (nome, logo, cor) — nada só visual: tudo salva no banco.
import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Badge } from '@/components/ui/badge'
import { useToast } from '@/hooks/use-toast'
import { getErrorMessage } from '@/lib/pocketbase/errors'
import { useSession } from '@/lib/gestor/session'
import { listRolePermissions, saveRolePermissions, updateTenantBranding } from '@/lib/gestor/api'
import {
  EDITABLE_ROLES,
  MODULE_LABELS,
  roleLabel,
  resolvePermissions,
} from '@/lib/gestor/permissions'
import { ROLE_MODULES, type Role, type RoleModuleMap } from '@/lib/gestor/types'

const Settings = () => {
  const { user, tenant, refreshTenant } = useSession()
  const { toast } = useToast()

  const [saved, setSaved] = useState<Record<string, RoleModuleMap>>({})
  const [draft, setDraft] = useState<Record<string, RoleModuleMap>>({})
  const [loading, setLoading] = useState(true)
  const [savingRole, setSavingRole] = useState<string | null>(null)

  // Personalização
  const [branding, setBranding] = useState({
    name: '',
    logo_url: '',
    primary_color: '#D4AF37',
  })
  const [savingBranding, setSavingBranding] = useState(false)

  const load = useCallback(async () => {
    try {
      // GET /backend/v1/permissions devolve um MAPA por papel: { admin: {...}, reseller: {...} }.
      const byRole = await listRolePermissions()
      const map: Record<string, RoleModuleMap> = {}
      for (const role of EDITABLE_ROLES) {
        map[role] = resolvePermissions(role, byRole[role] ?? null)
      }
      setSaved(map)
      setDraft(map)
    } catch (e) {
      toast({
        title: 'Erro ao carregar permissões',
        description: getErrorMessage(e),
        variant: 'destructive',
      })
      // Padrões permitem editar mesmo sem linha salva ainda.
      const defaults: Record<string, RoleModuleMap> = {}
      for (const r of EDITABLE_ROLES) defaults[r] = resolvePermissions(r, null)
      setSaved(defaults)
      setDraft(defaults)
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (tenant) {
      setBranding({
        name: tenant.name || '',
        logo_url: tenant.logo_url || '',
        primary_color: tenant.primary_color || '#D4AF37',
      })
    }
  }, [tenant])

  const isDirtyRole = (role: string) =>
    ROLE_MODULES.some((m) => Boolean(draft[role]?.[m]) !== Boolean(saved[role]?.[m]))

  const toggleModule = (role: string, module: string, value: boolean) => {
    setDraft((prev) => ({ ...prev, [role]: { ...prev[role], [module]: value } }))
  }

  const onSaveRole = async (role: Role) => {
    setSavingRole(role)
    try {
      const row = await saveRolePermissions(role, draft[role] ?? {})
      setSaved((prev) => ({ ...prev, [role]: resolvePermissions(role, row) }))
      toast({ title: 'Permissões salvas', description: 'Papel: ' + roleLabel(role) })
    } catch (e) {
      toast({
        title: 'Erro ao salvar permissões',
        description: getErrorMessage(e),
        variant: 'destructive',
      })
    } finally {
      setSavingRole(null)
    }
  }

  const onSaveBranding = async () => {
    if (!tenant) return
    setSavingBranding(true)
    try {
      await updateTenantBranding({
        name: branding.name.trim(),
        primary_color: branding.primary_color,
        logo_url: branding.logo_url.trim(),
      })
      await refreshTenant()
      toast({
        title: 'Personalização salva',
        description: 'A marca foi atualizada no menu lateral.',
      })
    } catch (e) {
      toast({
        title: 'Erro ao salvar personalização',
        description: getErrorMessage(e),
        variant: 'destructive',
      })
    } finally {
      setSavingBranding(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gold-gradient">Configurações</h1>
        <p className="text-sm text-muted-foreground">
          Permissões por papel (salvas na coleção role_permissions) e personalização da empresa.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Permissões por papel</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          {loading && <p className="text-sm text-muted-foreground">Carregando permissões…</p>}
          {!loading &&
            EDITABLE_ROLES.map((role) => (
              <div key={role} className="rounded-lg border border-border p-4">
                <div className="flex items-center justify-between gap-3 flex-wrap">
                  <div className="flex items-center gap-2">
                    <Badge variant="outline" className="text-primary">
                      {roleLabel(role)}
                    </Badge>
                    <span className="text-xs text-muted-foreground">código: {role}</span>
                  </div>
                  <Button
                    size="sm"
                    onClick={() => onSaveRole(role)}
                    disabled={savingRole === role || !isDirtyRole(role)}
                    aria-label={'Salvar permissões do papel ' + roleLabel(role)}
                  >
                    {savingRole === role ? 'Salvando…' : 'Salvar'}
                  </Button>
                </div>
                <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {ROLE_MODULES.map((module) => (
                    <label
                      key={module}
                      htmlFor={'perm-' + role + '-' + module}
                      className="flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2 text-sm cursor-pointer"
                    >
                      <span>{MODULE_LABELS[module] ?? module}</span>
                      <Switch
                        id={'perm-' + role + '-' + module}
                        checked={Boolean(draft[role]?.[module])}
                        onCheckedChange={(v) => toggleModule(role, module, v)}
                        aria-label={MODULE_LABELS[module] + ' — ' + roleLabel(role)}
                      />
                    </label>
                  ))}
                </div>
              </div>
            ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Personalização da empresa</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-2">
            <Label htmlFor="brand-name">Nome exibido no menu</Label>
            <Input
              id="brand-name"
              value={branding.name}
              onChange={(e) => setBranding({ ...branding, name: e.target.value })}
              autoComplete="off"
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="brand-logo">URL do logo (opcional)</Label>
            <Input
              id="brand-logo"
              type="url"
              placeholder="https://…"
              value={branding.logo_url}
              onChange={(e) => setBranding({ ...branding, logo_url: e.target.value })}
              autoComplete="off"
            />
            <p className="text-xs text-muted-foreground">
              Cole a URL de uma imagem hospedada — exibida no topo do menu lateral.
            </p>
          </div>
          <div className="grid gap-2 sm:max-w-xs">
            <Label htmlFor="brand-color">Cor primária</Label>
            <div className="flex items-center gap-2">
              <input
                id="brand-color"
                type="color"
                value={branding.primary_color}
                onChange={(e) => setBranding({ ...branding, primary_color: e.target.value })}
                className="h-9 w-14 rounded border border-border bg-transparent cursor-pointer"
                aria-label="Cor primária"
              />
              <Input
                value={branding.primary_color}
                onChange={(e) => setBranding({ ...branding, primary_color: e.target.value })}
                aria-label="Valor hex da cor primária"
              />
            </div>
          </div>
          <Button onClick={onSaveBranding} disabled={savingBranding || !tenant}>
            {savingBranding ? 'Salvando…' : 'Salvar personalização'}
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}

export default Settings
