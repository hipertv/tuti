import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { PageHeader } from '@/components/PageHeader'
import { cn } from '@/lib/utils'
import {
  getConversations,
  getMessages,
  markConversationRead,
  release,
  sendAgentMessage,
  sendHumanMessage,
  takeOver,
} from '@/services/atendimento'
import { AGENT_SLUGS, type AgentConversation, type AgentMessage } from '@/types/ai'

const AGENT_COLOR: Record<string, string> = {
  'vendas-atendente': 'border-orange-500/40 bg-orange-500/10 text-orange-400',
  'suporte-atendente': 'border-sky-500/40 bg-sky-500/10 text-sky-400',
  'financeiro-atendente': 'border-violet-500/40 bg-violet-500/10 text-violet-400',
}

const AGENT_LABEL: Record<string, string> = Object.fromEntries(
  AGENT_SLUGS.map((a) => [a.slug, a.label]),
)

const STATUS_LABEL: Record<string, string> = {
  OPEN: 'com IA',
  HANDOFF_HUMAN: 'humano',
  CLOSED: 'encerrada',
}

export default function Atendimento() {
  const [conversations, setConversations] = useState<AgentConversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [messages, setMessages] = useState<AgentMessage[]>([])
  const [loading, setLoading] = useState(true)
  const [loadingMsgs, setLoadingMsgs] = useState(false)
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [agentOverride, setAgentOverride] = useState<string>('')
  const bottomRef = useRef<HTMLDivElement>(null)

  const selected = conversations.find((c) => c.id === selectedId) || null

  const load = useCallback(async () => {
    try {
      const convs = await getConversations()
      setConversations(convs)
      setSelectedId((prev) =>
        prev && convs.some((c) => c.id === prev) ? prev : convs.length > 0 ? convs[0].id : null,
      )
    } catch (err) {
      toast.error('Não foi possível carregar as conversas', {
        description: String((err as Error).message),
      })
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const loadMessages = useCallback(async (conv: AgentConversation) => {
    setLoadingMsgs(true)
    try {
      setMessages(await getMessages(conv.id))
      if (conv.unread_count > 0) {
        await markConversationRead(conv.id)
        setConversations((prev) =>
          prev.map((c) => (c.id === conv.id ? { ...c, unread_count: 0 } : c)),
        )
      }
    } catch (err) {
      toast.error('Erro ao carregar mensagens', { description: String((err as Error).message) })
    } finally {
      setLoadingMsgs(false)
    }
  }, [])

  useEffect(() => {
    if (selected) loadMessages(selected)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function handleSend() {
    if (!selected || !draft.trim()) return
    setSending(true)
    try {
      if (selected.status === 'HANDOFF_HUMAN') {
        const msg = await sendHumanMessage({ conversation_id: selected.id, content: draft })
        setMessages((prev) => [...prev, msg])
      } else {
        const res = await sendAgentMessage({
          conversation_id: selected.id,
          agent_slug: agentOverride || undefined,
          message: draft,
        })
        if (!res.success) {
          toast.error('O agente não respondeu', { description: res.message })
        } else {
          const now = new Date().toISOString()
          setMessages((prev) => [
            ...prev,
            {
              id: 'tmp-' + now,
              conversation_id: res.conversation_id,
              role: 'user',
              content: draft,
              kind: 'TEXT',
              author_name: selected.contact_name || 'Contato',
              created: now,
            },
            {
              id: 'tmp-r-' + now,
              conversation_id: res.conversation_id,
              role: 'assistant',
              content: res.reply,
              kind: 'TEXT',
              author_name: res.agent_slug,
              created: now,
            },
          ])
          if (res.handoff) {
            toast.info('O agente transferiu a conversa para um humano')
          }
        }
      }
      setDraft('')
      await load()
    } catch (err) {
      toast.error('Erro ao enviar', { description: String((err as Error).message) })
    } finally {
      setSending(false)
    }
  }

  async function handleHandoff() {
    if (!selected) return
    setSending(true)
    try {
      await takeOver(selected.id)
      toast.success('Conversa assumida por um humano', {
        description: 'O agente de IA não responde mais até você liberar.',
      })
      await load()
    } catch (err) {
      toast.error('Erro no handoff', { description: String((err as Error).message) })
    } finally {
      setSending(false)
    }
  }

  async function handleRelease() {
    if (!selected) return
    setSending(true)
    try {
      await release(selected.id)
      toast.success('Agente de IA retomou a conversa')
      await load()
    } catch (err) {
      toast.error('Erro ao liberar', { description: String((err as Error).message) })
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Inteligência"
        title="Atendimento Multiagentes"
        description="Conversas roteadas entre os agentes de Vendas, Suporte e Financeiro, com memória por contato e handoff humano."
      />

      <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
        <Card className="h-fit">
          <div className="space-y-1 p-3">
            {loading && <Skeleton className="h-16" />}
            {!loading && conversations.length === 0 && (
              <p className="py-6 text-center text-sm text-muted-foreground">
                Nenhuma conversa ainda. Elas surgem quando um contato manda mensagem (webhook
                Evolution ou teste aqui).
              </p>
            )}
            {conversations.map((c) => (
              <button
                key={c.id}
                onClick={() => setSelectedId(c.id)}
                className={cn(
                  'w-full rounded-lg px-3 py-2 text-left transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  selectedId === c.id && 'nav-pill-active',
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="truncate text-sm font-medium">
                    {c.contact_name || c.contact_whatsapp || 'Contato'}
                  </p>
                  {c.status === 'HANDOFF_HUMAN' && (
                    <Badge className="border-primary/30 bg-primary/10 text-primary">humano</Badge>
                  )}
                </div>
                <div className="mt-1 flex items-center gap-1.5">
                  <Badge
                    variant="outline"
                    className={cn(
                      'text-[10px]',
                      AGENT_COLOR[c.agent_slug] || 'border-white/10 text-muted-foreground',
                    )}
                  >
                    {AGENT_LABEL[c.agent_slug] || c.agent_slug || 'auto'}
                  </Badge>
                  {c.unread_count > 0 && (
                    <Badge
                      variant="outline"
                      className="border-primary/30 bg-primary/10 text-primary"
                    >
                      {c.unread_count} nova{c.unread_count > 1 ? 's' : ''}
                    </Badge>
                  )}
                  <span className="text-[10px] text-muted-foreground">
                    {STATUS_LABEL[c.status] || c.status}
                  </span>
                </div>
              </button>
            ))}
          </div>
        </Card>

        <Card className="flex min-h-[480px] flex-col">
          {!selected ? (
            <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
              Selecione uma conversa à esquerda.
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between border-b border-white/10 p-3">
                <div>
                  <p className="text-sm font-semibold">
                    {selected.contact_name || selected.contact_whatsapp || 'Contato'}
                  </p>
                  <Badge
                    variant="outline"
                    className={cn('mt-1 text-[10px]', AGENT_COLOR[selected.agent_slug])}
                  >
                    {AGENT_LABEL[selected.agent_slug] || selected.agent_slug || 'auto'}
                  </Badge>
                </div>
                {selected.status === 'HANDOFF_HUMAN' ? (
                  <Button variant="outline" size="sm" onClick={handleRelease} disabled={sending}>
                    Liberar para IA
                  </Button>
                ) : (
                  <Button variant="outline" size="sm" onClick={handleHandoff} disabled={sending}>
                    Assumir (humano)
                  </Button>
                )}
              </div>

              <div className="flex-1 space-y-2 overflow-y-auto p-4">
                {loadingMsgs && <Skeleton className="h-24" />}
                {!loadingMsgs && messages.length === 0 && (
                  <p className="py-8 text-center text-sm text-muted-foreground">
                    Sem mensagens nesta conversa.
                  </p>
                )}
                {messages.map((m) => (
                  <div
                    key={m.id}
                    className={cn('flex', m.role === 'user' ? 'justify-start' : 'justify-end')}
                  >
                    <div
                      className={cn(
                        'max-w-[75%] rounded-xl px-3 py-2 text-sm',
                        m.role === 'user'
                          ? 'bg-white/5'
                          : 'bg-primary/20 text-foreground ring-1 ring-primary/30',
                      )}
                    >
                      <div className="mb-0.5 text-[10px] uppercase tracking-wide opacity-60">
                        {m.author_name || (m.role === 'user' ? 'contato' : 'agente')}
                      </div>
                      <p className="whitespace-pre-wrap">{m.content}</p>
                    </div>
                  </div>
                ))}
                <div ref={bottomRef} />
              </div>

              <div className="flex items-center gap-2 border-t border-white/10 p-3">
                <select
                  value={agentOverride}
                  onChange={(e) => setAgentOverride(e.target.value)}
                  className="rounded-md border border-white/10 bg-zinc-900 px-2 py-2 text-xs"
                  aria-label="Agente responsável"
                >
                  <option value="">automático</option>
                  {AGENT_SLUGS.map((a) => (
                    <option key={a.slug} value={a.slug}>
                      {a.label}
                    </option>
                  ))}
                </select>
                <Input
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault()
                      handleSend()
                    }
                  }}
                  placeholder={
                    selected.status === 'HANDOFF_HUMAN'
                      ? 'Mensagem do atendente humano…'
                      : 'Mensagem para o agente…'
                  }
                  aria-label="Mensagem"
                />
                <Button
                  onClick={handleSend}
                  disabled={sending || !draft.trim()}
                  className="btn-bold shrink-0"
                >
                  {sending ? '…' : 'Enviar'}
                </Button>
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  )
}
