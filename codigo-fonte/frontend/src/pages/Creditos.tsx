import { useEffect, useState } from 'react'
import { PageHeader } from '@/components/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useToast } from '@/hooks/use-toast'
import { Loader2, SearchX, Wallet } from 'lucide-react'
import {
  listCreditTransactions,
  SigmaProxyError,
  type SigmaCreditTransaction,
} from '@/services/sigmaProxy'

const fmtDate = (ts?: string) =>
  ts ? new Date(ts).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '—'

const txDate = (t: SigmaCreditTransaction) => t.created_at || t.transaction_at || ''

/** Determina o par (remetente, destinatário) de uma transação de crédito. */
function txParties(t: SigmaCreditTransaction) {
  const from =
    (typeof t.source === 'object' && t.source?.username) || t.source_user || t.customer || '—'
  const to =
    (typeof t.destination === 'object' && t.destination?.username) || t.destination_user || '—'
  return { from, to }
}

function txDirection(t: SigmaCreditTransaction): 'add' | 'remove' {
  const action = String(t.action || t.type || '').toLowerCase()
  // Na Sigma, créditos ADICIONADOS por você têm destination_user = você mesmo;
  // créditos ENVIADOS a revendedores saem da conta (action contém "send"/"debit").
  if (action.includes('send') || action.includes('debit') || action.includes('remove'))
    return 'remove'
  return 'add'
}

export default function Creditos() {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [txs, setTxs] = useState<SigmaCreditTransaction[]>([])
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true)
    listCreditTransactions()
      .then((r) => {
        setTxs(r.data || [])
        setError('')
      })
      .catch((err) => {
        const msg = err instanceof SigmaProxyError ? err.message : 'Falha ao carregar transações.'
        setError(msg)
        if (err instanceof SigmaProxyError && err.statusCode !== 404) {
          toast({ title: 'Erro', description: msg, variant: 'destructive' })
        }
      })
      .finally(() => setLoading(false))
  }, [toast])

  const q = search.trim().toLowerCase()
  const filtered = q
    ? txs.filter((t) => {
        const { from, to } = txParties(t)
        return (
          from.toLowerCase().includes(q) ||
          to.toLowerCase().includes(q) ||
          String(t.note || '')
            .toLowerCase()
            .includes(q) ||
          String(t.private_note || '')
            .toLowerCase()
            .includes(q) ||
          String(t.reference || '')
            .toLowerCase()
            .includes(q)
        )
      })
    : txs

  const added = filtered
    .filter((t) => txDirection(t) === 'add')
    .reduce((s, t) => s + (Number(t.credits) || 0), 0)
  const removed = filtered
    .filter((t) => txDirection(t) === 'remove')
    .reduce((s, t) => s + (Number(t.credits) || 0), 0)

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Operação"
        title="Histórico de Créditos"
        description="Movimentação de créditos entre a conta principal e os revendedores (API do Sigma)"
      />

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardContent className="flex items-center gap-3 pt-6">
            <div className="rounded-lg bg-emerald-500/10 p-3 text-emerald-500">
              <Wallet className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Créditos adicionados</p>
              <p className="text-xl font-bold text-emerald-500">
                +{added.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}
              </p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center gap-3 pt-6">
            <div className="rounded-lg bg-red-500/10 p-3 text-red-500">
              <Wallet className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Créditos enviados/removidos</p>
              <p className="text-xl font-bold text-red-500">
                −{removed.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}
              </p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center gap-3 pt-6">
            <div className="rounded-lg bg-primary/10 p-3 text-primary">
              <Wallet className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Transações listadas</p>
              <p className="text-xl font-bold">{filtered.length}</p>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent className="pt-6">
          <div className="mb-4 flex items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              Histórico retornado pela API do Sigma (mais recente primeiro)
            </p>
            <Input
              className="w-72"
              placeholder="Buscar por revendedor, nota ou referência"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Buscar transação de crédito"
            />
          </div>

          {loading ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" /> Carregando
              transações…
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-center text-muted-foreground">
              <SearchX className="h-8 w-8" aria-hidden="true" />
              <p className="font-medium">Nenhuma transação de crédito encontrada</p>
              <p className="max-w-md text-sm">
                {error ||
                  'A API do Sigma não devolveu movimentações para este token, ou nenhuma transferência de créditos aconteceu ainda.'}
              </p>
              {q && (
                <Button variant="outline" size="sm" onClick={() => setSearch('')}>
                  Limpar busca
                </Button>
              )}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left text-muted-foreground">
                    <th className="pb-2 pr-4 font-medium">Data</th>
                    <th className="pb-2 pr-4 font-medium">De</th>
                    <th className="pb-2 pr-4 font-medium">Para</th>
                    <th className="pb-2 pr-4 font-medium">Direção</th>
                    <th className="pb-2 pr-4 text-right font-medium">Créditos</th>
                    <th className="pb-2 pr-4 font-medium">Observação</th>
                    <th className="pb-2 font-medium">Referência</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((t, i) => {
                    const { from, to } = txParties(t)
                    const dir = txDirection(t)
                    return (
                      <tr key={String(t.id ?? i)} className="border-b last:border-0">
                        <td className="whitespace-nowrap py-3 pr-4">{fmtDate(txDate(t))}</td>
                        <td className="py-3 pr-4 font-medium">{from}</td>
                        <td className="py-3 pr-4">{to}</td>
                        <td className="py-3 pr-4">
                          <Badge variant={dir === 'add' ? 'default' : 'destructive'}>
                            {dir === 'add' ? 'Recebido' : 'Enviado'}
                          </Badge>
                        </td>
                        <td
                          className={
                            'py-3 pr-4 text-right font-semibold ' +
                            (dir === 'add' ? 'text-emerald-500' : 'text-red-500')
                          }
                        >
                          {(dir === 'add' ? '+' : '−') +
                            (Number(t.credits) || 0).toLocaleString('pt-BR', {
                              maximumFractionDigits: 2,
                            })}
                        </td>
                        <td className="max-w-[220px] truncate py-3 pr-4 text-muted-foreground">
                          {t.note || t.private_note || '—'}
                        </td>
                        <td className="max-w-[160px] truncate py-3 text-muted-foreground">
                          {t.reference || '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
