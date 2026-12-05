import { useEffect, useRef, useState } from 'react'

import {
  Copy,
  Loader2,
  MessageCircle,
  Send,
  RefreshCw
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { toast } from 'sonner'

import {
  currentAccessOwner,
  recoverClientAccess,
  subscribeAccessSession
} from '@/services/xuiClientAccess'

import {
  formatAccessMessage
} from '@/services/xuiAccessMessage'

import type {
  XuiNativeClient
} from '@/services/xuiClients'

interface Props {
  client: XuiNativeClient
  channel: 'whatsapp' | 'telegram'
}

export default function CommercialClientShare({
  client,
  channel
}: Props) {

  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [owner] = useState(currentAccessOwner)

  const sequence = useRef(0)
  const busy = useRef(false)

  useEffect(() => {

    const unsubscribe = subscribeAccessSession(() => {

      if (currentAccessOwner() !== owner) {

        sequence.current++
        busy.current = false

        setMessage('')
        setLoading(false)
        setError('Sua sessão foi alterada.')

      }

    })

    return () => {

      sequence.current++
      busy.current = false

      unsubscribe()

    }

  }, [owner])

  async function prepare() {

    if (
      busy.current ||
      !owner ||
      currentAccessOwner() !== owner
    ) return

    busy.current = true

    const request = ++sequence.current

    setLoading(true)
    setError('')
    setMessage('')

    try {

      const access = await recoverClientAccess(
        client.id
      )

      if (
        request !== sequence.current ||
        currentAccessOwner() !== owner
      ) return

      if (
        access.clientId !== client.id ||
        access.remoteLineId !== client.remoteLineId ||
        access.username !== client.username ||
        access.remoteVerified !== true
      ) {

        throw new Error(
          'Os dados foram alterados. Atualize o cadastro.'
        )

      }

      const text = formatAccessMessage(access)

      if (typeof text !== 'string' || !text.trim()) {

        throw new Error(
          'Mensagem de acesso indisponível.'
        )

      }

      setMessage(text)

    } catch (err) {

      if (request === sequence.current) {

        setError(
          err instanceof Error
            ? err.message
            : 'Não foi possível recuperar o acesso.'
        )

      }

    } finally {

      if (request === sequence.current) {

        busy.current = false
        setLoading(false)

      }

    }

  }

  async function copy() {

    if (
      !message ||
      currentAccessOwner() !== owner
    ) return

    try {

      await navigator.clipboard.writeText(message)

      toast.success('Mensagem copiada.')

    } catch {

      toast.error(
        'Não foi possível copiar a mensagem.'
      )

    }

  }

  function share() {

    if (
      !message ||
      currentAccessOwner() !== owner
    ) return

    const encoded = encodeURIComponent(message)

    let url: string

    if (channel === 'whatsapp') {

      const phone = client.whatsapp.replace(/\D/g, '')

      if (phone && !/^[1-9]\d{7,14}$/.test(phone)) {

        setError('WhatsApp inválido. Edite o cadastro.')

        return

      }

      url = `https://wa.me/${phone}?text=${encoded}`

    } else {

      url = `https://t.me/share/url?url=&text=${encoded}`

    }

    window.open(
      url,
      '_blank',
      'noopener,noreferrer'
    )

  }

  const Icon =
    channel === 'whatsapp'
      ? MessageCircle
      : Send

  const label =
    channel === 'whatsapp'
      ? 'WhatsApp'
      : 'Telegram'

  return (

    <div className="space-y-4">

      <div className="rounded-xl border border-border/70 bg-card p-4">

        <div className="flex items-center gap-3">

          <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">

            <Icon className="size-5" />

          </span>

          <div className="min-w-0">

            <p className="font-semibold">
              Compartilhar pelo {label}
            </p>

            <p className="break-all text-xs text-muted-foreground">
              {client.username}
            </p>

          </div>

        </div>

      </div>

      {error && (

        <p role="alert" className="text-sm text-red-400">
          {error}
        </p>

      )}

      {message ? (

        <>

          <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all rounded-xl border bg-muted/30 p-4 text-xs">
            {message}
          </pre>

          <p className="text-xs text-muted-foreground">
            Confira o destinatário antes de compartilhar.
          </p>

          <Button
            type="button"
            onClick={share}
            className={
              channel === 'whatsapp'
                ? 'w-full gap-2 bg-emerald-600 text-white hover:bg-emerald-500'
                : 'w-full gap-2 bg-sky-600 text-white hover:bg-sky-500'
            }
          >
            <Icon className="size-4" />
            Abrir {label}
          </Button>

          <Button
            type="button"
            variant="outline"
            onClick={copy}
            className="w-full gap-2"
          >
            <Copy className="size-4" />
            Copiar mensagem completa
          </Button>

        </>

      ) : (

        <Button
          type="button"
          disabled={loading || !owner}
          onClick={() => void prepare()}
          className="w-full gap-2 bg-amber-500 text-black hover:bg-amber-400"
        >

          {loading
            ? <Loader2 className="size-4 animate-spin" />
            : <RefreshCw className="size-4" />
          }

          {loading
            ? 'Recuperando acesso...'
            : 'Preparar mensagem'
          }

        </Button>

      )}

    </div>

  )

}
