import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  LayoutDashboard,
  ChartColumn,
  CalendarDays,
  Paintbrush,
  SlidersHorizontal,
  MessageSquare,
  Bell,
  LifeBuoy,
  UserRound,
  Users,
  Network,
  CalendarClock,
  Wallet,
  Receipt,
  Shield,
  Server,
  Boxes,
  CreditCard,
  Bot,
  Image,
  Menu,
  X,
  Star,
  Search,
  ChevronDown,
  RefreshCw,
  ArrowUpRight,
  Layers,
  Settings,
  type LucideIcon,
} from "lucide-react";
import { useAnimatedNumber } from "../src/hooks/use-animated-number";
import {
  type Business,
  type BusinessProps,
  type ClientMetrics,
  brl,
  credits,
  dateLabel,
  stamp,
  day,
  offset,
} from "./business-types";
import { MonthlyUpdates, PlanPrices, RenewalHistory } from "./CommercialReports";
import { Commerce } from "./Commerce";
import { Permissions } from "./Permissions";
import { Clients } from "./Clients";
import { ClientReports } from "./ClientReports";
import { ClientSettings } from "./ClientSettings";
import { ResellerStats, MonthlyReminders } from "./ResellerReports";
import { ContentStudio } from "./ContentStudio";

type Props = Omit<BusinessProps, "data"> & {
  data: Business | null;
  company: string;
  username: string;
  allowed: boolean;
  metrics: ClientMetrics | null;
  account: ReactNode;
  styleSettings: ReactNode;
  subscription: ReactNode;
  servers: ReactNode;
  support: ReactNode;
  assistant: ReactNode;
  posts: ReactNode;
  noticeCount: number;
  ticketCount: number;
  checked: number;
  license: string;
  expiry: string;
};
type Entry = [string, string, LucideIcon, number?];
const normalize = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
function SavedMenu({
  groups,
  active,
  close,
  username,
}: {
  groups: [string, Entry[]][];
  active: string;
  close: () => void;
  username: string;
}) {
  const [query, setQuery] = useState(""),
    [closed, setClosed] = useState<string[]>([]);
  const tenantPath = location.pathname === "/" ? "" : location.pathname + ":";
  const key = "gestor:portal:favoritos:" + tenantPath + username;
  const [stars, setStars] = useState<string[]>(() => {
    try {
      const parsed = JSON.parse(localStorage.getItem(key) || "[]");
      return Array.isArray(parsed) ? parsed.filter((v) => typeof v === "string") : [];
    } catch {
      return [];
    }
  });
  useEffect(() => {
    const sync = (e: Event) => setStars((e as CustomEvent<string[]>).detail);
    window.addEventListener(key, sync);
    return () => window.removeEventListener(key, sync);
  }, [key]);
  function star(id: string) {
    const next = stars.includes(id) ? stars.filter((v) => v !== id) : [...stars, id];
    window.dispatchEvent(new CustomEvent(key, { detail: next }));
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {}
  }
  const list = (items: Entry[]) =>
    items.map(([id, title, Icon, count]) => (
      <div key={id} className={"navrow " + (id === active ? "chosen" : "")}>
        <a href={"#" + id} aria-current={id === active ? "page" : undefined} onClick={close}>
          <Icon size={17} />
          <span>{title}</span>
          {!!count && <span className="badge">{count}</span>}
        </a>
        <button
          aria-label={(stars.includes(id) ? "Desfavoritar " : "Favoritar ") + title}
          aria-pressed={stars.includes(id)}
          onClick={() => star(id)}
        >
          <Star size={14} fill={stars.includes(id) ? "currentColor" : "none"} />
        </button>
      </div>
    ));
  const q = normalize(query.trim()),
    favorites = groups.flatMap((g) => g[1]).filter((e) => stars.includes(e[0]));
  const show = groups
    .map(
      ([group, items]) =>
        [group, items.filter((e) => normalize(group + " " + e[1]).includes(q))] as [
          string,
          Entry[],
        ],
    )
    .filter((g) => g[1].length);
  return (
    <nav aria-label="Menu do painel">
      <div className="relative mb-4">
        <Search
          className="pointer-events-none absolute left-3 top-3 text-muted-foreground"
          size={16}
        />
        <input
          className="h-10 w-full rounded-xl border bg-background pl-9 pr-2"
          type="search"
          placeholder="Buscar no menu"
          aria-label="Buscar no menu"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {!q && favorites.length > 0 && (
        <div>
          <p className="sectionTitle">Favoritos</p>
          {list(favorites)}
        </div>
      )}
      {show.map(([group, items]) => {
        const open = !!q || !closed.includes(group);
        return (
          <div key={group}>
            <button
              className="sectionTitle"
              aria-expanded={open}
              disabled={!!q}
              onClick={() =>
                setClosed(open ? [...closed, group] : closed.filter((v) => v !== group))
              }
            >
              {group}
              <ChevronDown size={14} className={open ? "" : "-rotate-90"} />
            </button>
            {open && list(items)}
          </div>
        );
      })}
      {!show.length && <p className="hint">Nenhum item encontrado.</p>}
    </nav>
  );
}
function Stat({
  name,
  n,
  hint,
  icon: Icon,
  href,
  unit = false,
}: {
  name: string;
  n: number;
  hint: string;
  icon: LucideIcon;
  href: string;
  unit?: boolean;
}) {
  const v = useAnimatedNumber(n, 550);
  return (
    <a className="tile" href={"#" + href}>
      <div className="flex items-center justify-between gap-2">
        <span className="tile-icon">
          <Icon size={19} />
        </span>
        <ArrowUpRight size={16} className="text-muted-foreground" />
      </div>
      <p>{name}</p>
      <strong>{unit ? credits(Math.round(v)) : Math.round(v).toLocaleString("pt-BR")}</strong>
      <small>{hint}</small>
    </a>
  );
}
function Trend({
  title,
  points,
  color,
  money = false,
}: {
  title: string;
  points: { day: string; count: number }[];
  color: "brand" | "green";
  money?: boolean;
}) {
  const high = Math.max(1, ...points.map((p) => p.count)),
    sum = points.reduce((a, p) => a + p.count, 0),
    id = "fill-" + color + (money ? "-brl" : ""),
    fmt = (n: number) => (money ? brl(n) : n.toLocaleString("pt-BR"));
  if (!points.length)
    return (
      <section className="box">
        <h2>{title}</h2>
        <p className="hint">Série diária indisponível.</p>
      </section>
    );
  const coords = points.map((p, i) => [
    8 + (i * 464) / Math.max(1, points.length - 1),
    128 - (p.count * 110) / high,
  ]);
  const path = coords.map(([x, y], i) => (i ? "L" : "M") + x + "," + y).join(" ");
  return (
    <section className="box">
      <p className="kicker">Últimos 30 dias</p>
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2>{title}</h2>
        <strong className="text-2xl tabular-nums break-all">{fmt(sum)}</strong>
      </div>
      {money && (
        <p className="hint">
          Valores de homologação registrados nas renovações. Sem confirmação de recebimento.
        </p>
      )}
      <svg
        viewBox="0 0 480 145"
        role="img"
        aria-label={title + ", " + fmt(sum) + " no período"}
        className={"trend " + color}
      >
        <defs>
          <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
            <stop stopColor="currentColor" stopOpacity=".32" />
            <stop offset="1" stopColor="currentColor" stopOpacity=".015" />
          </linearGradient>
        </defs>
        {[18, 55, 92, 128].map((y) => (
          <line
            key={y}
            x1="8"
            x2="472"
            y1={y}
            y2={y}
            stroke="currentColor"
            opacity=".18"
            strokeDasharray="4 5"
          />
        ))}
        <path d={path + " L" + coords.at(-1)![0] + ",130 L8,130 Z"} fill={"url(#" + id + ")"} />
        <path
          d={path}
          fill="none"
          stroke="currentColor"
          strokeWidth="2.6"
          strokeLinejoin="round"
          className="trace"
          pathLength="1"
        />
        {coords.map(([x, y], i) => (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={points[i].count ? 3.6 : 6}
            fill="currentColor"
            fillOpacity={points[i].count ? 1 : 0}
          >
            <title>{dateLabel(points[i].day) + " · " + fmt(points[i].count)}</title>
          </circle>
        ))}
      </svg>
      <div className="flex justify-between text-xs text-muted-foreground">
        {[0, Math.floor(points.length / 2), points.length - 1].map((i, j) => (
          <span key={j}>{dateLabel(points[i].day).slice(0, 5)}</span>
        ))}
      </div>
      <details className="mt-4">
        <summary>Valores por dia</summary>
        <div className="max-h-48 overflow-auto">
          {points.map((p) => (
            <div className="flex justify-between border-t py-2" key={p.day}>
              <span>{dateLabel(p.day)}</span>
              <strong>{fmt(p.count)}</strong>
            </div>
          ))}
        </div>
      </details>
    </section>
  );
}
function Dashboard({
  data,
  metrics,
  checked,
  license,
  expiry,
}: Pick<Props, "data" | "metrics" | "checked" | "license" | "expiry">) {
  const now = day(checked),
    rs = data?.resellers || [],
    direct = rs.filter((r) => r.depth === 1).length,
    blocked = rs.filter((r) => r.effective_blocked).length,
    monthly = rs.filter((r) => r.monthly),
    due = monthly
      .filter((r) => r.due_date >= now && r.due_date < offset(now, 7))
      .sort((a, b) => (a.due_date + a.due_time).localeCompare(b.due_date + b.due_time)),
    late = monthly.filter((r) => r.due_date < now).length;
  const daily = Array.from({ length: 30 }, (_, i) => ({ day: offset(now, i - 29), count: 0 }));
  const index = new Map(daily.map((p) => [p.day, p]));
  for (const r of rs) {
    if (Number.isFinite(r.created_at)) {
      const item = index.get(day(r.created_at));
      if (item) item.count++;
    }
  }
  const amounts = daily.map(({ day }) => ({ day, count: 0 }));
  const amountIndex = new Map(amounts.map((p) => [p.day, p]));
  for (const r of data?.renewals || []) {
    const point = amountIndex.get(day(r.at));
    if (point) point.count += r.total_cents;
  }
  const limited = rs.filter((r) => !r.permissions.includes("credits.infinite"));
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>Base local da empresa · consulta em {stamp(checked)} · Brasília</span>
        <a className="tag" href="#renovar-assinatura">
          Licença {license.toLowerCase()} · {expiry}
        </a>
      </div>
      <div className="tiles">
        {metrics && (
          <Stat
            name="Clientes"
            n={metrics.total}
            hint={metrics.active + " ativos · " + metrics.trial + " testes"}
            href="clientes"
            icon={Users}
          />
        )}
        {data && (
          <>
            <Stat
              name="Revendas"
              n={rs.length}
              hint={
                direct +
                (direct === 1 ? " direta · " : " diretas · ") +
                (rs.length - direct) +
                (rs.length - direct === 1 ? " subrevenda" : " subrevendas")
              }
              href="revendas"
              icon={Network}
            />
            <Stat
              name="Mensalistas"
              n={monthly.length}
              hint={due.length + " vencem em 7 dias · " + late + " em atraso por data"}
              href="renovar-mensalistas"
              icon={CalendarClock}
            />
            <Stat
              name="Créditos locais"
              n={limited.reduce((a, r) => a + r.balance_hundredths, 0)}
              unit
              hint={"Homologação · " + (rs.length - limited.length) + " ilimitadas fora da soma"}
              href="creditos"
              icon={Wallet}
            />
          </>
        )}
      </div>
      {!metrics && <p className="note">Indicadores de clientes indisponíveis nesta consulta.</p>}
      <div className="grid gap-4 xl:grid-cols-2">
        {metrics && <Trend title="Novos clientes" points={metrics.by_day} color="brand" />}
        {data && <Trend title="Novas revendas" points={daily} color="green" />}
      </div>
      {data && (
        <div>
          <Trend title="Renovações de mensalistas" points={amounts} color="brand" money />
          <a href="#renovacoes-mensalistas" className="link mt-2">
            Consultar renovações <ArrowUpRight size={15} />
          </a>
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        <section className="box">
          <h2>Situação da carteira</h2>
          {metrics &&
            [
              ["Clientes vencidos", metrics.expired],
              ["Clientes suspensos", metrics.suspended],
              ["Clientes a vencer em 7 dias", metrics.due_7d],
              ["Conexões contratadas", metrics.connections],
            ].map(([name, n]) => (
              <p key={name} className="spread">
                <span>{name}</span>
                <strong>{n}</strong>
              </p>
            ))}
          {data && (
            <>
              <p className="spread">
                <span>Revendas liberadas</span>
                <strong>{rs.length - blocked}</strong>
              </p>
              <p className="spread">
                <span>Revendas bloqueadas</span>
                <strong>{blocked}</strong>
              </p>
            </>
          )}
          <p className="hint">Sessões ao vivo e saldos remotos do XUI indisponíveis.</p>
        </section>
        {data && (
          <section className="box">
            <h2>Vencimentos de mensalistas</h2>
            <p className="hint">Hoje e os próximos seis dias, pela data cadastrada.</p>
            {due.slice(0, 6).map((r) => (
              <div className="spread" key={r.id}>
                <span>{r.username}</span>
                <strong>
                  {dateLabel(r.due_date)} · {r.due_time}
                </strong>
              </div>
            ))}
            {!due.length && <p className="py-3">Nenhum vencimento neste período.</p>}
            <a className="link" href="#renovar-mensalistas">
              Consultar mensalistas <ArrowUpRight size={15} />
            </a>
          </section>
        )}
      </div>
    </div>
  );
}
export function Workspace(p: Props) {
  const [route, setRoute] = useState(() => location.hash.slice(1)),
    [mobile, setMobile] = useState(false);
  const target = useRef<HTMLHeadingElement>(null),
    drawer = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const update = () => {
      setRoute(location.hash.slice(1));
      setMobile(false);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  useEffect(() => {
    if (mobile) drawer.current?.showModal();
    else drawer.current?.close();
  }, [mobile]);
  useEffect(() => {
    if (route) target.current?.focus({ preventScroll: true });
  }, [route]);
  const groups: [string, Entry[]][] = p.allowed
    ? [
        [
          "Cloud",
          [
            ["dashboard", "Dashboard", LayoutDashboard],
            ["avisos", "Avisos", Bell, p.noticeCount],
            ["tickets", "Tickets de Suporte", LifeBuoy, p.ticketCount],
            ["perfil", "Perfil", UserRound],
          ],
        ],
        [
          "Clientes",
          [
            ["clientes", "Clientes", Users],
            ["revendas", "Revendas", Network],
            ["estatisticas-clientes", "Estatísticas de Clientes", ChartColumn],
            ["carteira-por-ramo", "Carteira por ramo", Network],
            ["agenda-vencimentos", "Agenda de vencimentos", CalendarDays],
            ["estatisticas-revendas", "Estatísticas de Revendas", ChartColumn],
          ],
        ],
        [
          "Mensalista",
          [
            ["renovar-mensalistas", "Renovar Mensalistas", CalendarClock],
            ["atualizacao-mensalistas", "Atualização de Mensalistas", RefreshCw],
            ["lembrete-mensalista", "Lembrete de Mensalista", MessageSquare],
            ["planos-mensalista", "Planos Mensalista", Layers],
          ],
        ],
        [
          "Financeiro",
          [
            ["creditos", "Movimentação de créditos", Wallet],
            ["renovacoes-clientes", "Renovações de Clientes", Receipt],
            ["renovacoes-mensalistas", "Renovações de Mensalistas", Receipt],
          ],
        ],
        ["Relatórios", [["auditoria", "Auditoria comercial", Shield]]],
        ["Automação", [["conteudo", "Central de conteúdo", Image]]],
        [
          "Sistema",
          [
            ["permissoes", "Permissões", Shield],
            ["servidores", "Servidores", Server],
            ["planos", "Planos", Boxes],
            ["planos-preco", "Planos (Preço)", Wallet],
          ],
        ],
        [
          "Configurações",
          [
            ["config-clientes", "Clientes", SlidersHorizontal],
            ["config-revendas", "Revendas", Settings],
            ["estilo", "Estilo", Paintbrush],
          ],
        ],
        ["Minhas ferramentas", [["renovar-assinatura", "Minha Assinatura", CreditCard]]],
        ...(p.assistant
          ? [
              ["Inteligência artificial", [["assistente", "Assistente de texto", Bot]]] as [
                string,
                Entry[],
              ],
            ]
          : []),
      ]
    : [
        ["Cloud", [["perfil", "Perfil", UserRound]]],
        ["Minhas ferramentas", [["renovar-assinatura", "Minha Assinatura", CreditCard]]],
      ];
  const current =
    groups.flatMap((g) => g[1]).find((e) => e[0] === route) ||
    groups
      .flatMap((g) => g[1])
      .find((e) => e[0] === (p.allowed ? "dashboard" : "renovar-assinatura"))!;
  const id = current[0],
    section = groups.find((g) => g[1].some((e) => e[0] === id))![0];
  const direct: Record<string, ReactNode> = {
    dashboard: <Dashboard {...p} />,
    avisos: p.posts,
    tickets: p.support,
    perfil: p.account,
    estilo: p.styleSettings,
    servidores: p.servers,
    "renovar-assinatura": p.subscription,
    assistente: p.assistant,
  };
  let body = direct[id];
  if (!body && p.data) {
    const common = {
      data: p.data,
      busy: p.busy,
      call: p.call,
      refresh: p.refresh,
      run: p.run,
      notify: p.notify,
    };
    body =
      id === "permissoes" ? (
        <Permissions {...common} />
      ) : id === "config-clientes" ? (
        <ClientSettings {...common} />
      ) : id === "estatisticas-revendas" ? (
        <ResellerStats {...common} />
      ) : id === "lembrete-mensalista" ? (
        <MonthlyReminders {...common} />
      ) : id === "estatisticas-clientes" ||
        id === "agenda-vencimentos" ||
        id === "carteira-por-ramo" ? (
        <ClientReports
          {...common}
          agenda={id === "agenda-vencimentos"}
          byBranch={id === "carteira-por-ramo"}
        />
      ) : id === "atualizacao-mensalistas" ? (
        <MonthlyUpdates {...common}/>
      ) : id === "planos-preco" ? (
        <PlanPrices {...common}/>
      ) : id === "renovacoes-mensalistas" || id === "renovacoes-clientes" ? (
        <RenewalHistory key={id} {...common} monthly={id === "renovacoes-mensalistas"}/>
      ) : id === "clientes" || id === "planos" ? (
        <Clients {...common} plansOnly={id === "planos"} />
      ) : id === "conteudo" ? (
        <ContentStudio {...common} />
      ) : (
        <Commerce {...common} route={id} />
      );
  }
  const menu = (
    <SavedMenu groups={groups} active={id} username={p.username} close={() => setMobile(false)} />
  );
  return (
    <div className="workgrid">
      <aside className="deskmenu">
        <div className="identity">
          <span>{p.username.charAt(0).toUpperCase()}</span>
          <div className="min-w-0">
            <strong className="block truncate">{p.company}</strong>
            <small className="block truncate">{p.username} · Titular</small>
          </div>
        </div>
        {menu}
      </aside>
      <dialog ref={drawer} className="drawer" onClose={() => setMobile(false)}>
        <div className="mb-4 flex items-center justify-between">
          <strong>Menu do painel</strong>
          <button className="action" onClick={() => setMobile(false)} aria-label="Fechar menu">
            <X size={18} />
          </button>
        </div>
        {menu}
      </dialog>
      <div className="min-w-0">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="kicker">{section}</p>
            <h1 ref={target} tabIndex={-1}>
              {current[1]}
            </h1>
          </div>
          <div className="flex gap-2">
            <button className="action mobilemenu" onClick={() => setMobile(true)}>
              <Menu size={17} />
              Menu
            </button>
            <button className="action" disabled={p.busy} onClick={() => p.run(p.refresh)}>
              <RefreshCw size={16} className={p.busy ? "animate-spin" : ""} />
              Atualizar
            </button>
          </div>
        </div>
        {p.allowed && !p.data && (
          <p role="alert" className="note">
            Base comercial indisponível. Atualize a consulta para carregar os cadastros.
          </p>
        )}
        <div key={id} className="page-enter space-y-5">
          {body}
        </div>
      </div>
    </div>
  );
}
