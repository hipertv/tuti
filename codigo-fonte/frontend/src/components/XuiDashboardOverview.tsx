import { Link } from "react-router-dom";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Users, CalendarClock } from "lucide-react";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { useAnimatedNumber } from "@/hooks/use-animated-number";
import { nativeDashboardMetrics } from "@/lib/xuiDashboardMetrics";
import { formatXuiClientExpiry, type XuiNativeClient } from "@/services/xuiClients";

function NumberValue({ value }: { value: number }) {
  const number = useAnimatedNumber(value, 900);

  return <>{Math.round(number).toLocaleString("pt-BR")}</>;
}

function Unavailable({
  title,
  reason,
  icon: Icon,
}: {
  title: string;
  reason: string;
  icon: typeof Users;
}) {
  return (
    <Card className="card-hover rounded-2xl border-border/70 bg-card">
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <Icon className="size-4 text-primary" />

          {title}
        </CardTitle>
      </CardHeader>

      <CardContent className="space-y-2">
        <p className="text-xl font-bold text-muted-foreground">—</p>

        <p className="text-xs text-muted-foreground">{reason}</p>
      </CardContent>
    </Card>
  );
}

function ExpiryList({
  title,
  clients,
  expired = false,
}: {
  title: string;
  clients: XuiNativeClient[];
  expired?: boolean;
}) {
  const sorted = [...clients].sort((a, b) =>
    expired ? b.expiresAt - a.expiresAt : a.expiresAt - b.expiresAt,
  );

  return (
    <Card className="rounded-2xl border-border/70 bg-card">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center justify-between gap-2 text-sm">
          <span className="flex items-center gap-2">
            <CalendarClock className="size-4 text-primary" />

            {title}
          </span>

          <span className="tabular-nums text-primary">
            <NumberValue value={clients.length} />
          </span>
        </CardTitle>
      </CardHeader>

      <CardContent>
        <div className="max-h-64 space-y-1 overflow-y-auto">
          {sorted.length === 0 && (
            <p className="py-4 text-center text-xs text-muted-foreground">
              Nenhum registro neste período.
            </p>
          )}

          {sorted.map((client) => (
            <div
              key={client.id}
              className="flex items-center justify-between gap-3 rounded-lg border-b border-border/40 px-2 py-2 transition-colors hover:bg-muted/40"
            >
              <div className="min-w-0">
                <p className="truncate text-xs font-medium">{client.name || client.username}</p>

                <p className="truncate text-[11px] text-muted-foreground">
                  {client.planName} · {client.serverName}
                </p>
              </div>

              <span
                className={
                  expired ? "shrink-0 text-xs text-red-400" : "shrink-0 text-xs text-primary"
                }
              >
                {formatXuiClientExpiry(client.expiresAt)}
              </span>
            </div>
          ))}
        </div>

        <Link
          to={expired ? "/clientes?filtro=vencidos-7d" : "/clientes?filtro=vence-7d"}
          className="mt-3 inline-block text-xs font-medium text-primary hover:underline"
        >
          Ver clientes
        </Link>
      </CardContent>
    </Card>
  );
}

export default function XuiDashboardOverview({
  metrics,
}: {
  metrics: ReturnType<typeof nativeDashboardMetrics> | null;
}) {
  if (!metrics) {
    return (
      <Unavailable
        title="Indicadores nativos XUI"
        reason="Não foi possível consultar a base de clientes."
        icon={Users}
      />
    );
  }

  const counters = [
    {
      label: "Ativos",
      value: metrics.active,
      color: "text-emerald-400",
    },

    {
      label: "Inativos",
      value: metrics.inactive,
      color: "text-red-400",
    },

    {
      label: "Testes",
      value: metrics.trial,
      color: "text-amber-400",
    },

    {
      label: "Não confirmados",
      value: metrics.unknown,
      color: "text-muted-foreground",
    },
  ];

  return (
    <section className="space-y-4">
      <div>
        <h2 className="text-base font-bold tracking-tight">Clientes XUI</h2>

        <p className="text-xs text-muted-foreground">
          Registros da base local. Última sincronização registrada em um cliente{" "}
          {metrics.latestSync
            ? new Date(metrics.latestSync).toLocaleString("pt-BR", {
                timeZone: "America/Sao_Paulo",
              })
            : "indisponível"}
          . A cobertura do servidor remoto não foi confirmada.
          {metrics.pending > 0 &&
            " Há " + metrics.pending + " registro(s) sem sincronização confirmada."}
          {metrics.unknownCreated > 0 &&
            " O gráfico exclui " + metrics.unknownCreated + " cadastro(s) sem data válida."}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="card-hover rounded-2xl border-border/70 bg-card">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Users className="size-4 text-primary" />
              Total na base
            </CardTitle>
          </CardHeader>

          <CardContent className="space-y-3">
            <div className="text-3xl font-bold tabular-nums">
              <NumberValue value={metrics.total} />
            </div>

            <div className="grid grid-cols-2 gap-2">
              {counters.map((item) => (
                <div
                  key={item.label}
                  className="rounded-lg border border-border/50 bg-muted/20 p-2"
                >
                  <p className="text-[11px] text-muted-foreground">{item.label}</p>

                  <p className={`text-lg font-bold tabular-nums ${item.color}`}>
                    <NumberValue value={item.value} />
                  </p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card className="lg:col-span-2 rounded-2xl border-border/70 bg-card">
          <CardHeader className="pb-2">
            <CardTitle className="text-base font-semibold">
              Novos clientes · últimos 30 dias
            </CardTitle>

            <p className="text-xs text-muted-foreground">Cadastros registrados no Gestor.</p>
          </CardHeader>

          <CardContent>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={metrics.newClients}>
                  <defs>
                    <linearGradient id="nativeClientsFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="hsl(var(--primary))" stopOpacity={0.35} />

                      <stop offset="100%" stopColor="hsl(var(--primary))" stopOpacity={0} />
                    </linearGradient>
                  </defs>

                  <XAxis
                    dataKey="dia"
                    tickLine={false}
                    axisLine={false}
                    tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }}
                    interval="preserveStartEnd"
                  />

                  <YAxis allowDecimals={false} />

                  <Tooltip
                    contentStyle={{
                      background: "hsl(var(--popover))",
                      border: "1px solid hsl(var(--border))",
                      borderRadius: 12,
                      fontSize: 12,
                    }}
                    formatter={(value) => [Number(value), "Clientes"]}
                  />

                  <Area
                    type="monotone"
                    dataKey="valor"
                    stroke="hsl(var(--primary))"
                    strokeWidth={2}
                    fill="url(#nativeClientsFill)"
                    isAnimationActive
                    animationDuration={900}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <ExpiryList title="Clientes vencidos · últimos 7 dias" clients={metrics.expired} expired />

        <ExpiryList title="Clientes a vencer · próximos 7 dias" clients={metrics.upcoming} />
      </div>

      <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
        Dados indisponíveis na consulta nativa de clientes · proprietários, revendas e subrevendas,
        sessões ao vivo, consumo de créditos e mensalistas.
      </p>
    </section>
  );
}
