// Formulário de servidor XUI com TODOS os campos WebStream do schema (api_url,
// api_type, credenciais, timezone, grupo, DNS, template de teste, idioma,
// status comercial, enabled, auto-sync). api_key/master_password são text no
// banco (migração 0013): enviados apenas quando preenchidos.
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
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
import { useToast } from '@/hooks/use-toast'
import { getErrorMessage } from '@/lib/pocketbase/errors'
import { createServer, updateServer } from '@/lib/gestor/api'
import { useSession } from '@/lib/gestor/session'
import type { NewServer, Server } from '@/lib/gestor/types'

// Tipo de API FIXO: nesta fase só XUI.ONE é suportado (pedido do dono). Outros
// tipos ficam ocultos/desativados sem apagar o código — o campo api_type segue
// no banco (registros existentes intactos) e o valor enviado é sempre 'xui.one'.
const SERVER_API_TYPE = 'xui.one'

const emptyForm = {
  name: '',
  api_url: '',
  api_type: SERVER_API_TYPE,
  master_username: '',
  master_password: '',
  api_key: '',
  timezone: 'America/Sao_Paulo',
  group_name: '',
  primary_dns: '',
  random_dns: '',
  trial_template: '',
  template_language: 'pt-BR',
  commercial_status: 'active' as Server['commercial_status'],
  enabled: true,
  auto_sync_enabled: false,
  display_order: 0,
}

type ServerForm = typeof emptyForm

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  editing: Server | null
  onSaved: () => Promise<void>
}

