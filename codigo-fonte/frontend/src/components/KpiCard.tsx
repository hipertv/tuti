import type { ReactNode } from 'react'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

interface KpiCardProps {
  label: string
  value: ReactNode
  hint?: ReactNode
  icon?: ReactNode
  tone?: 'default' | 'positive' | 'negative'
  className?: string
}

/** Cartão de KPI arredondado com ícone opcional e legenda. */
export function KpiCard({ label, value, hint, icon, tone = 'default', className }: KpiCardProps) {
  return (
    <Card
      className={cn(
        'rounded-2xl border-border/70 bg-card p-5 transition-colors hover:border-primary/30',
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
          {label}
        </p>
        {icon && (
          <span className="text-primary" aria-hidden="true">
            {icon}
          </span>
        )}
      </div>
      <p
        className={cn(
          'mt-2 text-2xl font-bold tabular-nums',
          tone === 'positive' && 'text-emerald-400',
          tone === 'negative' && 'text-rose-400',
          tone === 'default' && 'text-foreground',
        )}
      >
        {value}
      </p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </Card>
  )
}
