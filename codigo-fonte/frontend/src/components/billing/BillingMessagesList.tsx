import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Loader2, RefreshCw, Send } from 'lucide-react'
import {
  BILLING_STATUS_LABELS,
  BILLING_TRIGGER_LABELS,
  getBillingMessages,
  type BillingMessage,
} from '@/services/billingAutomation'

/** Lista dos envios gerados pelos gatilhos de cobrança automática (Cobranças). */
export function BillingMessagesList() {
  const [messages, setMessages] = useState<BillingMessage[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    load()
  }, [])

  async function load() {
    setLoading(true)
    try {
      setMessages(await getBillingMessages())
    } catch (err: any) {
      toast.error('Erro ao carregar envios: ' + (err?.message || 'Falha'))
    } finally {
      setLoading(false)
    }
  }

  function statusVariant(status: BillingMessage['status']) {
    if (status === 'ERRO') return 'destructive' as const
    if (status === 'ENVIADO') return 'default' as const
    return 'secondary' as const
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between gap-4">
          <div>
            <CardTitle className="text-lg flex items-center gap-2">
              <Send className="size-5 text-cyan-400" aria-hidden="true" />
              Envios de cobrança automática
            </CardTitle>
            <CardDescription>
              Mensagens geradas pelos gatilhos. Sem Evolution API configurada, ficam pendentes.
            </CardDescription>
          </div>
          <Button variant="outline" size="sm" onClick={load} disabled={loading}>
            {loading ? (
              <Loader2 className="mr-2 size-4 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="mr-2 size-4" aria-hidden="true" />
            )}
            Atualizar
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        {!loading && messages.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nenhum envio gerado ainda.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Cliente</TableHead>
                <TableHead>Gatilho</TableHead>
                <TableHead>Vencimento</TableHead>
                <TableHead>Situação</TableHead>
                <TableHead>Detalhe</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {messages.map((m) => (
                <TableRow key={m.id}>
                  <TableCell>
                    <span className="font-medium">{m.client_name || m.client_username}</span>
                    <span className="block text-xs text-muted-foreground">{m.whatsapp}</span>
                  </TableCell>
                  <TableCell className="text-xs">{BILLING_TRIGGER_LABELS[m.trigger]}</TableCell>
                  <TableCell className="text-xs">
                    {m.due_date ? new Date(m.due_date).toLocaleDateString('pt-BR') : '—'}
                  </TableCell>
                  <TableCell>
                    <Badge variant={statusVariant(m.status)}>
                      {BILLING_STATUS_LABELS[m.status]}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground break-words max-w-xs">
                    {m.error || (m.sent_at ? new Date(m.sent_at).toLocaleString('pt-BR') : '—')}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}
