import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'
import { PageHeader } from '@/components/PageHeader'
import { LEAD_STAGES, type CrmLead } from '@/types/ai'
import { getLeads, getSdrLogs, sendLeadMessage, type SdrAnalysis } from '@/services/crm'
import type { SdrLog } from '@/types/ai'

export default function Sdr() {
  const [logs, setLogs] = useState<SdrLog[]>([])
  const [leads, setLeads] = useState<CrmLead[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState({ name: '', whatsapp: '', message: '' })
  const [lastReply, setLastReply] = useState<{
    reply: string
    analysis: SdrAnalysis | null
  } | null>(null)

  const load = useCallback(async () => {
    try {
      const [l, ls] = await Promise.all([getSdrLogs(), getLeads()])
      setLogs(l)
      setLeads(ls)
    } catch (err) {
      toast.error('Não foi possível carregar o SDR', {
        description: String((err as Error).message),
      })
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function handleQualify() {
    if (!form.message.trim()) {
      toast.error('Escreva a mensagem do lead.')
      return
    }
    setBusy(true)
    setLastReply(null)
    try {
      const res = await sendLeadMessage({
        name: form.name || undefined,
        whatsapp: form.whatsapp || undefined,
        message: form.message,
        source: 'SDR INTELIGENTE',
      })
      if (!res.success) {
        toast.error('SDR não respondeu', { description: res.message })
        return
      }
      setLastReply({ reply: res.ai_response, analysis: res.analysis })
      toast.success('Resposta gerada pelo SDR', {
        description: `Score ${res.lead.score} · ${res.lead.qualified ? 'Lead qualificado!' : 'Ainda não qualificado'}`,
      })
      setForm({ name: '', whatsapp: '', message: '' })
      await load()
    } catch (err) {
      toast.error('Erro ao qualificar', { description: String((err as Error).message) })
    } finally {
      setBusy(false)
    }
  }

  const qualifiedCount = leads.filter((l) => l.qualified).length

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Inteligência"
        title="SDR Inteligente"
        description="Qualificação automática de leads: pontuação, resposta de IA, follow-up e transição para cliente."
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="card-hover">
          <CardHeader>
            <CardTitle className="text-sm font-medium text-muted-foreground">
              Simular um lead entrante
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="sdr-name">Nome do lead</Label>
                <Input
                  id="sdr-name"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="João Pereira"
                  autoComplete="off"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="sdr-wpp">WhatsApp</Label>
                <Input
                  id="sdr-wpp"
                  value={form.whatsapp}
                  onChange={(e) => setForm({ ...form, whatsapp: e.target.value })}
                  placeholder="Número com DDI e DDD"
                  inputMode="numeric"
                  autoComplete="off"
                />
              </div>
            </div>
            <div className="space-y-2">
              <Label htmlFor="sdr-msg">Mensagem do lead *</Label>
              <Textarea
                id="sdr-msg"
                rows={3}
                value={form.message}
                onChange={(e) => setForm({ ...form, message: e.target.value })}
                placeholder="Ex.: Boa tarde! Vi o anúncio de vocês. Quero IPTV com 2 telas e futebol. Quanto sai o mensal?"
              />
            </div>
            <Button onClick={handleQualify} disabled={busy} className="btn-bold">
              {busy ? 'SDR analisando…' : 'Enviar ao SDR'}
            </Button>

            {lastReply && (
              <div className="space-y-3 rounded-xl border border-primary/20 bg-primary/5 p-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-primary">
                    Resposta do SDR
                  </p>
                  <p className="mt-1 text-sm whitespace-pre-wrap">{lastReply.reply}</p>
                </div>
                {lastReply.analysis && (
                  <div className="flex flex-wrap items-center gap-2 border-t border-primary/10 pt-3">
                    <Badge variant="outline" className="border-white/10 text-muted-foreground">
                      score {lastReply.analysis.score ?? '—'}
                    </Badge>
                    <Badge
                      variant="outline"
                      className={cn(
                        lastReply.analysis.qualified
                          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                          : 'border-amber-500/30 bg-amber-500/10 text-amber-400',
                      )}
                    >
                      {lastReply.analysis.qualified ? 'qualificado' : 'em qualificação'}
                    </Badge>
                    {lastReply.analysis.next_followup_at && (
                      <Badge variant="outline" className="border-white/15 text-foreground">
                        follow-up{' '}
                        {new Date(lastReply.analysis.next_followup_at).toLocaleString('pt-BR')}
                      </Badge>
                    )}
                    {lastReply.analysis.summary && (
                      <p className="w-full text-xs text-muted-foreground">
                        {lastReply.analysis.summary}
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="card-hover">
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">
              Leads qualificados
            </CardTitle>
            <Badge className="border-primary/30 bg-primary/15 text-primary">
              {qualifiedCount}/{leads.length}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-2">
            {loading && <Skeleton className="h-24" />}
            {!loading && leads.length === 0 && (
              <p className="py-6 text-center text-sm text-muted-foreground">
                Nenhum lead ainda. Envie a primeira mensagem acima.
              </p>
            )}
            {leads.slice(0, 6).map((l) => {
              const stage = LEAD_STAGES.find((s) => s.key === l.stage)
              return (
                <div
                  key={l.id}
                  className="flex items-center justify-between rounded-xl border border-border/70 bg-muted/30 px-3 py-2 transition-colors hover:border-primary/30"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{l.name}</p>
                    <p className="truncate text-xs text-muted-foreground">
                      {l.whatsapp || l.email || '—'}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <Badge variant="outline" className="border-white/10 text-muted-foreground">
                      {stage?.label || l.stage}
                    </Badge>
                    <Badge
                      variant="outline"
                      className={cn(
                        l.qualified
                          ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                          : 'border-zinc-500/30 bg-zinc-500/10 text-zinc-400',
                      )}
                    >
                      {l.score}
                    </Badge>
                  </div>
                </div>
              )
            })}
          </CardContent>
        </Card>
      </div>

      <Card className="card-hover">
        <CardHeader>
          <CardTitle className="text-sm font-medium text-muted-foreground">
            Histórico de qualificações
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {loading && <Skeleton className="h-16" />}
          {!loading && logs.length === 0 && (
            <p className="py-6 text-center text-sm text-muted-foreground">
              Nenhuma qualificação registrada ainda.
            </p>
          )}
          {logs.map((log) => (
            <div key={log.id} className="rounded-lg border border-white/5 bg-white/[0.03] p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="font-medium text-foreground">{log.contact}</span>
                <span>{new Date(log.created).toLocaleString('pt-BR')}</span>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                <Badge variant="outline" className="border-white/10 text-muted-foreground">
                  score {log.score}
                </Badge>
                <Badge
                  variant="outline"
                  className={cn(
                    log.qualified
                      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                      : 'border-zinc-500/30 bg-zinc-500/10 text-zinc-400',
                  )}
                >
                  {log.qualified ? 'qualificado' : 'não qualificado'}
                </Badge>
                {log.next_followup_at && (
                  <Badge variant="outline" className="border-white/15 text-foreground">
                    follow-up {new Date(log.next_followup_at).toLocaleString('pt-BR')}
                  </Badge>
                )}
              </div>
              {log.summary && <p className="mt-2 text-xs text-muted-foreground">{log.summary}</p>}
              <p className="mt-2 rounded-lg bg-primary/10 p-2 text-sm text-foreground whitespace-pre-wrap">
                {log.ai_response}
              </p>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
