import { useEffect, useMemo, useRef, useState } from "react";
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Download,
  Layers,
  Search,
  Users,
  Wallet,
  Network,
} from "lucide-react";
import { brl, dateLabel, day, offset, owner, stamp, type BusinessProps } from "./business-types";
import {
  add,
  collect,
  compare,
  scopes,
  branchCsv,
  branchTotals,
  type BranchReport,
  csv,
  empty,
  initial,
  ReportError,
  states,
  type Filters,
  type Plan,
  type Report,
  type Row,
  type Totals,
} from "./client-report";

const groups = {
  status: "Situação",
  created: "Dia de cadastro",
  expires: "Dia de vencimento",
  reseller: "Responsável direto",
  server: "Servidor",
  plan: "Plano",
};
const limit = 20;
const count = (n: number) => n.toLocaleString("pt-BR");
type Props = Pick<BusinessProps, "call" | "data" | "busy"> & { agenda: boolean; byBranch: boolean };
function Pages({ page, total, go }: { page: number; total: number; go: (page: number) => void }) {
  const last = Math.ceil(total / limit);
  return last > 1 ? (
    <div className="spread">
      <button className="action" disabled={page === 1} onClick={() => go(page - 1)}>
        <ChevronLeft size={16} />
        Anterior
      </button>
      <span>
        Página {page} de {last}
      </span>
      <button className="action" disabled={page === last} onClick={() => go(page + 1)}>
        Próxima
        <ChevronRight size={16} />
      </button>
    </div>
  ) : null;
}
function BranchResults({
  report,
  open,
}: {
  report: BranchReport;
  open: (id: string, direct: boolean, compare: boolean) => void;
}) {
  const [page, setPage] = useState(1);
  const [failed, setFailed] = useState(false);
  const total = branchTotals(report.branches);
  const start = (page - 1) * limit;
  function download() {
    setFailed(false);
    try {
      const url = URL.createObjectURL(branchCsv(report));
      const a = document.createElement("a");
      a.href = url;
      a.download = "ramos-" + day(report.checked) + ".csv";
      document.body.append(a);
      try {
        a.click();
      } finally {
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      }
    } catch {
      setFailed(true);
    }
  }
  return (
    <section className="box" aria-label="Comparação de ramos">
      <p className="kicker">Carteira local · {stamp(report.checked)}</p>
      <h2>
        {report.label} · {scopes[report.scope]}
      </h2>
      <p role="status">
        {count(total.count)} cadastro(s) · {count(total.active + total.trial)} vigente(s) ·{" "}
        {count(total.due_7d)} a vencer em 7 dias
      </p>
      <p>
        {count(total.connections)} conexões vigentes · {brl(total.price)} em preços cadastrados
      </p>
      <p className="hint">
        Cada ramo reúne os cadastros da revenda indicada e dos seus descendentes. A carteira direta
        da origem aparece separada quando incluída. Os preços somam todos os cadastros filtrados,
        sem comprovar pagamentos. As conexões são contratadas. A previsão de sete dias inclui apenas
        vigentes.
      </p>
      {report.scope === "direct" && (
        <p className="hint">
          Para incluir as subrevendas, altere o alcance acima e compare novamente.
        </p>
      )}
      <div className="tools">
        {report.parent !== null && (
          <button className="action" onClick={() => open(report.parent!, false, true)}>
            <ChevronLeft size={16} />
            Subir um nível
          </button>
        )}
        {!!report.branches.length && (
          <button className="action" onClick={download}>
            <Download size={16} />
            Baixar resumo dos ramos
          </button>
        )}
      </div>
      <p className="hint">
        O CSV reúne todos os ramos da consulta por identificador local, sem nomes ou contatos. O
        identificador vazio representa o titular.
      </p>
      {failed && <p role="alert">Não foi possível preparar o arquivo.</p>}
      {!report.branches.length && <p className="note">Não há subrevendas nesta origem.</p>}
      {report.branches.slice(start, start + limit).map((b) => (
        <article className="line" key={b.id}>
          <div className="tools justify-between">
            <strong>
              {b.label} · {b.own ? "Carteira direta" : "Ramo completo"}
            </strong>
            <span className="tag">{count(b.count)} cadastro(s)</span>
          </div>
          <svg
            viewBox="0 0 100 2"
            preserveAspectRatio="none"
            className="h-2 w-full rounded-full bg-muted text-primary"
            aria-hidden="true"
          >
            <rect
              x={0}
              y={0}
              width={total.count ? (b.count * 100) / total.count : 0}
              height={2}
              fill="currentColor"
            />
          </svg>
          <p>
            Ativos {count(b.active)} · Testes vigentes {count(b.trial)} · Vencidos{" "}
            {count(b.expired)} · Suspensos {count(b.suspended)}
          </p>
          <p>
            Vencem em 7 dias {count(b.due_7d)} · Conexões vigentes {count(b.connections)} · Preços{" "}
            {brl(b.price)}
          </p>
          {b.id && <small>ID local {b.id}</small>}
          <div className="tools">
            {!b.own && (
              <button className="action" onClick={() => open(b.id, false, true)}>
                Abrir ramo
                <ChevronRight size={16} />
              </button>
            )}
            {!!b.count && (
              <button className="action" onClick={() => open(b.id, b.own, false)}>
                Detalhar cadastros
              </button>
            )}
          </div>
        </article>
      ))}
      <Pages page={page} total={report.branches.length} go={setPage} />
    </section>
  );
}
function Results({
  report,
  data,
  agenda,
}: {
  report: Report;
  data: Props["data"];
  agenda: boolean;
}) {
  const [group, setGroup] = useState<keyof typeof groups>("status"),
    [page, setPage] = useState(1),
    [error, setError] = useState("");
  const view = useMemo(() => {
    const plans = new Map(report.plans.map((p) => [p.id, p.name])),
      servers = new Map(data.servers.map((s) => [s.id, s.name])),
      owners = new Map(data.resellers.map((r) => [r.id, r.username]));
    const plan = (r: Row) => plans.get(r.plan_id) ?? r.plan_id,
      server = (r: Row) => servers.get(r.server_id) ?? r.server_id,
      who = (r: Row) => (r.reseller_id ? (owners.get(r.reseller_id) ?? r.reseller_id) : "Titular");
    const rows = agenda
      ? [...report.rows].sort((a, b) => a.expires_at - b.expires_at || a.id.localeCompare(b.id))
      : report.rows;
    const all = empty(),
      buckets = new Map<string, { label: string; totals: Totals }>();
    const groupFor = (r: Row): [string, string] => {
      switch (group) {
        case "status":
          return [r.status, states[r.status]];
        case "created":
          return [day(r.created_at), dateLabel(day(r.created_at))];
        case "expires":
          return [day(r.expires_at), dateLabel(day(r.expires_at))];
        case "reseller":
          return [r.reseller_id, who(r)];
        case "server":
          return [r.server_id, server(r)];
        case "plan":
          return [r.plan_id, plan(r) + " · " + server(r)];
      }
    };
    for (const r of rows) {
      add(all, r);
      if (agenda) continue;
      const [key, label] = groupFor(r),
        bucket = buckets.get(key) ?? { label, totals: empty() };
      add(bucket.totals, r);
      buckets.set(key, bucket);
    }
    const entries = [...buckets.entries()].sort(([a, x], [b, y]) =>
      group === "created" || group === "expires"
        ? a.localeCompare(b)
        : y.totals.count - x.totals.count || x.label.localeCompare(y.label, "pt-BR"),
    );
    return { rows, all, entries, plan, server, who };
  }, [report, data, group, agenda]);
  function download() {
    setError("");
    try {
      const url = URL.createObjectURL(csv(view.rows, report.plans, report.checked));
      const a = document.createElement("a");
      a.href = url;
      a.download = (agenda ? "vencimentos" : "clientes") + "-" + day(report.checked) + ".csv";
      document.body.append(a);
      try {
        a.click();
      } finally {
        a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      }
    } catch {
      setError("Não foi possível preparar o CSV. Reduza o período e consulte novamente.");
    }
  }
  const cards = [
    ["Cadastros", count(view.all.count), Users],
    ["Vigentes", count(view.all.current), CalendarDays],
    ["Conexões vigentes", count(view.all.connections), Network],
    ["Preços cadastrados", brl(view.all.price), Wallet],
  ] as const;
  const start = (page - 1) * limit;
  return (
    <div className="space-y-4">
      <section className="tiles" aria-label="Totais da consulta">
        {cards.map(([title, value, Icon]) => (
          <div className="tile" key={title}>
            <span className="tile-icon">
              <Icon size={19} />
            </span>
            <p>{title}</p>
            <strong>{value}</strong>
          </div>
        ))}
      </section>
      <section className="box">
        <div className="tools justify-between">
          <div>
            <p className="kicker">Carteira local · horário de Brasília</p>
            <p role="status">
              Consulta conferida em {stamp(report.checked)} · {count(view.all.count)} cadastro(s)
            </p>
          </div>
          {!!view.all.count && (
            <button className="action" onClick={download}>
              <Download size={16} />
              Baixar CSV completo
            </button>
          )}
        </div>
        <p className="hint">
          Vigentes incluem clientes ativos e testes em vigor. As conexões são contratadas. A soma
          dos preços inclui todos os cadastros filtrados, mesmo suspensos e vencidos, sem comprovar
          recebimentos.
        </p>
        {!!view.all.count && (
          <p className="hint">
            O CSV inclui todas as páginas da consulta, identificadores locais, nome do plano, datas,
            situação, modalidade, conexões e preço em centavos. Guarde o arquivo em local privado.
          </p>
        )}
        {error && (
          <p role="alert" className="note">
            {error}
          </p>
        )}
        {!view.all.count && <p className="note">Nenhum cadastro corresponde aos filtros.</p>}
      </section>
      {!!view.all.count &&
        (agenda ? (
          <section className="box" aria-label="Agenda consultada">
            <h2>Vencimentos em ordem de horário</h2>
            <p className="hint">
              A agenda inclui os cadastros do período selecionado, inclusive os suspensos. Use o
              filtro de situação para restringir a lista.
            </p>
            {view.rows.slice(start, start + limit).map((r, i) => {
              const d = day(r.expires_at),
                previous = i ? day(view.rows[start + i - 1].expires_at) : "";
              return (
                <div key={r.id}>
                  {d !== previous && (
                    <h3 className="mt-4 flex items-center gap-2">
                      <CalendarDays size={18} />
                      {dateLabel(d)}
                    </h3>
                  )}
                  <article className="line">
                    <div className="tools justify-between">
                      <strong>
                        {stamp(r.expires_at)} · {r.name || "Cadastro " + r.id.slice(0, 8)}
                      </strong>
                      <span className="tag">{states[r.status]}</span>
                    </div>
                    <p>
                      {view.plan(r)} · {view.server(r)} · {view.who(r)}
                    </p>
                    <p>
                      {brl(r.price_cents)} · Conexões {count(r.connections)} ·{" "}
                      {r.trial ? "Teste" : "Regular"}
                    </p>
                    <small>ID local {r.id}</small>
                  </article>
                </div>
              );
            })}
            <Pages page={page} go={setPage} total={view.rows.length} />
          </section>
        ) : (
          <section className="box" aria-label="Distribuição dos clientes">
            <div className="tools justify-between">
              <h2 className="flex items-center gap-2">
                <Layers size={18} />
                Distribuição dos clientes
              </h2>
              <label>
                Agrupar por
                <select
                  value={group}
                  onChange={(e) => {
                    setGroup(e.target.value as keyof typeof groups);
                    setPage(1);
                  }}
                >
                  {Object.entries(groups).map(([k, v]) => (
                    <option value={k} key={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {view.entries.slice(start, start + limit).map(([key, { label, totals: t }]) => (
              <article className="line" key={key}>
                <div className="tools justify-between">
                  <strong>{label}</strong>
                  <span>
                    {count(t.count)} ·{" "}
                    {(t.count / view.all.count).toLocaleString("pt-BR", {
                      style: "percent",
                      maximumFractionDigits: 1,
                    })}
                  </span>
                </div>
                <svg
                  viewBox="0 0 100 2"
                  preserveAspectRatio="none"
                  className="h-2 w-full rounded-full bg-muted text-primary"
                  aria-hidden="true"
                >
                  <rect
                    x={0}
                    y={0}
                    width={(100 * t.count) / view.all.count}
                    height={2}
                    fill="currentColor"
                  />
                </svg>
                <p className="hint">
                  Vigentes {count(t.current)} · Conexões vigentes {count(t.connections)} · Preços{" "}
                  {brl(t.price)}
                </p>
              </article>
            ))}
            <Pages page={page} go={setPage} total={view.entries.length} />
          </section>
        ))}
    </div>
  );
}
export function ClientReports({ agenda, byBranch, data, call, busy }: Props) {
  const defaults = () => (byBranch ? { ...initial(false), scope: "branch" } : initial(agenda));
  const [draft, setDraft] = useState(defaults),
    [query, setQuery] = useState<Filters | null>(draft);
  const [report, setReport] = useState<Report | null>(null),
    [comparison, setComparison] = useState(byBranch),
    [branches, setBranches] = useState<BranchReport | null>(null),
    [plans, setPlans] = useState<Plan[]>([]),
    [progress, setProgress] = useState(""),
    [error, setError] = useState("");
  const api = useRef(call);
  api.current = call;
  useEffect(() => {
    if (!query) return;
    let live = true;
    setReport(null);
    setBranches(null);
    setError("");
    setProgress("Consultando a carteira…");
    const load = comparison
      ? compare(api.current, query)
      : collect(api.current, query, () => live, setProgress);
    load
      .then((result) => {
        if (!live || !result) return;
        if ("branches" in result) {
          setPlans(result.plans);
          setBranches(result);
          return;
        }
        result.rows.reduce(add, empty());
        setPlans(result.plans);
        setReport(result);
      })
      .catch((e) => {
        if (live)
          setError(
            e instanceof ReportError
              ? e.message
              : "Consulta interrompida. Confira o acesso e tente novamente. Nenhuma lista parcial foi publicada.",
          );
      })
      .finally(() => {
        if (live) setProgress("");
      });
    return () => {
      live = false;
    };
  }, [query, data, comparison]);
  function change(next: Filters, submit = false, compareBranches = false) {
    setComparison(compareBranches);
    setDraft(next);
    setQuery(submit ? { ...next } : null);
    setProgress("");
    setReport(null);
    setBranches(null);
    setError("");
  }
  const field = (key: keyof Filters) => ({
    value: draft[key],
    onChange: (e: { target: { value: string } }) => change({ ...draft, [key]: e.target.value }),
  });
  function period(span: number, shift = 0) {
    const first = offset(
      shift && draft.expires_from ? draft.expires_from : day(Date.now() / 1000),
      shift,
    );
    change({ ...draft, expires_from: first, expires_to: offset(first, span - 1) }, true);
  }
  const dates = (which: "created" | "expires", label: string) => (
    <>
      <label>
        {label} de
        <input
          type="date"
          min="1970-01-01"
          max="2099-12-31"
          {...field((which + "_from") as keyof Filters)}
        />
      </label>
      <label>
        {label} até
        <input
          type="date"
          min="1970-01-01"
          max="2099-12-31"
          {...field((which + "_to") as keyof Filters)}
        />
      </label>
    </>
  );
  return (
    <div className="space-y-5">
      <section className="box">
        <p className="kicker">Clientes · consulta local</p>
        <h2>{agenda ? "Período de vencimento" : "Filtros da carteira"}</h2>
        <p className="hint">
          As datas incluem o primeiro e o último dia em São Paulo. Selecione o titular ou uma
          revenda para definir o alcance da consulta.{" "}
          {agenda
            ? "A consulta não dispara mensagens nem renovações."
            : "As situações refletem a leitura atual, mesmo ao consultar cadastros antigos."}
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            change(draft, true, byBranch);
          }}
        >
          <fieldset className="space-y-4" disabled={busy}>
            {agenda && (
              <div className="tools">
                <button className="action" type="button" onClick={() => period(7, -7)}>
                  <ChevronLeft size={15} />7 dias antes
                </button>
                <button className="action" type="button" onClick={() => period(1)}>
                  Hoje
                </button>
                <button className="action" type="button" onClick={() => period(7)}>
                  Hoje e mais 6 dias
                </button>
                <button className="action" type="button" onClick={() => period(30)}>
                  Hoje e mais 29 dias
                </button>
                <button className="action" type="button" onClick={() => period(7, 7)}>
                  7 dias depois
                  <ChevronRight size={15} />
                </button>
              </div>
            )}
            <div className="fields">
              {agenda ? dates("expires", "Vencimento") : dates("created", "Cadastro")}
              <label>
                Responsável direto
                <select {...field("reseller_id")}>
                  <option value="*">Todos</option>
                  <option value="">Titular</option>
                  {data.resellers.map((r) => (
                    <option key={r.id} value={r.id}>
                      {owner(data, r.id)}
                    </option>
                  ))}
                </select>
              </label>
              {draft.reseller_id !== "*" && (
                <label>
                  Alcance da carteira
                  <select {...field("scope")}>
                    {Object.entries(scopes).map(([key, name]) => (
                      <option value={key} key={key}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label>
                Situação
                <select {...field("status")}>
                  <option value="">Todas</option>
                  {Object.entries(states).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <details>
              <summary>
                Outros filtros
                {draft.q ||
                draft.trial ||
                draft.server_id ||
                draft.plan_id ||
                draft.connections ||
                (agenda
                  ? draft.created_from || draft.created_to
                  : draft.expires_from || draft.expires_to)
                  ? " · preenchidos"
                  : ""}
              </summary>
              <div className="fields">
                {agenda ? dates("created", "Cadastro") : dates("expires", "Vencimento")}
                <label>
                  Buscar na carteira
                  <input
                    type="search"
                    maxLength={128}
                    placeholder="Nome ou usuário"
                    {...field("q")}
                  />
                </label>
                <label>
                  Servidor
                  <select {...field("server_id")}>
                    <option value="">Todos</option>
                    {data.servers.map((s) => (
                      <option value={s.id} key={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Plano do cadastro
                  <select {...field("plan_id")}>
                    <option value="">Todos</option>
                    {plans.map((p) => (
                      <option value={p.id} key={p.id}>
                        {p.name} ·{" "}
                        {data.servers.find((s) => s.id === p.server_id)?.name || p.server_id}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Modalidade
                  <select {...field("trial")}>
                    <option value="">Todas</option>
                    <option value="0">Regular</option>
                    <option value="1">Teste</option>
                  </select>
                </label>
                <label>
                  Conexões por cadastro
                  <input type="number" min={1} max={100000} {...field("connections")} />
                </label>
              </div>
            </details>
            <div className="tools">
              <button className="action primary" disabled={!!progress}>
                {byBranch ? (
                  <>
                    <Network size={16} />
                    Comparar ramos
                  </>
                ) : (
                  <>
                    <Search size={16} />
                    Consultar carteira
                  </>
                )}
              </button>
              <button
                type="button"
                className="action"
                disabled={!!progress}
                onClick={() => change(draft, true, !byBranch)}
              >
                {byBranch ? (
                  <>
                    <Search size={16} />
                    Consultar carteira
                  </>
                ) : (
                  <>
                    <Network size={16} />
                    Comparar ramos
                  </>
                )}
              </button>
              <button
                className="action"
                type="button"
                onClick={() => change(defaults(), true, byBranch)}
              >
                Restaurar filtros
              </button>
              {progress && (
                <button type="button" className="action" onClick={() => change(draft)}>
                  Cancelar consulta
                </button>
              )}
            </div>
          </fieldset>
        </form>
      </section>
      {progress && <p role="status">{progress}</p>}
      {!query && (
        <p className="hint">
          Consulte a carteira para atualizar os resultados e liberar a exportação.
        </p>
      )}
      {error && (
        <p role="alert" className="note">
          {error}
        </p>
      )}
      {branches && (
        <BranchResults
          report={branches}
          open={(id, direct, compareBranches) =>
            change(
              { ...draft, reseller_id: id, scope: direct ? "direct" : "branch" },
              true,
              compareBranches,
            )
          }
        />
      )}
      {report && <Results report={report} data={data} agenda={agenda} />}
    </div>
  );
}