const ServerFormDialog = ({ open, onOpenChange, editing, onSaved }: Props) => {
  const { user } = useSession()
  const { toast } = useToast()
  const [form, setForm] = useState<ServerForm>(emptyForm)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open) return
    if (editing) {
      setForm({
        name: editing.name,
        api_url: editing.api_url,
        // Mantém o valor real do banco para não alterar o registro; a UI
        // exibe sempre XUI.ONE (ver SERVER_API_TYPE).
        api_type: editing.api_type || SERVER_API_TYPE,
        master_username: editing.master_username || '',
        master_password: '',
        api_key: '',
        timezone: editing.timezone || '',
        group_name: editing.group_name || '',
        primary_dns: editing.primary_dns || '',
        random_dns: editing.random_dns || '',
        trial_template: editing.trial_template || '',
        template_language: editing.template_language || '',
        commercial_status: editing.commercial_status || 'active',
        enabled: editing.enabled !== false,
        auto_sync_enabled: !!editing.auto_sync_enabled,
        display_order: editing.display_order || 0,
      })
    } else {
      setForm(emptyForm)
    }
  }, [open, editing])

  const set = <K extends keyof ServerForm>(key: K, value: ServerForm[K]) =>
    setForm((f) => ({ ...f, [key]: value }))

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      if (editing) {
        const payload: Partial<NewServer> = {
          name: form.name,
          api_url: form.api_url,
          api_type: form.api_type,
          master_username: form.master_username,
          timezone: form.timezone,
          group_name: form.group_name,
          primary_dns: form.primary_dns,
          random_dns: form.random_dns,
          trial_template: form.trial_template,
          template_language: form.template_language,
          commercial_status: form.commercial_status,
          enabled: form.enabled,
          auto_sync_enabled: form.auto_sync_enabled,
          display_order: Number(form.display_order) || 0,
        }
        if (form.master_password) payload.master_password = form.master_password
        if (form.api_key) payload.api_key = form.api_key
        await updateServer(editing.id, payload)
      } else {
        await createServer({
          name: form.name,
          api_url: form.api_url,
          api_type: form.api_type,
          master_username: form.master_username,
          master_password: form.master_password,
          api_key: form.api_key,
          timezone: form.timezone,
          group_name: form.group_name,
          primary_dns: form.primary_dns,
          random_dns: form.random_dns,
          trial_template: form.trial_template,
          template_language: form.template_language,
          commercial_status: form.commercial_status,
          enabled: form.enabled,
          auto_sync_enabled: form.auto_sync_enabled,
          display_order: Number(form.display_order) || 0,
          tenant_id: user?.tenant_id || '',
        })
      }
      toast({ title: editing ? 'Servidor atualizado' : 'Servidor cadastrado' })
      onOpenChange(false)
      await onSaved()
    } catch (err) {
      toast({
        title: 'Erro ao salvar servidor',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{editing ? 'Editar servidor' : 'Novo servidor XUI'}</DialogTitle>
          <DialogDescription>
            Integração XUI.ONE (campos na referência WebStream/3X-UI). As credenciais ficam apenas
            no backend.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="s-name">Nome</Label>
              <Input
                id="s-name"
                required
                autoComplete="off"
                value={form.name}
                onChange={(e) => set('name', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-url">URL da API</Label>
              <Input
                id="s-url"
                type="url"
                required
                autoComplete="url"
                placeholder="https://painel.exemplo.com.br"
                value={form.api_url}
                onChange={(e) => set('api_url', e.target.value)}
              />
            </div>
            {/* Tipo de API fixo em XUI.ONE — nenhum outro tipo é selecionável.
                O antigo campo livre (Input s-type) fica oculto, não removido:
                o valor segue gravado no banco sem que o usuário o altere. */}
            <input type="hidden" name="api_type" value={form.api_type} readOnly />
            <div className="space-y-2">
              <Label htmlFor="s-type">Tipo de API</Label>
              <Input
                id="s-type"
                autoComplete="off"
                readOnly
                tabIndex={-1}
                value="XUI.ONE"
                aria-readonly="true"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-order">Ordem de exibição</Label>
              <Input
                id="s-order"
                type="number"
                inputMode="numeric"
                value={form.display_order}
                onChange={(e) => set('display_order', Number(e.target.value))}
              />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="s-user">Usuário master do painel</Label>
              <Input
                id="s-user"
                required
                autoComplete="off"
                value={form.master_username}
                onChange={(e) => set('master_username', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-pass">
                {editing ? 'Nova senha master (opcional)' : 'Senha master do painel'}
              </Label>
              <Input
                id="s-pass"
                type="password"
                autoComplete="new-password"
                required={!editing}
                value={form.master_password}
                onChange={(e) => set('master_password', e.target.value)}
              />
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="s-apikey">
                Chave de API {editing ? '(deixe vazio para manter)' : '(opcional)'}
              </Label>
              <Input
                id="s-apikey"
                type="password"
                autoComplete="new-password"
                value={form.api_key}
                onChange={(e) => set('api_key', e.target.value)}
              />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="s-tz">Fuso horário</Label>
              <Input
                id="s-tz"
                autoComplete="off"
                placeholder="America/Sao_Paulo"
                value={form.timezone}
                onChange={(e) => set('timezone', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-group">Grupo</Label>
              <Input
                id="s-group"
                autoComplete="off"
                value={form.group_name}
                onChange={(e) => set('group_name', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-dns1">DNS primário</Label>
              <Input
                id="s-dns1"
                autoComplete="off"
                placeholder="8.8.8.8"
                value={form.primary_dns}
                onChange={(e) => set('primary_dns', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-dns2">DNS aleatório</Label>
              <Input
                id="s-dns2"
                autoComplete="off"
                value={form.random_dns}
                onChange={(e) => set('random_dns', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-trial">Template de teste</Label>
              <Input
                id="s-trial"
                autoComplete="off"
                value={form.trial_template}
                onChange={(e) => set('trial_template', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-lang">Idioma do template</Label>
              <Input
                id="s-lang"
                autoComplete="off"
                placeholder="pt-BR"
                value={form.template_language}
                onChange={(e) => set('template_language', e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="s-commercial">Status comercial</Label>
              <Select
                value={form.commercial_status}
                onValueChange={(v) => set('commercial_status', v as Server['commercial_status'])}
              >
                <SelectTrigger id="s-commercial">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="active">Ativo</SelectItem>
                  <SelectItem value="inactive">Inativo</SelectItem>
                  <SelectItem value="hidden">Oculto</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col justify-end gap-3 pb-1">
              <label htmlFor="s-enabled" className="flex items-center gap-2 text-sm">
                <Checkbox
                  id="s-enabled"
                  checked={form.enabled}
                  onCheckedChange={(v) => set('enabled', v === true)}
                />
                Servidor habilitado
              </label>
              <label htmlFor="s-autosync" className="flex items-center gap-2 text-sm">
                <Checkbox
                  id="s-autosync"
                  checked={form.auto_sync_enabled}
                  onCheckedChange={(v) => set('auto_sync_enabled', v === true)}
                />
                Sincronização automática
              </label>
            </div>
          </div>

          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={busy}>
              {busy ? 'Salvando…' : 'Salvar'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export default ServerFormDialog
