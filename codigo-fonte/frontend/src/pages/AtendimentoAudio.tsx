import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'
import { PageHeader } from '@/components/PageHeader'
import { AGENT_SLUGS } from '@/types/ai'
import { getMotors, sendAudioMessage, type AudioReply } from '@/services/ai'

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = String(reader.result || '')
      resolve(result.split(',')[1] || '')
    }
    reader.onerror = () => reject(new Error('Não foi possível ler o arquivo de áudio.'))
    reader.readAsDataURL(file)
  })
}

export default function AtendimentoAudio() {
  const [configured, setConfigured] = useState<boolean | null>(null)
  const [audioReply, setAudioReply] = useState(false)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<AudioReply | null>(null)
  const [agent, setAgent] = useState<string>('vendas-atendente')
  const audioRef = useRef<HTMLAudioElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    getMotors()
      .then((m) => setConfigured(m.audio_reply_enabled))
      .catch(() => setConfigured(false))
  }, [])

  const handleFile = useCallback(
    async (file: File) => {
      setBusy(true)
      setResult(null)
      try {
        const base64 = await fileToBase64(file)
        const res = await sendAudioMessage({
          audio_base64: base64,
          agent_slug: agent,
          reply_as_audio: audioReply,
        })
        setResult(res)
        if (res.success) {
          toast.success('Áudio transcrito e respondido pela IA')
          if (res.audio_base64 && audioRef.current) {
            audioRef.current.src = 'data:audio/mpeg;base64,' + res.audio_base64
            audioRef.current.play().catch(() => {})
          }
        } else {
          toast.error('Falha no atendimento por áudio', { description: res.message })
        }
      } catch (err) {
        toast.error('Erro ao processar o áudio', { description: String((err as Error).message) })
      } finally {
        setBusy(false)
      }
    },
    [agent, audioReply],
  )

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Atendimento"
        title="Atendimento por Áudio"
        description="Envie um áudio, o agente transcreve (ElevenLabs), entende e responde por texto — ou por voz, se você pedir."
      />

      {configured === false && (
        <Card className="border-amber-500/30 bg-amber-500/5">
          <CardContent className="pt-4 text-sm text-amber-300">
            O atendimento por áudio usa a chave ElevenLabs do servidor. Se as mensagens falharem,
            confirme em <span className="font-semibold">Motores IA → Salvar</span> que a integração
            de áudio está ativa.
          </CardContent>
        </Card>
      )}

      <Card className="rounded-2xl border-border/70 bg-card">
        <CardHeader>
          <CardTitle className="text-sm font-medium text-muted-foreground">
            Novo atendimento por áudio
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="audio-agent">Agente que responde</Label>
              <select
                id="audio-agent"
                value={agent}
                onChange={(e) => setAgent(e.target.value)}
                className="w-full rounded-md border border-white/10 bg-zinc-900 px-3 py-2 text-sm"
              >
                {AGENT_SLUGS.map((a) => (
                  <option key={a.slug} value={a.slug}>
                    {a.label}
                  </option>
                ))}
              </select>
            </div>
            <label className="flex items-center gap-2 self-end text-sm">
              <input
                type="checkbox"
                checked={audioReply}
                onChange={(e) => setAudioReply(e.target.checked)}
                className="h-4 w-4 accent-amber-500"
              />
              Responder também por áudio (voz)
            </label>
          </div>

          <div
            className={cn(
              'flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-border p-8 text-center transition-colors',
              'hover:border-primary/40 hover:bg-primary/5',
            )}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              const f = e.dataTransfer.files?.[0]
              if (f) handleFile(f)
            }}
          >
            <input
              ref={fileRef}
              type="file"
              accept="audio/*"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) handleFile(f)
              }}
            />
            <p className="text-sm text-muted-foreground">
              Arraste um arquivo de áudio aqui (ogg, mp3, m4a, webm) ou
            </p>
            <Button
              className="btn-bold mt-3"
              disabled={busy}
              onClick={() => fileRef.current?.click()}
            >
              {busy ? 'Processando…' : 'Escolher áudio'}
            </Button>
            {busy && (
              <p className="mt-2 text-xs text-primary">Transcrevendo e consultando o agente…</p>
            )}
          </div>

          {result && result.success && (
            <div className="space-y-3 rounded-xl border border-white/10 bg-white/5 p-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Transcrição
                </p>
                <p className="mt-1 text-sm">{result.transcript}</p>
              </div>
              <div className="border-t border-white/5 pt-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Resposta do agente (
                  {AGENT_SLUGS.find((a) => a.slug === result.agent_slug)?.label ||
                    result.agent_slug}
                  )
                </p>
                <p className="mt-1 text-sm whitespace-pre-wrap">{result.response}</p>
              </div>
              {result.audio_base64 && (
                <audio ref={audioRef} controls className="w-full">
                  <source type="audio/mpeg" />
                </audio>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
