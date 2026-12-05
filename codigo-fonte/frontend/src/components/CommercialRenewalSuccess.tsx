import { useState } from 'react'

import {
  CheckCircle2,
  Copy,
  Check,
  CalendarDays
} from 'lucide-react'

import { Button } from '@/components/ui/button'

import {
  formatXuiClientExpiry,
  formatXuiClientMoney,
  type XuiNativeClient
} from '@/services/xuiClients'

interface Props {
  client: XuiNativeClient
  onClose: () => void
}

export default function CommercialRenewalSuccess({
  client,
  onClose
}: Props) {

  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState(false)

  const expiry = formatXuiClientExpiry(
    client.expiresAt
  )

  const price =
    typeof client.planPrice === 'number'
      ? formatXuiClientMoney(client.planPrice)
      : 'Não informado'

  const status =
    client.status === 'ACTIVE' &&
    !client.isTrial
      ? 'Ativo'
      : 'Inativo'

  const message = [
    'CLIENTE RENOVADO COM SUCESSO',
    '',
    `Usuário: ${client.username}`,
    `Plano: ${client.planName}`,
    `Conexões: ${client.connections}`,
    `Valor do plano: ${price}`,
    `Próxima renovação: ${expiry}`,
    `Situação: ${status}`
  ].join('\n')

  async function copy() {

    try {

      await navigator.clipboard.writeText(message)

      setCopied(true)
      setCopyError(false)

    } catch {

      setCopyError(true)

    }

  }

  return (
    <div className="space-y-5">

      <div className="flex flex-col items-center space-y-3 py-3 text-center">

        <div className="flex size-20 items-center justify-center rounded-full border border-emerald-500/25 bg-emerald-500/10">

          <CheckCircle2 className="size-11 text-emerald-500" />

        </div>

        <h3 className="text-2xl font-bold tracking-tight">
          Cliente renovado com sucesso!
        </h3>

        <p className="text-sm text-muted-foreground">
          Sua assinatura foi atualizada.
        </p>

      </div>

      <div className="space-y-3 rounded-2xl border bg-muted/20 p-4">

        {[
          ['Usuário', client.username],
          ['Plano contratado', client.planName],
          ['Conexões', String(client.connections)],
          ['Valor do plano', price]
        ].map(([label, value]) => (

          <div
            key={label}
            className="flex items-start justify-between gap-4 border-b border-border/60 pb-3 text-sm"
          >

            <span className="text-muted-foreground">
              {label}
            </span>

            <strong className="max-w-[65%] break-all text-right">
              {value}
            </strong>

          </div>

        ))}

        <div className="rounded-xl bg-emerald-500/10 p-4 text-center">

          <div className="mb-2 flex items-center justify-center gap-2 text-xs text-muted-foreground">

            <CalendarDays className="size-4" />

            Próxima renovação

          </div>

          <strong className="text-xl text-emerald-500">
            {expiry}
          </strong>

        </div>

        <div className="flex items-center justify-between text-sm">

          <span>Situação</span>

          <strong className={
            status === 'Ativo'
              ? 'text-emerald-500'
              : 'text-destructive'
          }>
            {status}
          </strong>

        </div>

      </div>

      {copyError && (

        <textarea
          readOnly
          value={message}
          rows={9}
          className="w-full rounded-xl border bg-background p-3 text-sm"
        />

      )}

      <Button
        type="button"
        className="w-full gap-2 rounded-xl bg-amber-500 font-semibold text-black hover:bg-amber-400"
        onClick={() => void copy()}
      >

        {copied
          ? <Check className="size-4" />
          : <Copy className="size-4" />}

        {copied
          ? 'Informações copiadas!'
          : 'Copiar informações'}

      </Button>

      <Button
        type="button"
        variant="outline"
        className="w-full rounded-xl"
        onClick={onClose}
      >

        Concluir

      </Button>

    </div>
  )

}
