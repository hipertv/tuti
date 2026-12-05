import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import { PageHeader } from '@/components/PageHeader'
import { KpiCard } from '@/components/KpiCard'
import { DollarSign, Target, UserPlus, Users } from 'lucide-react'
import { LEAD_STAGES, type CrmLead, type LeadInteraction } from '@/types/ai'
import { convertLead, getLeadInteractions, getLeads, sendLeadMessage } from '@/services/crm'

const STAGE_COL: Record<string, string> = {
  NOVO: 'border-t-sky-400',
  CONTATO: 'border-t-violet-400',
  PROPOSTA: 'border-t-fuchsia-400',
  NEGOCIACAO: 'border-t-amber-400',
  GANHO: 'border-t-lime-400',
  PERDIDO: 'border-t-rose-400',
}

const emptyForm = {
  name: '',
  whatsapp: '',
  email: '',
  interest_plan: '',
  estimated_value: '',
  message: '',
}

export default function Crm() {
  const formRef = useRef<HTMLDivElement>(null)
  const [leads, setLeads] = useState<CrmLead[]>([])
  const [loading, setLoading] = useState(true)
  const [form, setForm] = useState(emptyForm)
  const [sending, setSending] = useState(false)
  const [detail, setDetail] = useState<CrmLead | null>(null)
  const [interactions, setInteractions] = useState<LeadInteraction[]>([])
  const [convertOpen, setConvertOpen] = useState(false)
  const [convertForm, setConvertForm] = useState({ username: '', password: '' })
  const [converting, setConverting] = useState(false)

  const load = useCallback(async () => {
    try {
      setLeads(await getLeads())
    } catch (err) {
      toast.error('Não foi possível carregar os leads', {
        description: String((err as Error).message),
      })
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const openDetail = async (lead: CrmLead) => {
    setDetail(lead)
    try {
      setInteractions(await getLeadInteractions(lead.id))
    } catch {
      setInteractions([])
    }
  }

  async function handleCreateLead() {
    if (!form.name.trim() || !form.message.trim()) {
      toast.error('Preencha ao menos o nome e a mensagem do lead.')
      return
    }
    setSending(true)
    try {
      const res = await sendLeadMessage({
        name: form.name,
        whatsapp: form.whatsapp,
        email: form.email,
        interest_plan: form.interest_plan,
        estimated_value: form.estimated_value ? parseFloat(form.estimated_value) : undefined,
        message: form.message,
        source: 'CRM',
      })
      if (!res.success) {
        toast.error('SDR não respondeu', { description: res.message })
        await load()
        return
      }
      toast.success('Lead criado e respondido pelo SDR', {
        description: `Score ${res.lead.score} · ${res.lead.qualified ? 'Qualificado' : 'Em qualificação'}`,
      })
      setForm(emptyForm)
      await load()
    } catch (err) {
      toast.error('Erro ao criar o lead', { description: String((err as Error).message) })
    } finally {
      setSending(false)
    }
  }

  async function handleConvert() {
    if (!detail) return
    if (!convertForm.username.trim()) {
      toast.error('Informe o username do novo cliente.')
      return
    }
    setConverting(true)
    try {
      const res = await convertLead({
        lead_id: detail.id,
        username: convertForm.username,
        password: convertForm.password,
      })
      if (res.success) {
        toast.success(res.message)
        setConvertOpen(false)
        setDetail(null)
        await load()
      } else {
        toast.error('Não foi possível converter', { description: res.message })
      }
    } catch (err) {
      toast.error('Erro ao converter o lead', { description: String((err as Error).message) })
    } finally {
      setConverting(false)
    }
  }

  const openLeads = leads.filter((l) => l.stage !== 'GANHO' && l.stage !== 'PERDIDO')
  const funnelValue = openLeads.reduce((acc, l) => acc + (l.estimated_value || 0), 0)
  const won = leads.filter((l) => l.stage === 'GANHO').length
  const conversionPct = leads.length > 0 ? Math.round((won / leads.length) * 100) : 0
  const followups = leads.filter(
    (l) => l.next_followup_at && l.stage !== 'GANHO' && l.stage !== 'PERDIDO',
  )

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Comercial & IA"
        title="CRM"
        description="Leads qualificados pelo SDR de IA, com histórico de interações e conversão em cliente."
        actions={
          <Button
            variant="outline"
            size="sm"
            className="rounded-xl font-semibold"
            onClick={() => formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })}
          >
            <UserPlus className="size-4" aria-hidden="true" />
            Novo Lead
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <KpiCard
          label="Leads no funil"
          value={openLeads.length}
          hint={`${leads.length} lead(s) no total`}
          icon={<Users className="size-5" />}
        />
        <KpiCard
          label="Valor no funil"
          value={`R$ ${funnelValue.toFixed(2).replace('.', ',')}`}
          hint="Soma dos valores estimados em aberto"
          icon={<DollarSign className="size-5" />}
        />
        <KpiCard
          label="Taxa de conversão"
          value={`${conversionPct}%`}
          hint={`${won} ganho(s) de ${leads.length} lead(s)`}
          icon={<Target className="size-5" />}
        />
      </div>

      <div ref={formRef}>
        <Card className="card-hover">
          <CardHeader>
            <CardTitle className="text-sm font-medium text-muted-foreground">
              Novo lead (resposta automática do SDR)
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="space-y-2">
                <Label htmlFor="lead-name">Nome *</Label>
                <Input
                  id="lead-name"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="Nome do contato"
                  autoComplete="off"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="lead-wpp">WhatsApp</Label>
                <Input
                  id="lead-wpp"
                  value={form.whatsapp}
                  onChange={(e) => setForm({ ...form, whatsapp: e.target.value })}
                  placeholder="Número com DDI e DDD"
                  inputMode="numeric"
                  autoComplete="off"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="lead-email">E-mail</Label>
                <Input
                  id="lead-email"
                  type="email"
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  placeholder="E-mail do contato"
                  autoComplete="email"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="lead-value">Valor estimado (R$)</Label>
                <Input
                  id="lead-value"
                  type="number"
                  min="0"
                  step="0.01"
                  value={form.estimated_value}
                  onChange={(e) => setForm({ ...form, estimated_value: e.target.value })}
                  placeholder="35.00"
                  autoComplete="off"
                />
              </div>
            </div>
            <div className="space-y-2">
              <Label htmlFor="lead-msg">Mensagem do lead *</Label>
              <Textarea
                id="lead-msg"
                rows={2}
                value={form.message}
                onChange={(e) => setForm({ ...form, message: e.target.value })}
                placeholder="Ex.: Oi, quero um plano com 2 telas pra minha família. Quanto fica?"
              />
            </div>
            <Button onClick={handleCreateLead} disabled={sending} className="btn-bold">
              {sending ? 'Qualificando com IA…' : 'Criar lead e qualificar'}
            </Button>
          </CardContent>
        </Card>
      </div>

      {followups.length > 0 && (
        <Card className="border-amber-500/30 bg-amber-500/5">
          <CardContent className="pt-4">
            <p className="text-sm font-semibold text-amber-300">Follow-ups agendados pelo SDR</p>
            <ul className="mt-2 space-y-1 text-sm text-amber-100/80">
              {followups.slice(0, 5).map((l) => (
                <li key={l.id}>
                  • {l.name} — {new Date(l.next_followup_at).toLocaleString('pt-BR')}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
        {LEAD_STAGES.map((stage) => {
          const stageLeads = leads.filter((l) => l.stage === stage.key)
          return (
            <div
              key={stage.key}
              className={cn(
                'rounded-xl border border-white/10 border-t-2 bg-white/[0.02] p-3',
                STAGE_COL[stage.key],
              )}
            >
              <div className="mb-3 flex items-center justify-between">
                <h3 className={cn('text-sm font-semibold', stage.accent)}>{stage.label}</h3>
                <Badge variant="outline" className="border-white/10 text-muted-foreground">
                  {stageLeads.length}
                </Badge>
              </div>
              <div className="space-y-2">
                {loading && <Skeleton className="h-16" />}
                {!loading && stageLeads.length === 0 && (
                  <p className="py-4 text-center text-xs text-muted-foreground">Nenhum lead</p>
                )}
                {stageLeads.map((l) => (
                  <button
                    key={l.id}
                    onClick={() => openDetail(l)}
                    className="w-full rounded-lg border border-white/5 bg-white/5 p-3 text-left transition-colors hover:border-orange-500/40 hover:bg-white/10"
                  >
                    <p className="truncate text-sm font-medium">{l.name}</p>
                    <p className="mt-0.5 truncate text-xs text-muted-foreground">
                      {l.interest_plan || l.whatsapp || l.email}
                    </p>
                    <div className="mt-2 flex items-center gap-1.5">
                      <Badge
                        variant="outline"
                        className={cn(
                          l.score >= 70
                            ? 'border-lime-500/30 bg-lime-500/10 text-lime-400'
                            : l.score >= 40
                              ? 'border-amber-500/30 bg-amber-500/10 text-amber-400'
                              : 'border-zinc-500/30 bg-zinc-500/10 text-zinc-400',
                        )}
                      >
                        score {l.score}
                      </Badge>
                      {l.qualified && (
                        <Badge className="border-orange-500/30 bg-orange-500/15 text-orange-400">
                          SDR ✓
                        </Badge>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )
        })}
      </div>

      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)}>
        <DialogContent className="max-w-lg">
          {detail && (
            <>
              <DialogHeader>
                <DialogTitle>{detail.name}</DialogTitle>
                <DialogDescription>
                  {detail.interest_plan || 'Sem plano definido'} · score {detail.score} ·{' '}
                  {detail.qualified ? 'qualificado pelo SDR' : 'em qualificação'}
                </DialogDescription>
              </DialogHeader>
              <div className="max-h-[320px] space-y-2 overflow-y-auto rounded-xl border border-white/10 bg-white/[0.03] p-3">
                {interactions.length === 0 && (
                  <p className="py-6 text-center text-sm text-muted-foreground">
                    Sem interações registradas.
                  </p>
                )}
                {interactions.map((i) => (
                  <div
                    key={i.id}
                    className={cn(
                      'rounded-lg px-3 py-2 text-sm',
                      i.direction === 'IN' ? 'bg-white/5' : 'bg-orange-500/10 text-orange-100',
                    )}
                  >
                    <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
                      <span>
                        {i.direction === 'IN' ? i.author || 'Lead' : i.author || 'SDR'} · {i.kind}
                      </span>
                      <span>{new Date(i.created).toLocaleString('pt-BR')}</span>
                    </div>
                    <p className="whitespace-pre-wrap">{i.content}</p>
                  </div>
                ))}
              </div>
              {detail.stage === 'GANHO' && !detail.converted_client_id && (
                <DialogFooter>
                  <Button className="btn-bold" onClick={() => setConvertOpen(true)}>
                    Converter em cliente
                  </Button>
                </DialogFooter>
              )}
            </>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={convertOpen} onOpenChange={setConvertOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Converter lead em cliente</DialogTitle>
            <DialogDescription>
              O cliente será criado em trial com os dados do lead {detail?.name}.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="conv-user">Username de acesso *</Label>
              <Input
                id="conv-user"
                value={convertForm.username}
                onChange={(e) => setConvertForm({ ...convertForm, username: e.target.value })}
                placeholder="maria.souza"
                autoComplete="off"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="conv-pass">Senha</Label>
              <Input
                id="conv-pass"
                type="password"
                value={convertForm.password}
                onChange={(e) => setConvertForm({ ...convertForm, password: e.target.value })}
                placeholder="Deixe vazio para usar o username"
                autoComplete="new-password"
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConvertOpen(false)}>
              Cancelar
            </Button>
            <Button onClick={handleConvert} disabled={converting} className="btn-bold">
              {converting ? 'Convertendo…' : 'Converter'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
