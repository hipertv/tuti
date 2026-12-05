import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Loader2, Lock, User, Tv, ShieldCheck, Zap } from 'lucide-react'

export default function Login() {
  const [form, setForm] = useState({ email: '', password: '' })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const location = useLocation()
  const navigate = useNavigate()
  const from = (location.state as any)?.from?.pathname || '/dashboard'
  const { login } = useAuth()

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError(null)
    try {
      const res = await login(form.email, form.password)
      if (!res.success) {
        setError(res.error || 'E-mail ou senha incorretos.')
        return
      }
      navigate(from, { replace: true })
    } catch (err: any) {
      setError(err?.message || 'E-mail ou senha incorretos.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="relative flex min-h-dvh items-center justify-center overflow-hidden bg-background p-4">
      {/* Blobs saturados animados — identidade Bold Colors */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0">
        <div className="glow-orb orb-fuchsia motion-safe:animate-float left-[6%] top-[10%] size-80" />
        <div className="glow-orb orb-orange motion-safe:animate-float-delayed bottom-[8%] right-[8%] size-96" />
        <div className="glow-orb orb-violet motion-safe:animate-float-slow left-1/2 top-1/2 size-[28rem] -translate-x-1/2 -translate-y-1/2" />
        <div className="glow-orb orb-lime motion-safe:animate-float bottom-[20%] left-[18%] size-40" />
      </div>

      <div className="w-full max-w-sm">
        {/* Cartão de login com borda gradiente forte */}
        <div className="gradient-border card-glow-top motion-safe:animate-fade-in-up rounded-3xl p-6 shadow-2xl shadow-rose-950/30 sm:p-8">
          <div className="mb-6 flex flex-col items-center gap-3 text-center">
            <div className="flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-500 via-rose-500 to-fuchsia-600 text-white shadow-xl shadow-rose-500/40">
              <Tv className="size-7" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-extrabold tracking-tight text-foreground">
                Gestor <span className="gradient-text">SaaS IPTV</span>
              </h1>
              <p className="mt-1 text-xs text-muted-foreground">
                Painel administrativo — conecte-se para continuar
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="email" className="text-xs">
                E-mail
              </Label>
              <div className="relative">
                <User
                  className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  id="email"
                  type="email"
                  autoComplete="email"
                  required
                  placeholder="E-mail de acesso"
                  className="pl-9"
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                />
              </div>
            </div>

            <div className="space-y-2">
              <Label htmlFor="password" className="text-xs">
                Senha
              </Label>
              <div className="relative">
                <Lock
                  className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  id="password"
                  type="password"
                  autoComplete="current-password"
                  required
                  placeholder="••••••••"
                  className="pl-9"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                />
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive animate-in fade-in slide-in-from-top-1"
              >
                {error}
              </div>
            )}

            <Button
              type="submit"
              disabled={loading}
              className="group btn-bold mt-2 w-full rounded-xl font-extrabold tracking-wide"
            >
              {loading ? (
                <>
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  Entrando…
                </>
              ) : (
                <>
                  <Zap
                    className="size-4 fill-white transition-transform duration-300 group-hover:scale-125"
                    aria-hidden="true"
                  />
                  Entrar no painel
                </>
              )}
            </Button>
          </form>

          <p className="mt-4 flex items-center justify-center gap-1.5 text-[11px] text-muted-foreground">
            <ShieldCheck className="size-3.5 text-lime-400" aria-hidden="true" />
            Autenticação segura via PocketBase
          </p>
        </div>
      </div>
    </div>
  )
}
