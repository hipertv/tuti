import { useEffect, useState } from 'react'
import { PageHeader } from '@/components/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useToast } from '@/hooks/use-toast'
import { Loader2, SearchX, ClipboardList } from 'lucide-react'
import {
  listContentRequests,
  SigmaProxyError,
  type SigmaContentRequest,
} from '@/services/sigmaProxy'

const fmtDate = (ts?: string) =>
  ts ? new Date(ts).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '—'

const reqUser = (r: SigmaContentRequest) =>
  r.username || (typeof r.user === 'object' ? r.user?.username : r.user) || r.customer || '—'

export default function SolicitacoesConteudo() {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [items, setItems] = useState<SigmaContentRequest[]>([])
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    listContentRequests()
      .then((r) => {
        setItems(r.data || [])
        setError('')
      })
      .catch((err) => {
        const msg = err instanceof SigmaProxyError ? err.message : 'Falha ao carregar solicitações.'
        setError(msg)
        if (err instanceof SigmaProxyError && err.statusCode !== 404) {
          toast({ title: 'Erro', description: msg, variant: 'destructive' })
        }
      })
      .finally(() => setLoading(false))
  }, [toast])

  const q = search.trim().toLowerCase()
  const filtered = q
    ? items.filter(
        (r) =>
          reqUser(r).toLowerCase().includes(q) ||
          String(r.title || r.description || '')
            .toLowerCase()
            .includes(q),
      )
    : items

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Operação"
        title="Solicitações de Conteúdo"
        description="Pedidos de conteúdo abertos pelos clientes, direto da API do Sigma"
      />

      <Card>
        <CardContent className="pt-6">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <ClipboardList className="h-4 w-4" aria-hidden="true" />
              {filtered.length} solicitação(ões)
            </div>
            <Input
              className="w-72"
              placeholder="Buscar por cliente ou conteúdo"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Buscar solicitação"
            />
          </div>

          {loading ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" /> Carregando
              solicitações…
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-center text-muted-foreground">
              <SearchX className="h-8 w-8" aria-hidden="true" />
              <p className="font-medium">Nenhuma solicitação de conteúdo</p>
              <p className="max-w-md text-sm">
                {error
                  ? `A API do Sigma respondeu: ${error}`
                  : 'A API do Sigma não devolveu solicitações para este token — pode ser que a integração não exponha o endpoint ou que não haja pedidos abertos. Assim que a API devolver dados, eles aparecem aqui automaticamente.'}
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
                    <th className="pb-2 pr-4 font-medium">Cliente</th>
                    <th className="pb-2 pr-4 font-medium">Solicitação</th>
                    <th className="pb-2 pr-4 font-medium">Status</th>
                    <th className="pb-2 font-medium">Data</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((r, i) => (
                    <tr key={String(r.id ?? i)} className="border-b last:border-0">
                      <td className="py-3 pr-4 font-medium">{reqUser(r)}</td>
                      <td className="max-w-[320px] truncate py-3 pr-4">
                        {r.title || r.description || '—'}
                      </td>
                      <td className="py-3 pr-4">
                        <Badge
                          variant={
                            String(r.status).toUpperCase() === 'OPEN' ? 'default' : 'secondary'
                          }
                        >
                          {r.status || '—'}
                        </Badge>
                      </td>
                      <td className="whitespace-nowrap py-3 text-muted-foreground">
                        {fmtDate(r.created_at || r.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
