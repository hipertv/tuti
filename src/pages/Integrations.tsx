// Integrações do Gestor XUI — dois estados explícitos, nada simulado:
// - "aguardando credencial": módulo implementado, falta a credencial real do dono.
// - "recurso futuro": módulo planejado, sem implementação nesta fase (Telegram, IA, SDR, ElevenLabs e campanhas).
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'

type Status = 'aguardando credencial' | 'recurso futuro'

interface Item {
  name: string
  desc: string
  detailLabel: string
  detail: string
  note: string
  status: Status
}

const items: Item[] = [
  {
    name: 'WhatsApp / Evolution API',
    desc: 'Envio de mensagens, notificações de vencimento e cobranças automáticas.',
    detailLabel: 'Aguardando credencial',
    detail: 'Requer URL da instância Evolution e chave de API.',
    note: 'Adaptador pronto em pocketbase/hooks/gestor_xui.pb.js (rotas /backend/v1/integrations/whatsapp).',
    status: 'aguardando credencial',
  },
  {
    name: 'Mercado Pago',
    desc: 'Geração de cobranças Pix/boleto e baixa automática de pagamentos.',
    detailLabel: 'Aguardando credencial',
    detail: 'Requer access token do Mercado Pago (produção ou sandbox).',
    note: 'Contrato: criar cobrança → receber webhook → liberar créditos.',
    status: 'aguardando credencial',
  },
  {
    name: 'InfinitePay',
    desc: 'Link de pagamento e confirmação de crédito automático.',
    detailLabel: 'Aguardando credencial',
    detail: 'Requer credencial de API da InfinitePay.',
    note: 'Contrato: criar cobrança → webhook de confirmação.',
    status: 'aguardando credencial',
  },
  {
    name: 'PagGP',
    desc: 'Pagamentos instantâneos para renovação de planos.',
    detailLabel: 'Aguardando credencial',
    detail: 'Requer credencial de API do PagGP.',
    note: 'Contrato: criar cobrança → webhook → renovação automática.',
    status: 'aguardando credencial',
  },
  {
    name: 'Telegram',
    desc: 'Notificações de eventos e alertas para o administrador e revendedores.',
    detailLabel: 'Recurso futuro',
    detail:
      'Contrato do adaptador definido (enviar mensagem por chat id); implementação fica para fase futura.',
    note: 'Requer token de bot do Telegram quando ativado.',
    status: 'recurso futuro',
  },
  {
    name: 'IA / CRM / SDR',
    desc: 'Assistente de vendas e atendimento automático.',
    detailLabel: 'Recurso futuro',
    detail:
      'Estrutura de agente já disponível no backend ($ai.agents); ativação fica para fase futura.',
    note: 'Requer chave configurada de provedor de IA quando ativado.',
    status: 'recurso futuro',
  },
  {
    name: 'ElevenLabs',
    desc: 'Voz sintética para mensagens de atendimento e campanhas.',
    detailLabel: 'Recurso futuro',
    detail: 'Sem adaptador implementado nesta fase; fica para fase futura.',
    note: 'Requer chave de API do ElevenLabs quando ativado.',
    status: 'recurso futuro',
  },
  {
    name: 'Campanhas',
    desc: 'Disparos em massa segmentados para clientes e revendedores.',
    detailLabel: 'Recurso futuro',
    detail: 'Sem adaptador implementado nesta fase; fica para fase futura.',
    note: 'Depende dos módulos de mensagem (WhatsApp/Telegram) quando ativado.',
    status: 'recurso futuro',
  },
]

const Integrations = () => (
  <div className="space-y-4">
    <div>
      <h2 className="text-2xl font-bold">Integrações</h2>
      <p className="text-sm text-muted-foreground">
        Nenhuma integração é simulada: "aguardando credencial" significa módulo pronto esperando a
        chave real; "recurso futuro" significa módulo planejado, ainda sem implementação.
      </p>
    </div>
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <Card
          key={item.name}
          className={
            item.status === 'aguardando credencial'
              ? 'border-destructive/40 motion-safe:animate-fade-in-up'
              : 'border-border/60 opacity-90 motion-safe:animate-fade-in-up'
          }
        >
          <CardHeader className="pb-2">
            <div className="flex items-start justify-between gap-2">
              <CardTitle className="text-base">{item.name}</CardTitle>
              {item.status === 'aguardando credencial' ? (
                <Badge variant="destructive">aguardando credencial</Badge>
              ) : (
                <Badge variant="secondary">recurso futuro</Badge>
              )}
            </div>
            <CardDescription>{item.desc}</CardDescription>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground space-y-1">
            <p>
              <span className="font-medium text-foreground">{item.detailLabel}:</span> {item.detail}
            </p>
            <p>{item.note}</p>
          </CardContent>
        </Card>
      ))}
    </div>
  </div>
)

export default Integrations
