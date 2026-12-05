import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import CommercialProcessing from '@/components/CommercialProcessing'
import { Loader2, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'

import {
  getXuiClient,
  type XuiNativeClient,
  type XuiRenewalOption
} from '@/services/xuiClients'

import {
  createRenewalRequestId,
  createRenewalTransport,
  renewalSessionOwner,
  confirmRenewal,
  dispatchRenewal,
  recoverRenewal,
  type RenewalRequest
} from '@/services/xuiRenewals'

interface Props {
  client: XuiNativeClient
  selected?: XuiRenewalOption
  disabled?: boolean
  onBusy: (busy: boolean) => void
  onUpdated: (client: XuiNativeClient) => void
}

export default function XuiRenewalExecute({
  client,
  selected,
  disabled,
  onBusy,
  onUpdated
}: Props) {

  const lock = useRef(false)

  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  function key(owner: string) {
    return `gestor-xui-renewal-v1:${owner}:${client.id}`
  }

  function readPending(owner: string): RenewalRequest | null {

    const raw = localStorage.getItem(key(owner))

    if (!raw) return null

    const value = JSON.parse(raw) as RenewalRequest

    if (
      value.clientId !== client.id ||
      typeof value.planId !== 'string' ||
      typeof value.requestId !== 'string' ||
      !/^[a-z0-9]{15}$/.test(value.planId) ||
      !/^[A-Za-z0-9_-]{16,64}$/.test(value.requestId)
    ) {
      throw new Error('INVALID_PENDING_REQUEST')
    }

    return value

  }

  const [storage] = useState(() => {

    try {

      const owner = renewalSessionOwner()

      const pending = readPending(owner)

      return { owner, pending, ready: true }

    } catch (_) {

      return {
        owner: '',
        pending: null,
        ready: false
      }

    }

  })

  const [pending, setPending] =
    useState<RenewalRequest | null>(
      storage.pending
    )

  const compatible = Boolean(
    selected &&
    client.enabled &&
    client.adminEnabled &&
    selected.durationValue === 1 &&
    selected.durationUnit === 'months' &&
    selected.connections === client.connections &&
    selected.remotePackageId === client.remotePackageId &&
    selected.adultContent === client.adultContent &&
    selected.executionStatus !== 'blocked'
  )

  async function finish(
    owner: string,
    request: RenewalRequest,
    expiry: number
  ) {

    const updated = await getXuiClient(client.id)

    if (
      renewalSessionOwner() !== owner ||
      updated.id !== request.clientId ||
      updated.planId !== request.planId ||
      updated.isTrial ||
      updated.expiresAt !== expiry ||
      updated.syncStatus !== 'verified'
    ) {
      throw new Error('LOCAL_SYNC_NOT_VERIFIED')
    }

    localStorage.removeItem(key(owner))

    setPending(null)

    onUpdated(updated)

    toast.success('Renovação concluída e sincronizada.')

  }

  async function execute() {

    if (
      disabled ||
      busy ||
      lock.current ||
      !storage.ready
    ) return

    lock.current = true

    setBusy(true)
    onBusy(true)
    setMessage('')

    let attempted = false

    try {

      const owner = renewalSessionOwner()

      if (owner !== storage.owner) {
        throw new Error('SESSION_CHANGED')
      }

      const transport = createRenewalTransport(owner)

      const existing = readPending(owner)

      if (existing) {

        setPending(existing)

        setMessage(
          'Consultando histórico da renovação...'
        )

        const result = await recoverRenewal(
          transport,
          existing
        )

        if (
          result.success &&
          typeof result.expiresAt === 'number'
        ) {

          await finish(
            owner,
            existing,
            result.expiresAt
          )

          return

        }

        setMessage(
          'Sincronização ainda pendente. ' +
          'Nenhuma renovação foi repetida.'
        )

        return

      }

      if (pending) {
        throw new Error('PENDING_HISTORY_CHANGED')
      }

  

      if (!compatible || !selected) {

        setMessage(
          'Este plano não é compatível com o cadastro atual.'
        )

        return

      }

      const fresh = await getXuiClient(client.id)

      if (
        renewalSessionOwner() !== owner ||
        fresh.id !== client.id ||
        fresh.username !== client.username ||
        fresh.remoteLineId !== client.remoteLineId ||
        fresh.panelId !== client.panelId ||
        fresh.planId !== client.planId ||
        fresh.connections !== client.connections ||
        fresh.expiresAt !== client.expiresAt ||
        fresh.isTrial !== client.isTrial ||
        !fresh.enabled ||
        !fresh.adminEnabled
      ) {

        setMessage(
          'Cadastro atualizado. Feche a janela e atualize a lista.'
        )

        return

      }

      const health = await transport(
        '/backend/v1/xui/renewals',
        { action: 'health' }
      ) as {
        success: boolean
        authenticatedTransport?: boolean
        policyEnabled?: boolean
      }

      if (
        health.success !== true ||
        health.authenticatedTransport !== true ||
        health.policyEnabled !== true
      ) {

        setMessage(
          'Renovação temporariamente indisponível. Nenhuma alteração realizada.'
        )

        return

      }

      const request: RenewalRequest = {
        clientId: client.id,
        planId: selected.id,
        requestId: createRenewalRequestId()
      }

      setMessage(
        'Preparando sua renovação...'
      )

      const confirmation = await confirmRenewal(
        transport,
        request
      )

      if (
        confirmation.price !== selected.price ||
        confirmation.expiresInSeconds !== 120
      ) {

        throw new Error('PLAN_CHANGED')

      }

      if (readPending(owner)) {
        throw new Error('PENDING_REQUEST_EXISTS')
      }

      localStorage.setItem(
        key(owner),
        JSON.stringify(request)
      )

      setPending(request)

      attempted = true

      setMessage(
        'Estamos renovando para você. Aguarde um instante...'
      )

      const result = await dispatchRenewal(
        transport,
        request
      )

      if (
        result.code === 'RENEWAL_POLICY_DISABLED' &&
        result.dispatchState === 'not_sent'
      ) {

        localStorage.removeItem(key(owner))

        setPending(null)

        setMessage(
          'Renovação temporariamente indisponível. ' +
          'Nenhuma alteração realizada.'
        )

        return

      }

      if (
        result.success &&
        result.code === 'XUI_RENEWAL_SYNCHRONIZED' &&
        typeof result.expiresAt === 'number'
      ) {

        await finish(
          owner,
          request,
          result.expiresAt
        )

        return

      }

      if (
        result.success &&
        result.dispatchState === 'confirmed'
      ) {

        setMessage(
          'Renovação confirmada. ' +
          'Recupere a sincronização local.'
        )

        return

      }

      setMessage(
        'Resultado ainda não confirmado. ' +
        'Não renove novamente.'
      )

    } catch (error) {

      const failure = error as {
        status?: number
        response?: { code?: string }
        message?: string
      }

      const code =
        failure.response?.code ||
        failure.message ||
        ''

      const messages: Record<string, string> = {
        ACCESS_DENIED:
          'Conta sem autorização para renovar.',
        SESSION_CHANGED:
          'Sessão alterada. Entre novamente.',
        RENEWAL_CONFIRMATION_ALREADY_EXISTS:
          'Confirmação temporária existente. Aguarde até 120 segundos.',
        RENEWAL_ALREADY_REGISTERED:
          'Já existe uma operação registrada para este cliente.',
        CLIENT_NOT_AVAILABLE:
          'Cliente indisponível para renovação.',
        RENEWAL_BACKEND_UNAVAILABLE:
          'Motor de renovação indisponível.',
        PLAN_CHANGED:
          'Plano alterado. Atualize o cadastro.',
        PENDING_REQUEST_EXISTS:
          'Existe uma solicitação pendente.',
        LOCAL_SYNC_NOT_VERIFIED:
          'Sincronização ainda não confirmada.'
      }

      setMessage(
        attempted || pending
          ? 'Operação pendente. Recupere a sincronização sem renovar novamente.'
          : messages[code] ||
            (failure.status === 401
              ? 'Sua sessão expirou.'
              : 'Confirmação rejeitada. Nenhuma nova renovação enviada por esta tentativa.')
      )

    } finally {

      lock.current = false

      setBusy(false)
      onBusy(false)

    }

  }

  if (busy) {

    return (
      <CommercialProcessing
        title={pending
          ? 'Estamos atualizando sua assinatura'
          : 'Estamos renovando para você'}
        description="Aguarde um instante enquanto concluímos sua solicitação."
      />
    )

  }

  return (
    <div className="w-full space-y-2">

      {!storage.ready && (
        <p className="text-xs text-red-400">
          Não foi possível acessar o histórico local.
        </p>
      )}

      {pending && !busy && (
        <p className="text-xs text-amber-400">
          Existe uma renovação pendente.
          Não envie outra solicitação.
        </p>
      )}

      {message && (
        <p
          role="status"
          className="text-xs text-muted-foreground"
        >
          {message}
        </p>
      )}

      <Button
        type="button"
        disabled={
          disabled ||
          busy ||
          !storage.ready ||
          (!pending && (
            !compatible
          ))
        }
        className="w-full gap-2 bg-amber-500 text-black hover:bg-amber-400"
        onClick={() => void execute()}
      >

        {busy
          ? <Loader2 className="size-4 animate-spin" />
          : <RefreshCw className="size-4" />
        }

        {busy
          ? 'Processando...'
          : pending
            ? 'Recuperar sincronização'
            : 'Confirmar renovação'
        }

      </Button>

    </div>
  )

}
