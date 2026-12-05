import { Loader2 } from 'lucide-react'

interface Props {
  title: string
  description?: string
}

export default function CommercialProcessing({
  title,
  description = 'Aguarde um instante.'
}: Props) {

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col items-center justify-center space-y-5 rounded-2xl border border-amber-500/15 bg-muted/20 px-5 py-10 text-center"
    >

      <div className="relative flex size-24 items-center justify-center">

        <div className="absolute inset-0 rounded-full bg-amber-500/10 motion-safe:animate-pulse" />

        <div className="flex size-20 items-center justify-center rounded-full border border-amber-500/30 bg-background">

          <Loader2
            className="size-10 text-amber-500 motion-safe:animate-spin"
            aria-hidden="true"
          />

        </div>

      </div>

      <div className="space-y-2">

        <h3 className="text-xl font-bold tracking-tight">
          {title}
        </h3>

        <p className="text-sm text-muted-foreground">
          {description}
        </p>

      </div>

      <div
        className="flex items-center gap-2"
        aria-hidden="true"
      >
        {[0, 1, 2].map(index => (
          <span
            key={index}
            className="size-2 rounded-full bg-amber-500 motion-safe:animate-bounce"
            style={{
              animationDelay: `${index * 150}ms`
            }}
          />
        ))}
      </div>

    </div>
  )

}
