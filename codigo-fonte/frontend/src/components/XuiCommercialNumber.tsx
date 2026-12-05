import { useId } from 'react'

interface Props {
  label: string
  value: string
  onChange: (value: string) => void
  description?: string
  disabled?: boolean
  decimal?: boolean
  required?: boolean
  min?: number
  max?: number
}

export function XuiCommercialNumber({
  label,
  value,
  onChange,
  description,
  disabled = false,
  decimal = false,
  required = false,
  min = 0,
  max,
}: Props) {
  const id = useId()

  return (
    <div className="space-y-2">
      <label
        htmlFor={id}
        className="text-sm font-medium"
      >
        {label}{required ? ' *' : ''}
      </label>

      <input
        id={id}
        type="number"
        inputMode={decimal ? 'decimal' : 'numeric'}
        step={decimal ? '0.01' : '1'}
        min={min}
        max={max}
        value={value}
        disabled={disabled}
        required={required}
        autoComplete="off"
        onChange={event => {
          onChange(event.target.value)
        }}
        className={
          'h-10 w-full rounded-lg border border-input ' +
          'bg-background px-3 text-sm outline-none ' +
          'transition-all focus:ring-2 ' +
          'focus:ring-primary/40 disabled:opacity-50'
        }
      />

      {description && (
        <p className="text-xs text-muted-foreground">
          {description}
        </p>
      )}
    </div>
  )
}
