import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { PageHeader } from '@/components/PageHeader'
import { payInvoiceWithCard } from '@/services/ai'
import { getInvoices } from '@/services/billing'
import type { Invoice } from '@/types/iptv'

interface CreditCard {
  number: string
  holder: string
  expiry: string
  cvv: string
  cpf: string
  email: string
}

const emptyCard: CreditCard = { number: '', holder: '', expiry: '', cvv: '', cpf: '', email: '' }

function luhnValid(num: string): boolean {
  const digits = num.replace(/\D/g, '')
  if (digits.length < 13) return false
  let sum = 0
  let dbl = false
  for (let i = digits.length - 1; i >= 0; i--) {
    let d = parseInt(digits[i], 10)
    if (dbl) {
      d *= 2
      if (d > 9) d -= 9
    }
    sum += d
    dbl = !dbl
  }
  return sum % 10 === 0
}

/** Gera o card token do Mercado Pago via API pública de tokenização. */
async function tokenizeCard(card: CreditCard): Promise<string> {
  const [mm, yy] = card.expiry.split('/')
  const res = await fetch('https://api.mercadopago.com/v1/card_tokens', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      card_number: card.number.replace(/\D/g, ''),
      expiration_month: parseInt(mm, 10),
      expiration_year: 2000 + parseInt(yy, 10),
      security_code: card.cvv,
      cardholder: {
        name: card.holder,
        identification: { type: 'CPF', number: card.cpf.replace(/\D/g, '') },
      },
    }),
  })
  const data = await res.json()
  if (!res.ok || !data.id) {
    throw new Error(data.message || 'Não foi possível tokenizar o cartão.')
  }
  return data.id
}

