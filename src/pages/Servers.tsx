// Servidores XUI: cadastro com TODOS os campos WebStream, teste de conexão real,
// sincronização e importação de clientes/revendedores/planos com progresso real
// (importação em lotes via hook /backend/v1/xui/servers/:id/import-clients).
import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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
  deleteServer,
  generateTrial,
  importClientsBatch,
  importPlans,
  importResellers,
  listServers,
  syncServer,
  testServerConnection,
} from '@/lib/gestor/api'
import { formatDateTime } from '@/lib/gestor/format'
import type { Server } from '@/lib/gestor/types'
import ServerFormDialog from '@/components/gestor/ServerFormDialog'
import {
  Pencil,
  PlugZap,
  Plus,
  RefreshCw,
  Trash2,
  UserPlus,
  Users,
  Tags,
  FlaskConical,
} from 'lucide-react'

const BATCH_LIMIT = 25

interface ImportState {
  serverId: string
  label: string
  done: number
  total: number
}

const Servers = () => {
  const { toast } = useToast()
  const [rows, setRows] = useState<Server[]>([])
  const [loading, setLoading] = useState(true)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [editing, setEditing] = useState<Server | null>(null)
  const [testingId, setTestingId] = useState<string | null>(null)
  const [syncingId, setSyncingId] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<Server | null>(null)
  const [busy, setBusy] = useState(false)
  const [importing, setImporting] = useState<ImportState | null>(null)
  const cancelRef = useRef(false)

  const load = async () => {
    setLoading(true)
    try {
      setRows(await listServers())
    } catch (err) {
      toast({
        title: 'Erro ao carregar servidores',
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

  const test = async (s: Server) => {
    setTestingId(s.id)
    try {
      const res = await testServerConnection(s.id)
      if (res.success) {
        toast({ title: `Conectado: ${s.name}`, description: res.message || 'Conexão bem-sucedida' })
      } else {
        toast({
          title: `Falha: ${s.name}`,
          description: res.message || res.code || 'Falha de conexão',
          variant: 'destructive',
        })
      }
      await load()
    } catch (err) {
      toast({
        title: 'Erro no teste de conexão',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setTestingId(null)
    }
  }

  const sync = async (s: Server) => {
    setSyncingId(s.id)
    try {
      const res = await syncServer(s.id)
      if (res.success) {
        toast({ title: `Sincronizado: ${s.name}`, description: res.message })
      } else {
        toast({ title: `Falha: ${s.name}`, description: res.message, variant: 'destructive' })
      }
      await load()
    } catch (err) {
      toast({
        title: 'Erro na sincronização',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setSyncingId(null)
    }
  }

  /** Importação REAL em lotes: repete até hasMore=false; progresso = itens gravados. */
  const importClients = async (s: Server) => {
    setImporting({ serverId: s.id, label: 'Importando clientes', done: 0, total: 0 })
    cancelRef.current = false
    let offset = 0
    let created = 0
    let updated = 0
    let total = 0
    let firstError = ''
    try {
      // Limite de segurança: 10000 lotes é muito mais que qualquer painel real.
      const maxBatches = 10000
      for (let batchIndex = 0; batchIndex < maxBatches; batchIndex++) {
        if (cancelRef.current) break
        const batch = await importClientsBatch(s.id, offset, BATCH_LIMIT, '')
        if (!batch.success && batch.code !== 'AWAITING_CREDENTIAL') {
          firstError = batch.message
          break
        }
        if (!batch.success) {
          firstError = batch.message
          break
        }
        total = batch.data?.total ?? total
        created += batch.data?.created ?? 0
        updated += batch.data?.updated ?? 0
        offset = batch.data?.nextOffset ?? offset + BATCH_LIMIT
        setImporting({
          serverId: s.id,
          label: 'Importando clientes',
          done: Math.min(offset, total || offset),
          total,
        })
        if (!batch.data?.hasMore) break
      }
      if (firstError) {
        toast({
          title: `Importação interrompida: ${s.name}`,
          description: firstError,
          variant: 'destructive',
        })
      } else if (cancelRef.current) {
        toast({
          title: 'Importação cancelada',
          description: `${created} criado(s), ${updated} atualizado(s) até o cancelamento.`,
        })
      } else {
        toast({
          title: `Clientes importados: ${s.name}`,
          description: `${created} criado(s), ${updated} atualizado(s) de ${total} no painel.`,
        })
      }
      await load()
    } catch (err) {
      toast({
        title: 'Erro na importação de clientes',
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setImporting(null)
    }
  }

  const runSimple = async (
    s: Server,
    label: string,
    fn: (id: string) => Promise<{ success: boolean; message: string }>,
  ) => {
    setSyncingId(s.id)
    try {
      const res = await fn(s.id)
      if (res.success) {
        toast({ title: `${label}: ${s.name}`, description: res.message })
      } else {
        toast({ title: `Falha: ${s.name}`, description: res.message, variant: 'destructive' })
      }
      await load()
    } catch (err) {
      toast({
        title: `Erro em ${label.toLowerCase()}`,
        description: getErrorMessage(err),
        variant: 'destructive',
      })
    } finally {
      setSyncingId(null)
    }
  }

  const remove = async () => {
    if (!deleting) return
    setBusy(true)
    try {
      await deleteServer(deleting.id)
      toast({ title: 'Servidor excluído' })
      setDeleting(null)
      await load()
    } catch (err) {
      toast({ title: 'Erro ao excluir', description: getErrorMessage(err), variant: 'destructive' })
    } finally {
      setBusy(false)
    }
  }

  const busyRow = (s: Server) =>
    testingId === s.id || syncingId === s.id || importing?.serverId === s.id

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Servidores XUI</h2>
          <p className="text-sm text-muted-foreground">
            Integração XUI.ONE (referência WebStream/3X-UI): teste de conexão, sincronização,
            importações e teste rápido — tudo real, via hooks do backend.
          </p>
        </div>
        <Button
          onClick={() => {
            setEditing(null)
            setDialogOpen(true)
          }}
        >
          <Plus className="h-4 w-4 mr-2" aria-hidden /> Novo servidor
        </Button>
      </div>

      {importing && (
        <Card>
          <CardContent className="py-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="font-medium">
                {importing.label}
                {importing.total > 0 ? ` — ${importing.done} de ${importing.total}` : '…'}
              </span>
              <Button size="sm" variant="ghost" onClick={() => (cancelRef.current = true)}>
                Cancelar importação
              </Button>
            </div>
            <Progress value={importing.total > 0 ? (importing.done / importing.total) * 100 : 10} />
            <p className="text-xs text-muted-foreground">
              Progresso real: cada passo grava um lote de até {BATCH_LIMIT} clientes no banco.
            </p>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Nome</TableHead>
                <TableHead>URL / Tipo</TableHead>
                <TableHead>Credencial</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Última sync</TableHead>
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
              {!loading && rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                    Nenhum servidor cadastrado.
                  </TableCell>
                </TableRow>
              )}
              {rows.map((s) => (
                <TableRow key={s.id} className="motion-safe:animate-fade-in">
                  <TableCell className="font-medium">
                    {s.name}
                    {!s.enabled && (
                      <Badge variant="outline" className="ml-2">
                        desabilitado
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell className="max-w-56">
                    <div className="truncate">{s.api_url}</div>
                    {/* Exibição padronizada XUI.ONE: nesta fase o painel só
                        trabalha com a integração XUI.ONE (pedido do dono). O
                        valor real do banco não é alterado nem regravado. */}
                    <div className="text-xs text-muted-foreground">XUI.ONE</div>
                  </TableCell>
                  <TableCell>
                    <Badge variant={s.api_key_set || s.master_password_set ? 'default' : 'outline'}>
                      {s.api_key_set ? 'API key' : s.master_password_set ? 'master' : 'aguardando'}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        s.status === 'online'
                          ? 'default'
                          : s.status === 'offline'
                            ? 'destructive'
                            : 'outline'
                      }
                    >
                      {s.status === 'online' ? 'online' : s.status === 'offline' ? 'offline' : '—'}
                    </Badge>
                  </TableCell>
                  <TableCell>{s.last_sync_at ? formatDateTime(s.last_sync_at) : '—'}</TableCell>
                  <TableCell className="text-right">
                    <div className="flex flex-wrap justify-end gap-1">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => test(s)}
                        disabled={busyRow(s)}
                        aria-label={`Testar conexão de ${s.name}`}
                      >
                        <PlugZap
                          className={'h-4 w-4' + (testingId === s.id ? ' animate-pulse' : '')}
                          aria-hidden
                        />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => sync(s)}
                        disabled={busyRow(s)}
                        aria-label={`Sincronizar ${s.name}`}
                      >
                        <RefreshCw
                          className={'h-4 w-4' + (syncingId === s.id ? ' animate-spin' : '')}
                          aria-hidden
                        />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => importClients(s)}
                        disabled={busyRow(s)}
                        aria-label={`Importar clientes de ${s.name}`}
                      >
                        <Users className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => runSimple(s, 'Importando revendedores', importResellers)}
                        disabled={busyRow(s)}
                        aria-label={`Importar revendedores de ${s.name}`}
                      >
                        <UserPlus className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => runSimple(s, 'Importando planos', importPlans)}
                        disabled={busyRow(s)}
                        aria-label={`Importar planos de ${s.name}`}
                      >
                        <Tags className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => runSimple(s, 'Gerando teste rápido', generateTrial)}
                        disabled={busyRow(s)}
                        aria-label={`Gerar teste rápido em ${s.name}`}
                      >
                        <FlaskConical className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setEditing(s)
                          setDialogOpen(true)
                        }}
                        aria-label={`Editar ${s.name}`}
                      >
                        <Pencil className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() => setDeleting(s)}
                        aria-label={`Excluir ${s.name}`}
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

      <ServerFormDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        editing={editing}
        onSaved={load}
      />

      <Dialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Excluir servidor</DialogTitle>
            <DialogDescription>
              Excluir “{deleting?.name}”? Não pode ser desfeito.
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

      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <RefreshCw className="h-4 w-4 text-primary" aria-hidden /> Operações no painel
          </CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground space-y-1">
          <p>
            <strong>Testar conexão</strong> executa o login real na API do painel XUI e grava o
            status (online/offline) e o horário no banco.
          </p>
          <p>
            <strong>Sincronizar</strong> lista inbounds e clientes do painel.{' '}
            <strong>Importar clientes</strong> roda em lotes de {BATCH_LIMIT} com barra de progresso
            real (cada passo grava no banco). Revendedores, planos e teste rápido usam os endpoints
            próprios do hook de sincronização.
          </p>
        </CardContent>
      </Card>
    </div>
  )
}

export default Servers
