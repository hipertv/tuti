import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Loader2, MessageSquareText } from 'lucide-react'
import {
  BILLING_TRIGGER_LABELS,
  getBillingTemplates,
  updateBillingTemplate,
  type BillingTemplate,
} from '@/services/billingAutomation'

const VARIABLES = ['{{nome}}', '{{plano}}', '{{vencimento}}', '{{valor}}']

/** Editor dos 4 modelos de mensagem de cobrança automática (Configurações). */
export function BillingTemplatesEditor() {
  const [templates, setTemplates] = useState<BillingTemplate[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    load()
  }, [])

  async function load() {
    setLoading(true)
    try {
      setTemplates(await getBillingTemplates())
    } catch (err: any) {
      toast.error('Erro ao carregar modelos: ' + (err?.message || 'Falha'))
    } finally {
      setLoading(false)
    }
  }

  function patchLocal(id: string, data: Partial<BillingTemplate>) {
    setTemplates((prev) => prev.map((t) => (t.id === id ? { ...t, ...data } : t)))
  }

  async function save(t: BillingTemplate) {
    try {
      const updated = await updateBillingTemplate(t.id, {
        title: t.title,
        body: t.body,
        active: t.active,
      })
      patchLocal(t.id, updated)
      toast.success('Modelo salvo: ' + BILLING_TRIGGER_LABELS[t.trigger])
    } catch (err: any) {
      toast.error('Erro ao salvar modelo: ' + (err?.message || 'Falha'))
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-lg flex items-center gap-2">
          <MessageSquareText className="size-5 text-cyan-400" aria-hidden="true" />
          Mensagens de cobrança automática
        </CardTitle>
        <CardDescription>
          Modelos enviados automaticamente pelo WhatsApp (Evolution API) nos 4 gatilhos. Variáveis
          disponíveis: {VARIABLES.join(', ')}.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {loading && (
          <p className="text-sm text-muted-foreground flex items-center gap-2">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" /> Carregando modelos…
          </p>
        )}
        {!loading && templates.length === 0 && (
          <p className="text-sm text-muted-foreground">Nenhum modelo encontrado.</p>
        )}
        {templates.map((t) => {
          const idBase = 'tpl-' + t.id
          return (
            <form
              key={t.id}
              className="space-y-3 rounded-lg border p-4"
              onSubmit={(e) => {
                e.preventDefault()
                save(t)
              }}
            >
              <div className="flex items-center justify-between gap-4">
                <h3 className="text-sm font-semibold">{BILLING_TRIGGER_LABELS[t.trigger]}</h3>
                <div className="flex items-center gap-2">
                  <Switch
                    id={idBase + '-active'}
                    checked={t.active}
                    onCheckedChange={(v) => patchLocal(t.id, { active: v })}
                  />
                  <Label htmlFor={idBase + '-active'} className="text-xs">
                    Ativo
                  </Label>
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor={idBase + '-title'}>Título</Label>
                <Input
                  id={idBase + '-title'}
                  autoComplete="off"
                  value={t.title}
                  onChange={(e) => patchLocal(t.id, { title: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor={idBase + '-body'}>Mensagem</Label>
                <Textarea
                  id={idBase + '-body'}
                  rows={3}
                  value={t.body}
                  onChange={(e) => patchLocal(t.id, { body: e.target.value })}
                />
              </div>
              <div className="flex justify-end">
                <Button type="submit" size="sm">
                  Salvar modelo
                </Button>
              </div>
            </form>
          )
        })}
      </CardContent>
    </Card>
  )
}
