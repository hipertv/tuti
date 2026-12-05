import { useId } from 'react'

interface SwitchProps {
  label: string
  description?: string
  checked: boolean
  disabled?: boolean
  onChange: (checked: boolean) => void
}

export function XuiCommercialSwitch({
  label,
  description,
  checked,
  disabled = false,
  onChange,
}: SwitchProps) {
  const id = useId()

  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-labelledby={`${id}-label`}
      aria-describedby={
        description ? `${id}-description` : undefined
      }
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={
        'flex w-full items-center justify-between ' +
        'gap-4 rounded-xl border p-3 text-left ' +
        'transition-all duration-200 ' +
        'focus-visible:outline-none ' +
        'focus-visible:ring-2 focus-visible:ring-primary ' +
        'disabled:cursor-not-allowed disabled:opacity-50 ' +
        (checked
          ? 'border-primary/40 bg-primary/5'
          : 'border-border hover:border-primary/30')
      }
    >
      <div className="min-w-0 flex-1">
        <div
          id={`${id}-label`}
          className="text-sm font-medium"
        >
          {label}
        </div>

        {description && (
          <div
            id={`${id}-description`}
            className="mt-1 text-xs text-muted-foreground"
          >
            {description}
          </div>
        )}
      </div>

      <span
        aria-hidden="true"
        className={
          'relative inline-flex h-6 w-11 shrink-0 ' +
          'items-center rounded-full ' +
          'transition-colors duration-300 ' +
          (checked ? 'bg-primary' : 'bg-muted-foreground/35')
        }
      >
        <span
          className={
            'absolute left-0.5 h-5 w-5 rounded-full ' +
            'bg-white shadow-sm transition-transform ' +
            'duration-300 ease-in-out ' +
            (checked ? 'translate-x-5' : 'translate-x-0')
          }
        />
      </span>
    </button>
  )
}

interface Option {
  value: string
  label: string
  description?: string
}

interface ExclusiveProps {
  label: string
  value: string
  options: Option[]
  disabled?: boolean
  onChange: (value: string) => void
}

export function XuiCommercialExclusiveSwitches({
  label,
  value,
  options,
  disabled = false,
  onChange,
}: ExclusiveProps) {
  return (
    <fieldset
      disabled={disabled}
      className="space-y-2"
    >
      <legend className="mb-2 text-sm font-medium">
        {label}
      </legend>

      {options.map(option => (
        <XuiCommercialSwitch
          key={option.value}
          label={option.label}
          description={option.description}
          checked={value === option.value}
          disabled={disabled}
          onChange={checked => {
            if (checked) onChange(option.value)
          }}
        />
      ))}
    </fieldset>
  )
}