export default function Checkout() {
  const [params] = useSearchParams()
  const invoiceId = params.get('invoice') || ''
  const [invoice, setInvoice] = useState<Invoice | null>(null)
  const [loading, setLoading] = useState(true)
  const [card, setCard] = useState<CreditCard>(emptyCard)
  const [installments, setInstallments] = useState('1')
  const [paying, setPaying] = useState(false)
  const [paid, setPaid] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    if (!invoiceId) {
      setLoading(false)
      setError('Nenhuma fatura informada. Abra o checkout a partir de uma fatura em Cobranças.')
      return
    }
    try {
      const all = await getInvoices()
      const rec = all.find((i: Invoice) => i.id === invoiceId)
      if (!rec) throw new Error('Fatura não encontrada.')
      setInvoice(rec)
      if (rec.status === 'PAID') setPaid(true)
    } catch (err) {
      setError('Não foi possível carregar a fatura: ' + String((err as Error).message))
    } finally {
      setLoading(false)
    }
  }, [invoiceId])

  useEffect(() => {
    load()
  }, [load])

  async function handlePay() {
    setError('')
    if (!invoice) return
    if (!luhnValid(card.number)) {
      setError('Número de cartão inválido.')
      return
    }
    if (!/^\d{2}\/\d{2}$/.test(card.expiry)) {
      setError('Validade no formato MM/AA.')
      return
    }
    if (!/^\d{3,4}$/.test(card.cvv)) {
      setError('CVV inválido.')
      return
    }
    setPaying(true)
    try {
      const token = await tokenizeCard(card)
      const res = await payInvoiceWithCard({
        invoice_id: invoice.id,
        card_token: token,
        installments: parseInt(installments, 10) || 1,
        payer_email: card.email || undefined,
        identification_number: card.cpf || undefined,
      })
      if (res.success) {
        setPaid(true)
        toast.success(res.message, {
          description: 'A confirmação foi enviada por WhatsApp, se configurada.',
        })
      } else {
        setError(res.message)
        toast.error('Pagamento não aprovado', { description: res.message })
      }
    } catch (err) {
      setError(String((err as Error).message))
    } finally {
      setPaying(false)
    }
  }

  if (loading) {
    return (
      <div className="mx-auto max-w-lg space-y-4 p-6">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-64" />
      </div>
    )
  }

  if (paid) {
    return (
      <div className="mx-auto max-w-lg p-6">
        <Card className="border-lime-500/30 bg-lime-500/5 text-center">
          <CardContent className="space-y-3 pt-8 pb-8">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-lime-500/20 text-3xl">
              ✓
            </div>
            <h1 className="text-2xl font-bold text-lime-400">Pagamento aprovado!</h1>
            <p className="text-sm text-muted-foreground">
              Sua fatura foi quitada e o acesso renovado. A confirmação também foi enviada por
              WhatsApp.
            </p>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-lg space-y-6">
      <PageHeader
        eyebrow="Financeiro"
        title="Checkout"
        description="Pagamento transparente — o cliente não sai do painel."
        actions={
          <Badge
            variant="outline"
            className="rounded-full border-primary/30 bg-primary/10 text-primary"
          >
            Fatura #{invoiceId}
          </Badge>
        }
      />

      {error && !invoice && (
        <Card className="border-rose-500/30 bg-rose-500/5">
          <CardContent className="pt-4 text-sm text-rose-300">{error}</CardContent>
        </Card>
      )}

      {invoice && (
        <>
          <Card className="card-hover">
            <CardContent className="flex items-center justify-between pt-4">
              <div>
                <p className="text-xs uppercase tracking-wide text-muted-foreground">
                  Fatura {invoice.invoice_number}
                </p>
                <p className="mt-1 text-lg font-bold">
                  R$ {Number(invoice.amount).toFixed(2).replace('.', ',')}
                </p>
                <p className="text-xs text-muted-foreground">
                  {invoice.client_name || invoice.client_username || invoice.reseller_username} ·
                  vence{' '}
                  {invoice.due_date ? new Date(invoice.due_date).toLocaleDateString('pt-BR') : '—'}
                </p>
              </div>
              <Badge
                className={cn(
                  invoice.status === 'PAID'
                    ? 'border-lime-500/30 bg-lime-500/10 text-lime-400'
                    : 'border-amber-500/30 bg-amber-500/10 text-amber-400',
                )}
              >
                {invoice.status === 'PAID' ? 'Paga' : 'Em aberto'}
              </Badge>
            </CardContent>
          </Card>

          <Card className="card-hover">
            <CardHeader>
              <CardTitle className="text-sm font-medium text-muted-foreground">
                Dados do cartão de crédito
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="cc-num">Número do cartão</Label>
                <Input
                  id="cc-num"
                  inputMode="numeric"
                  autoComplete="cc-number"
                  value={card.number}
                  onChange={(e) => setCard({ ...card, number: e.target.value })}
                  placeholder="5031 4332 1540 6351"
                />
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="cc-holder">Titular</Label>
                  <Input
                    id="cc-holder"
                    autoComplete="cc-name"
                    value={card.holder}
                    onChange={(e) => setCard({ ...card, holder: e.target.value })}
                    placeholder="MARIA S SOUZA"
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="cc-cpf">CPF do titular</Label>
                  <Input
                    id="cc-cpf"
                    inputMode="numeric"
                    autoComplete="off"
                    value={card.cpf}
                    onChange={(e) => setCard({ ...card, cpf: e.target.value })}
                    placeholder="CPF do titular"
                  />
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-2">
                  <Label htmlFor="cc-exp">Validade</Label>
                  <Input
                    id="cc-exp"
                    inputMode="numeric"
                    autoComplete="cc-exp"
                    value={card.expiry}
                    onChange={(e) => setCard({ ...card, expiry: e.target.value })}
                    placeholder="12/30"
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="cc-cvv">CVV</Label>
                  <Input
                    id="cc-cvv"
                    inputMode="numeric"
                    autoComplete="cc-csc"
                    value={card.cvv}
                    onChange={(e) => setCard({ ...card, cvv: e.target.value })}
                    placeholder="123"
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="cc-inst">Parcelas</Label>
                  <select
                    id="cc-inst"
                    value={installments}
                    onChange={(e) => setInstallments(e.target.value)}
                    className="w-full rounded-md border border-white/10 bg-zinc-900 px-3 py-2 text-sm"
                  >
                    {[1, 2, 3, 6, 12].map((n) => (
                      <option key={n} value={String(n)}>
                        {n}x
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="space-y-2">
                <Label htmlFor="cc-email">E-mail (opcional)</Label>
                <Input
                  id="cc-email"
                  type="email"
                  autoComplete="email"
                  value={card.email}
                  onChange={(e) => setCard({ ...card, email: e.target.value })}
                  placeholder="E-mail do titular"
                />
              </div>

              {error && (
                <p className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-300">{error}</p>
              )}

              <Button onClick={handlePay} disabled={paying} className="btn-bold w-full">
                {paying
                  ? 'Processando…'
                  : `Pagar R$ ${Number(invoice.amount).toFixed(2).replace('.', ',')}`}
              </Button>
              <p className="text-center text-xs text-muted-foreground">
                Processado com segurança pelo Mercado Pago. Os dados do cartão não ficam no servidor
                do gestor.
              </p>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
