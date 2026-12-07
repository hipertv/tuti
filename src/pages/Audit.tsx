// Trilha de auditoria: entradas reais da coleção audit_log.
import { useEffect, useState } from 'react'
import { Card, CardContent } from '@/components/ui/card'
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
import { listAudit } from '@/lib/gestor/api'
import { formatDateTime } from '@/lib/gestor/format'
import type { AuditEntry } from '@/lib/gestor/types'

const Audit = () => {
  const { toast } = useToast()
  const [rows, setRows] = useState<AuditEntry[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    listAudit()
      .then(setRows)
      .catch((err) =>
        toast({
          title: 'Erro ao carregar auditoria',
          description: getErrorMessage(err),
          variant: 'destructive',
        }),
      )
      .finally(() => setLoading(false))
  }, [])

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-2xl font-bold">Trilha de auditoria</h2>
        <p className="text-sm text-muted-foreground">
          Ações registradas automaticamente pelo backend (criar/editar/excluir/renovar).
        </p>
      </div>
      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Quando</TableHead>
                <TableHead>Autor</TableHead>
                <TableHead>Ação</TableHead>
                <TableHead>Entidade</TableHead>
                <TableHead>Detalhes</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading && (
                <TableRow>
                  <TableCell colSpan={5} className="text-center text-muted-foreground py-8">
                    Carregando…
                  </TableCell>
                </TableRow>
              )}
              {!loading && rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-center text-muted-foreground py-8">
                    Nenhum evento registrado ainda.
                  </TableCell>
                </TableRow>
              )}
              {rows.map((a) => (
                <TableRow key={a.id}>
                  <TableCell>{formatDateTime(a.created)}</TableCell>
                  <TableCell>{a.expand?.actor_id?.name || a.actor_id || '—'}</TableCell>
                  <TableCell className="font-medium">{a.action}</TableCell>
                  <TableCell>{a.entity}</TableCell>
                  <TableCell className="max-w-96 truncate text-muted-foreground">
                    {a.details ? JSON.stringify(a.details) : '—'}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}

export default Audit
