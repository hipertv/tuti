import { useState, useEffect, useCallback, useRef, type ElementType } from "react";
import { Link } from "react-router-dom";
import XuiQuickTest from "@/components/XuiQuickTest";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import XuiDashboardOverview from "@/components/XuiDashboardOverview";
import { loadDashboardXuiClients, nativeDashboardMetrics } from "@/lib/xuiDashboardMetrics";
import pb from "@/lib/pocketbase/client";
import type { Invoice, Payment } from "@/types/iptv";
import { variationPct } from "@/lib/dashboardMetrics";
import {
  overviewPayments,
  overviewInvoices,
  forecast,
  withoutExamples,
} from "@/lib/overviewFinance";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { useAnimatedNumber } from "@/hooks/use-animated-number";
import {
  Receipt,
  TrendingUp,
  TrendingDown,
  AlertCircle,
  RefreshCw,
  ArrowUpRight,
  Wallet,
  Target,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { toast } from "sonner";

const brl = (n: number) => n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

// "há 5 min" / "há 2 h" / "há 3 dias" para o indicador de sincronização
function formatRelativeSync(iso: string): string | null {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  const diff = Date.now() - t;
  const min = Math.round(diff / 60000);
  if (min < 1) return "agora mesmo";
  if (min < 60) return `há ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `há ${h} h`;
  const d = Math.round(h / 24);
  return `há ${d} ${d === 1 ? "dia" : "dias"}`;
}

// Número que sobe animado até o valor real
function AnimatedValue({ value, currency = false }: { value: number; currency?: boolean }) {
  const n = useAnimatedNumber(value, 900);
  return <>{currency ? brl(n) : Math.round(n).toLocaleString("pt-BR")}</>;
}

// Pílula de variação vs período anterior (verde = alta, vermelho = queda)
function VariationPill({ current, variation }: { current: number; variation: number | null }) {
  if (variation === null) {
    return (
      <Badge variant="outline" className="border-emerald-500/30 text-emerald-400">
        novo
      </Badge>
    );
  }
  const up = variation > 0;
  const flat = variation === 0;
  const label = `${up ? "+" : ""}${variation.toFixed(0)}%`;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums",
        flat || current === 0
          ? "bg-muted text-muted-foreground"
          : up
            ? "bg-emerald-500/10 text-emerald-400"
            : "bg-red-500/10 text-red-400",
      )}
    >
      {!flat &&
        (up ? (
          <TrendingUp className="size-3" aria-hidden="true" />
        ) : (
          <TrendingDown className="size-3" aria-hidden="true" />
        ))}
      {label}
      <span className="sr-only">em relação ao mês anterior</span>
    </span>
  );
}

// Cartão KPI com variação e sparkline opcional
function KpiCard({
  title,
  icon: Icon,
  value,
  currency,
  variation,
  footer,
  spark,
  href,
  available = true,
}: {
  title: string;
  icon: ElementType;
  value: number;
  currency?: boolean;
  variation?: number | null;
  footer: string;
  spark?: number[];
  href: string;
  available?: boolean;
}) {
  return (
    <Link
      to={href}
      className="group block rounded-2xl outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Card className="h-full rounded-2xl border-border/70 bg-card transition-colors duration-200 group-hover:border-primary/40">
        <CardContent className="space-y-3 p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-muted-foreground">{title}</span>
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Icon className="size-4" aria-hidden="true" />
            </span>
          </div>
          <div className="flex items-end justify-between gap-3">
            <div className="min-w-0">
              <div className="text-2xl font-bold tracking-tight tabular-nums text-foreground">
                {available ? <AnimatedValue value={value} currency={currency} /> : "—"}
              </div>
              <div className="mt-1 flex items-center gap-2">
                {available && variation !== undefined && (
                  <VariationPill current={value} variation={variation} />
                )}
                <span className="text-[11px] text-muted-foreground">{footer}</span>
              </div>
            </div>
            {available && spark && spark.length > 1 && (
              <div className="h-10 w-20 shrink-0" aria-hidden="true">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={spark.map((v, i) => ({ i, v }))}>
                    <Area
                      type="monotone"
                      dataKey="v"
                      stroke="hsl(var(--primary))"
                      fill="hsl(var(--primary) / 0.15)"
                      strokeWidth={1.5}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </Link>
  );
}

export default function Dashboard() {
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const seq = useRef(0);
  const [native, setNative] = useState<ReturnType<typeof nativeDashboardMetrics> | null>(null);
  const [paid, setPaid] = useState<ReturnType<typeof overviewPayments> | null>(null);
  const [open, setOpen] = useState<ReturnType<typeof overviewInvoices> | null>(null);
  const [excluded, setExcluded] = useState(0);
  const [lastLoadedAt, setLast] = useState("");
  const loadData = useCallback(async () => {
    const request = ++seq.current;
    setSyncing(true);
    const [a, b, c] = await Promise.allSettled([
      loadDashboardXuiClients().then((rows) => nativeDashboardMetrics(rows)),
      pb
        .collection("payments")
        .getFullList<Payment>({
          fields: "id,invoice_id,amount,payment_method,confirmed_at,payer_name",
          sort: "-confirmed_at",
        }),
      pb
        .collection("invoices")
        .getFullList<Invoice>({ fields: "id,client_name,status,amount,due_date" }),
    ]);
    if (request !== seq.current) return;
    setNative(a.status === "fulfilled" ? a.value : null);
    let receipts = null,
      invoices = null,
      ignored = 0;
    if (c.status === "fulfilled") {
      const eligible = withoutExamples(c.value, b.status === "fulfilled" ? b.value : []);
      ignored = eligible.excluded;
      try {
        invoices = overviewInvoices(eligible.invoices);
      } catch {
        invoices = null;
      }
      if (b.status === "fulfilled") {
        try {
          receipts = overviewPayments(eligible.payments);
        } catch {
          receipts = null;
        }
      }
    }
    setExcluded(ignored);
    setPaid(receipts);
    setOpen(invoices);
    if (a.status === "rejected" || !receipts || !invoices)
      toast.error("Há fontes indisponíveis ou registros inconsistentes.");
    setLast(new Date().toISOString());
    setLoading(false);
    setSyncing(false);
  }, []);
  useEffect(() => {
    document.title = "Dashboard | Gestor XUI";
    void loadData();
    window.addEventListener("iptv:sync_completed", loadData);
    return () => {
      seq.current++;
      window.removeEventListener("iptv:sync_completed", loadData);
    };
  }, [loadData]);
  const syncHasError = !native || !paid || !open;
  const lastSyncLabel =
    lastLoadedAt &&
    new Date(lastLoadedAt).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" });
  const lastSyncRelative = formatRelativeSync(lastLoadedAt);
  let estimate: number | null = null;
  if (paid && open) {
    try {
      estimate = forecast(paid.current, open.due);
    } catch {
      estimate = null;
    }
  }
  if (loading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-9 w-64" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-32 rounded-2xl" />
          ))}
        </div>
        <Skeleton className="h-72 rounded-2xl" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Cabeçalho */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            Visão geral
          </p>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">Dashboard</h1>
        </div>
        <Button onClick={loadData} variant="outline" size="sm" disabled={syncing} className="gap-2">
          <RefreshCw className={cn("size-4", syncing && "animate-spin")} aria-hidden="true" />
          {syncing ? "Atualizando…" : "Atualizar Dashboard"}
        </Button>
      </div>

      {/* Hora da leitura local */}
      <div
        role="status"
        className={cn(
          "flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border px-4 py-2.5 text-sm",
          syncHasError
            ? "border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300"
            : "border-border/70 bg-card text-muted-foreground",
        )}
      >
        {syncHasError ? (
          <AlertCircle className="size-4 shrink-0 text-red-400" aria-hidden="true" />
        ) : (
          <RefreshCw className="size-4 shrink-0" aria-hidden="true" />
        )}
        {lastSyncLabel ? (
          <span>
            Consulta à base local do Gestor (horário de Brasília){" "}
            <strong
              className={cn("font-semibold", syncHasError && "text-red-700 dark:text-red-200")}
            >
              {lastSyncLabel}
            </strong>
            {lastSyncRelative && (
              <span className="text-xs text-muted-foreground"> ({lastSyncRelative})</span>
            )}
          </span>
        ) : (
          <span>Dados nativos XUI indisponíveis.</span>
        )}
      </div>

      <XuiDashboardOverview metrics={native} />
      <div>
        <h2 className="font-bold">Financeiro do Gestor</h2>
        <p className="text-xs text-muted-foreground">
          Faturas e recebimentos registrados no painel, incluindo o histórico disponível. Valores
          brutos em reais, no horário de Brasília.{" "}
          {excluded > 0 &&
            excluded +
              " fatura(s) marcada(s) como exemplo e respectivos recebimentos foram excluídos."}
        </p>
      </div>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <KpiCard
          title="Recebido no mês"
          icon={Receipt}
          currency
          available={!!paid}
          value={paid?.current ?? 0}
          variation={paid ? variationPct(paid.current, paid.previous) : undefined}
          footer={paid ? "vs. mês anterior completo" : "Dados indisponíveis"}
          spark={paid?.days.map((d) => d.valor)}
          href="/financeiro"
        />
        <KpiCard
          title="Faturas em aberto"
          icon={AlertCircle}
          available={!!open}
          value={open?.count ?? 0}
          footer={
            open ? brl(open.total) + " · " + open.overdue + " em atraso" : "Dados indisponíveis"
          }
          href="/cobrancas"
        />
        <KpiCard
          title="Previsão do mês"
          icon={Target}
          currency
          available={estimate !== null}
          value={estimate ?? 0}
          footer={estimate !== null ? "Recebido e faturas abertas do mês" : "Dados indisponíveis"}
          href="/financeiro"
        />
      </div>
      {/* Receita e calendário de vencimentos */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="rounded-2xl border-border/70 bg-card lg:col-span-2">
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle className="text-base font-semibold">
              Receita diária · últimos 14 dias
            </CardTitle>
            <span className="text-xs text-muted-foreground">
              {paid ? "Todos os meios" : "Dados indisponíveis"}
            </span>
          </CardHeader>
          <CardContent>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart
                  data={paid?.days ?? []}
                  margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
                >
                  <defs>
                    <linearGradient id="receitaFill" x1="0" y1="0" x2="0" y2="1">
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
                  <YAxis hide />
                  <Tooltip
                    cursor={{ stroke: "hsl(var(--border))" }}
                    contentStyle={{
                      background: "hsl(var(--popover))",
                      border: "1px solid hsl(var(--border))",
                      borderRadius: 12,
                      fontSize: 12,
                    }}
                    formatter={(v) => [brl(Number(v)), "Receita"]}
                  />
                  <Area
                    type="monotone"
                    dataKey="valor"
                    stroke="hsl(var(--primary))"
                    strokeWidth={2}
                    fill="url(#receitaFill)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <div className="min-w-0 space-y-4">
          <XuiQuickTest />
        </div>
      </div>
      <Card className="rounded-2xl border-border/70 bg-card">
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
          <CardTitle className="flex items-center gap-2 text-base font-semibold">
            <Wallet className="size-4 text-primary" aria-hidden="true" />
            Últimos Pix
          </CardTitle>
          <Button
            asChild
            variant="ghost"
            size="sm"
            className="h-7 gap-1 text-xs text-muted-foreground"
          >
            <Link to="/financeiro">
              Ver tudo
              <ArrowUpRight className="size-3.5" aria-hidden="true" />
            </Link>
          </Button>
        </CardHeader>
        <CardContent className="space-y-1.5">
          {!paid && <p>Recebimentos indisponíveis.</p>}
          {paid?.pix.length === 0 && (
            <p className="py-6 text-center text-xs text-muted-foreground">
              Nenhum Pix confirmado na base consultada.
            </p>
          )}
          {paid?.pix.map((p) => (
            <div
              key={p.id}
              className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-muted/50"
            >
              <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-400">
                <Receipt className="size-3.5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium text-foreground">
                  {p.payer_name || "Cliente"}
                </p>
                <p className="truncate text-[11px] text-muted-foreground">
                  {p.confirmed_at
                    ? new Date(p.confirmed_at).toLocaleString("pt-BR", {
                        timeZone: "America/Sao_Paulo",
                      })
                    : "—"}
                </p>
              </div>
              <span className="text-xs font-bold tabular-nums text-emerald-400">
                {brl(p.amount)}
              </span>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
