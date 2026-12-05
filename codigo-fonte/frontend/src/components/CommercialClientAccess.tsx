import {
  useEffect,
  useRef,
  useState
} from 'react'

import {
  Copy,
  CheckCircle2,
  Loader2,
  RefreshCw,
  ShieldCheck,
  FileText,
  Eye
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { toast } from 'sonner'

import {
  recoverClientAccess,
  currentAccessOwner,
  subscribeAccessSession,
  type ClientAccessResponse
} from '@/services/xuiClientAccess'

import {
  formatAccessMessage
} from '@/services/xuiAccessMessage'

import {
  formatXuiClientExpiry,
  type XuiNativeClient
} from '@/services/xuiClients'

interface Props {

  client: XuiNativeClient

}

export default function CommercialClientAccess({
  client
}: Props) {

  const [access, setAccess] =
    useState<ClientAccessResponse | null>(null)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [copied, setCopied] = useState(false)

  const generation = useRef(0)

  const busy = useRef(false)

  const owner = currentAccessOwner()

  useEffect(() => {

    const version = ++generation.current

    let alive = true

    const valid = () =>
      alive &&
      generation.current === version &&
      currentAccessOwner() === owner

    setAccess(null)
    setError('')
    setCopied(false)
    setLoading(true)

    busy.current = true

    const unsubscribe =
      subscribeAccessSession(() => {

        if (currentAccessOwner() !== owner) {

          ++generation.current

          setAccess(null)
          setLoading(false)
          setCopied(false)

          setError(
            'Sua sessão foi alterada. Abra os detalhes novamente.'
          )

        }

      })

    async function load() {

      try {

        const result =
          await recoverClientAccess(client.id)

        if (!valid()) return

        if (
          result.remoteLineId !== client.remoteLineId ||
          result.username !== client.username
        ) {

          throw new Error(
            'Não foi possível confirmar este cadastro.'
          )

        }

        setAccess(result)

      } catch (err) {

        if (!valid()) return

        setError(
          err instanceof Error
            ? err.message
            : 'Não foi possível recuperar o acesso.'
        )

      } finally {

        if (valid()) {

          busy.current = false
          setLoading(false)

        }

      }

    }

    void load()

    return () => {

      alive = false

      ++generation.current

      busy.current = false

      unsubscribe()

    }

  }, [
    client.id,
    client.remoteLineId,
    client.username,
    owner,
    reload
  ])

  async function copyMessage() {

    if (
      !access ||
      !owner ||
      currentAccessOwner() !== owner
    ) return

    try {

      await navigator.clipboard.writeText(
        formatAccessMessage(access)
      )

      if (
        currentAccessOwner() !== owner
      ) return

      setCopied(true)

      toast.success(
        'Mensagem copiada com sucesso.'
      )

    } catch {

      toast.error(
        'Não foi possível copiar. Selecione a mensagem manualmente.'
      )

    }

  }

  function refresh() {

    if (busy.current || loading) return

    setAccess(null)
    setCopied(false)
    setLoading(true)
    setReload(value => value + 1)

  }

  if (loading) {

    return (

      <div
        role="status"
        className="flex flex-col items-center justify-center gap-4 rounded-2xl border bg-muted/20 px-5 py-8 text-center"
      >

        <div className="flex size-16 items-center justify-center rounded-2xl bg-amber-500/10">

          <Loader2 className="size-8 animate-spin text-amber-500" />

        </div>

        <div>

          <h3 className="font-semibold">
            Preparando seus dados de acesso
          </h3>

          <p className="mt-2 text-sm text-muted-foreground">
            Estamos conferindo as informações.
            Aguarde um instante.
          </p>

        </div>

      </div>

    )

  }

  if (error || !access) {

    return (

      <div className="space-y-3 rounded-xl border p-4">

        <div className="flex items-center gap-2 font-medium">

          <Eye className="size-4" />

          Dados de acesso

        </div>

        <p
          role="alert"
          className="text-sm text-muted-foreground"
        >

          {error || 'Dados indisponíveis no momento.'}

        </p>

        <Button
          variant="outline"
          className="w-full gap-2"
          onClick={refresh}
        >

          <RefreshCw className="size-4" />

          Tentar novamente

        </Button>

      </div>

    )

  }

  const status =
    !access.enabled || !access.adminEnabled
      ? 'Acesso desativado'
      : access.expiresAt <= Date.now() / 1000
        ? 'Acesso vencido'
        : access.isTrial
          ? 'Teste disponível'
          : 'Assinatura ativa'

  const active =
    access.enabled &&
    access.adminEnabled &&
    access.expiresAt > Date.now() / 1000

  return (

    <section className="space-y-4">

      <div className="rounded-2xl border border-amber-500/20 bg-amber-500/5 p-4">

        <div className="flex items-center gap-3">

          <div className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-amber-500/10">

            <ShieldCheck className="size-6 text-amber-500" />

          </div>

          <div>

            <h3 className="font-semibold">

              Dados de acesso

            </h3>

            <p className={
              active
                ? 'text-sm text-emerald-500'
                : 'text-sm text-muted-foreground'
            }>

              {status}

            </p>

          </div>

        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 text-sm">

          <div>

            <p className="text-xs text-muted-foreground">
              Plano atual
            </p>

            <p className="font-medium break-words">
              {access.planName}
            </p>

          </div>

          <div>

            <p className="text-xs text-muted-foreground">
              Conexões
            </p>

            <p className="font-medium">
              {access.connections}
            </p>

          </div>

          <div className="col-span-2">

            <p className="text-xs text-muted-foreground">
              Vencimento
            </p>

            <p className="font-medium">
              {formatXuiClientExpiry(access.expiresAt)}
            </p>

          </div>

        </div>

      </div>

      <div className="space-y-2">

        <div className="flex items-center gap-2">

          <FileText className="size-4 text-amber-500" />

          <span className="text-sm font-medium">

            Mensagem completa de acesso

          </span>

        </div>

        <textarea
          readOnly
          autoComplete="off"
          spellCheck={false}
          aria-label="Mensagem completa de acesso"
          value={formatAccessMessage(access)}
          className="min-h-[220px] w-full resize-y rounded-xl border bg-background p-4 text-sm leading-relaxed"
        />

      </div>

      <Button
        className="h-11 w-full gap-2 rounded-xl bg-amber-500 font-semibold text-black hover:bg-amber-400"
        onClick={copyMessage}
      >

        {copied
          ? <CheckCircle2 className="size-4" />
          : <Copy className="size-4" />}

        {copied
          ? 'Mensagem copiada'
          : 'Copiar mensagem completa'}

      </Button>

      <Button
        variant="outline"
        className="w-full gap-2 rounded-xl"
        onClick={refresh}
      >

        <RefreshCw className="size-4" />

        Atualizar dados de acesso

      </Button>

      <p className="text-center text-xs text-muted-foreground">

        Consultar ou copiar os dados não altera sua assinatura.

      </p>

    </section>

  )

}
