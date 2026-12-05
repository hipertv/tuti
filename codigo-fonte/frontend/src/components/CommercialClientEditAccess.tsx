import {
  useEffect,
  useState
} from 'react'

import {
  Eye,
  EyeOff,
  RefreshCw,
  LockKeyhole,
  Loader2
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

import {
  currentAccessOwner,
  recoverClientAccess,
  subscribeAccessSession
} from '@/services/xuiClientAccess'

import {
  generateClientPassword,
  clientExpiryInput
} from '@/lib/xuiClientEdit'

import type {
  XuiNativeClient
} from '@/services/xuiClients'

export interface ClientAccessDraft {
  username: string
  password: string
  expiry: string
  timezone: string
}

interface Props {
  client: XuiNativeClient
  disabled?: boolean
  onDraftChange: (
    draft: ClientAccessDraft | null
  ) => void
}

export default function CommercialClientEditAccess({
  client,
  disabled,
  onDraftChange
}: Props) {

  const [username, setUsername] =
    useState(client.username)

  const [password, setPassword] =
    useState('')

  const [timezone, setTimezone] =
    useState('America/Sao_Paulo')

  const [expiry, setExpiry] =
    useState(
      clientExpiryInput(client.expiresAt)
    )

  const [original, setOriginal] =
    useState<ClientAccessDraft | null>(null)

  const [visible, setVisible] =
    useState(false)

  const [loading, setLoading] =
    useState(true)

  const [error, setError] =
    useState('')

  const [attempt, setAttempt] =
    useState(0)

  useEffect(() => {

    let active = true

    const owner = currentAccessOwner()

    setOriginal(null)
    setPassword('')
    setVisible(false)
    setError('')
    setLoading(true)

    const unsubscribe =
      subscribeAccessSession(() => {

        if (currentAccessOwner() !== owner) {

          active = false

          setOriginal(null)
          setPassword('')
          setVisible(false)
          setLoading(false)
          setError('Sua sessão foi alterada.')

          onDraftChange(null)

        }

      })

    async function load() {

      try {

        if (!owner) {

          throw new Error(
            'Sua sessão expirou.'
          )

        }

        const access =
          await recoverClientAccess(
            client.id
          )

        if (
          !active ||
          currentAccessOwner() !== owner
        ) return

        if (
          access.clientId !== client.id ||
          access.remoteLineId !== client.remoteLineId ||
          access.username !== client.username ||
          access.remoteVerified !== true
        ) {

          throw new Error(
            'Atualize o cadastro antes de editar.'
          )

        }

        const zone =
          access.timezone ||
          'America/Sao_Paulo'

        const value = {

          username: access.username,

          password: access.password,

          expiry: clientExpiryInput(
            access.expiresAt,
            zone
          ),

          timezone: zone

        }

        setOriginal(value)
        setUsername(value.username)
        setPassword(value.password)
        setExpiry(value.expiry)
        setTimezone(zone)

      } catch (err) {

        if (active) {

          setError(
            err instanceof Error
              ? err.message
              : 'Não foi possível consultar o acesso.'
          )

        }

      } finally {

        if (active) setLoading(false)

      }

    }

    void load()

    return () => {

      active = false

      unsubscribe()

    }

  }, [
    client.id,
    client.remoteLineId,
    client.username,
    client.expiresAt,
    attempt,
    onDraftChange
  ])

  useEffect(() => {

    if (!original) {

      onDraftChange(null)

      return

    }

    const changed =

      original.username !== username ||

      original.password !== password ||

      original.expiry !== expiry

    onDraftChange(

      changed

        ? {
            username,
            password,
            expiry,
            timezone
          }

        : null

    )

  }, [
    username,
    password,
    expiry,
    timezone,
    original,
    onDraftChange
  ])

  const locked =
    disabled ||
    loading ||
    !original

  return (

    <section className="space-y-4 rounded-xl border border-border/70 bg-card p-4">

      <div className="flex items-center gap-2">

        <LockKeyhole className="size-4 text-primary" />

        <h3 className="text-sm font-semibold">
          Dados de acesso
        </h3>

      </div>

      {loading && (

        <div className="flex items-center gap-2 text-xs text-muted-foreground">

          <Loader2 className="size-4 animate-spin" />

          Consultando acesso atual...

        </div>

      )}

      {error && (

        <div className="space-y-2">

          <p role="alert" className="text-xs text-red-400">
            {error}
          </p>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setAttempt(v => v + 1)}
            disabled={disabled || loading}
          >
            Consultar novamente
          </Button>

        </div>

      )}

      <div className="space-y-2">

        <Label>Usuário</Label>

        <Input
          value={username}
          disabled={locked}
          autoComplete="off"
          spellCheck={false}
          minLength={8}
          maxLength={32}
          aria-label="Usuário do cliente"
          onChange={event =>
            setUsername(event.target.value)
          }
        />

      </div>

      <div className="space-y-2">

        <Label>Senha</Label>

        <div className="flex items-center gap-2">

          <Input
            type={visible ? 'text' : 'password'}
            value={password}
            disabled={locked}
            autoComplete="new-password"
            spellCheck={false}
            minLength={12}
            maxLength={64}
            aria-label="Senha do cliente"
            onChange={event =>
              setPassword(event.target.value)
            }
          />

          <Button
            type="button"
            size="icon"
            variant="outline"
            disabled={locked}
            title={visible ? 'Ocultar senha' : 'Mostrar senha'}
            aria-label={visible ? 'Ocultar senha' : 'Mostrar senha'}
            onClick={() => setVisible(v => !v)}
          >

            {visible
              ? <EyeOff className="size-4" />
              : <Eye className="size-4" />
            }

          </Button>

          <Button
            type="button"
            size="icon"
            variant="outline"
            disabled={locked}
            title="Gerar senha segura"
            aria-label="Gerar senha segura"
            onClick={() => {
              setPassword(
                generateClientPassword()
              )
              setVisible(true)
            }}
          >

            <RefreshCw className="size-4 text-primary" />

          </Button>

        </div>

      </div>

      <div className="space-y-2">

        <Label>Data e horário de vencimento</Label>

        <Input
          type="datetime-local"
          step={1}
          value={expiry}
          disabled={locked}
          aria-label="Data e horário de vencimento"
          onChange={event =>
            setExpiry(event.target.value)
          }
        />

        <p className="text-[11px] text-muted-foreground">

          Horário do servidor: {timezone}

        </p>

      </div>

      <div className="grid grid-cols-2 gap-3 rounded-lg bg-muted/40 p-3 text-xs">

        <div>
          <p className="text-muted-foreground">
            Plano atual
          </p>

          <p className="font-semibold">
            {client.planName}
          </p>
        </div>

        <div>
          <p className="text-muted-foreground">
            Conexões
          </p>

          <p className="font-semibold">
            {client.connections}
          </p>
        </div>

      </div>

      <Button
        type="button"
        variant="ghost"
        size="sm"
        disabled={locked}
        onClick={() => {

          if (!original) return

          setUsername(original.username)
          setPassword(original.password)
          setExpiry(original.expiry)
          setVisible(false)

        }}
      >
        Restaurar dados originais
      </Button>

    </section>

  )

}
