import { useEffect, useState } from 'react'
import { PageHeader } from '@/components/PageHeader'
import { Card, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useToast } from '@/hooks/use-toast'
import { Loader2, SearchX, Globe } from 'lucide-react'
import { listRevendaDns, SigmaProxyError, type SigmaDns } from '@/services/sigmaProxy'

const fmtDate = (ts?: string) =>
  ts ? new Date(ts).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '—'

export default function DnsRevendas() {
  const { toast } = useToast()
  const [loading, setLoading] = useState(true)
  const [items, setItems] = useState<SigmaDns[]>([])
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    listRevendaDns()
      .then((r) => {
        setItems(r.data || [])
        setError('')
      })
      .catch((err) => {
        const msg = err instanceof SigmaProxyError ? err.message : 'Falha ao carregar DNS.'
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
        (d) =>
          String(d.dns || '')
            .toLowerCase()
            .includes(q) ||
          String(d.username || '')
            .toLowerCase()
            .includes(q),
      )
    : items

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Operação"
        title="DNS de Revendas"
        description="Domínios DNS vinculados a cada revendedor na API do Sigma"
      />

      <Card>
        <CardContent className="pt-6">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Globe className="h-4 w-4" aria-hidden="true" />
              {filtered.length} domínio(s)
            </div>
            <Input
              className="w-72"
              placeholder="Buscar por domínio ou revendedor"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Buscar DNS"
            />
          </div>

          {loading ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" /> Carregando DNS…
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-2 py-12 text-center text-muted-foreground">
              <SearchX className="h-8 w-8" aria-hidden="true" />
              <p className="font-medium">Nenhum DNS encontrado</p>
              <p className="max-w-md text-sm">
                {error
                  ? `A API do Sigma respondeu: ${error}`
                  : 'A API do Sigma não devolveu DNS de revendas para este token. Assim que a API devolver dados, eles aparecem aqui automaticamente.'}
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
                    <th className="pb-2 pr-4 font-medium">Domínio</th>
                    <th className="pb-2 pr-4 font-medium">Revendedor</th>
                    <th className="pb-2 pr-4 font-medium">Status</th>
                    <th className="pb-2 font-medium">Criado em</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((d, i) => (
                    <tr key={String(d.id ?? i)} className="border-b last:border-0">
                      <td className="py-3 pr-4 font-mono text-xs font-medium">{d.dns || '—'}</td>
                      <td className="py-3 pr-4">{d.username || d.user_id || '—'}</td>
                      <td className="py-3 pr-4">
                        <Badge
                          variant={
                            String(d.status || 'active').toLowerCase() === 'active'
                              ? 'default'
                              : 'secondary'
                          }
                        >
                          {d.status || 'active'}
                        </Badge>
                      </td>
                      <td className="py-3 text-muted-foreground">{fmtDate(d.created_at)}</td>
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
