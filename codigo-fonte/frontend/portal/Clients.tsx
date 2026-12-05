import { scopes } from "./client-report";
import { RulesForm } from "./ClientSettings";
import { useState, useEffect, useRef } from "react";
import { Copy, RefreshCw, Plus, Search, Save } from "lucide-react";
import { XuiStrongPasswordField } from "../src/components/XuiStrongPasswordField";
import { BusinessProps, brl, owner, stamp } from "./business-types";
import "./clients.css";

const units = { minutes: "Minutos", hours: "Horas", days: "Dias", months: "Meses", years: "Anos" };
const limits = { minutes: 525600, hours: 525600, days: 525600, months: 120, years: 10 };
const statuses = { active: "Ativo", expired: "Vencido", trial: "Teste", suspended: "Suspenso" };
const verbs: Record<string, string> = {
  "clients.save": "Cadastro ou edição",
  "clients.renew": "Renovação",
  "clients.suspend": "Alteração de bloqueio",
  "clients.plan": "Plano",
  "clients.rules": "Preferências",
};
type Revision = { id: string; revision: number };
type Plan = Revision & {
  name: string;
  server_id: string;
  price_cents: number;
  connections: number;
  amount: number;
  unit: keyof typeof units;
  trial: number;
  adult: number;
  active: number;
};
type Client = Revision & {
  name: string;
  username: string;
  email: string;
  telegram: string;
  whatsapp: string;
  notes: string;
  server_id: string;
  reseller_id: string;
  plan_id: string;
  expires_at: number;
  created_at: number;
  suspended: number;
  trial: number;
  connections: number;
  price_cents: number;
  status: keyof typeof statuses;
  inherited: boolean;
};
const eligible = (plan: Plan, client?: Client) =>
  !!plan.active &&
  (!client || (client.server_id === plan.server_id && (!!client.trial || !plan.trial)));
type Result = {
  items: Client[];
  total: number;
  page: number;
  plans: Plan[];
  rules: { format: string; length: number; blocked: string[] };
  history: {
    object_id: string;
    operation: string;
    at: number;
    old_expiry: number | null;
    new_expiry: number | null;
    price_cents: number | null;
  }[];
};
type Edit = { mode: "plan"; item?: Plan } | { mode: "client" | "renew"; item?: Client };
const grid = "grid gap-4 sm:grid-cols-2",
  row = "flex flex-wrap items-center gap-2";
const rev = (x?: Revision) => (x ? { id: x.id, revision: x.revision } : {});
const local = (n: number) => {
  const d = new Date(n * 1000);
  return new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
};
const entries = (o: Record<string, string>) =>
  Object.entries(o).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ));
function Switch({ name, title, on }: { name: string; title: string; on: boolean }) {
  return (
    <label className="cl-switch">
      <input name={name} type="checkbox" role="switch" defaultChecked={on} />
      {title}
    </label>
  );
}
type RenewalComparison = {
  as_of: number;
  timezone: string;
  previous: number;
  converting_trial: boolean;
  local: { base: number; expires_at: number | null };
  engine: {
    base: number;
    expires_at: number;
    strategy: "active_extension" | "expired_extension" | "trial_conversion";
  } | null;
  engine_reason: string | null;
  difference_seconds: number | null;
};
function interval(seconds: number) {
  const whole = Math.abs(seconds);
  return [
    [Math.floor(whole / 86400), "d"],
    [Math.floor(whole / 3600) % 24, "h"],
    [Math.floor(whole / 60) % 60, "min"],
    [whole % 60, "s"],
  ]
    .filter(([n]) => n !== 0)
    .map(([n, u]) => n + " " + u)
    .join(" ");
}
function RenewalComparisonPanel({
  client,
  plan,
  call,
  data,
  confirm,
}: {
  client: Client;
  plan: Plan;
  call: BusinessProps["call"];
  data: BusinessProps["data"];
  confirm: (values: object) => void;
}) {
  const [comparison, setComparison] = useState<RenewalComparison | null>(null),
    [error, setError] = useState(""),
    [tick, setTick] = useState(0);
  const api = useRef(call);
  api.current = call;
  const id = client.id,
    revision = client.revision,
    plan_id = plan.id,
    plan_revision = plan.revision;
  useEffect(() => {
    let live = true;
    setComparison(null);
    setError("");
    api
      .current<RenewalComparison>("clients.renew_preview", { id, revision, plan_id, plan_revision })
      .then((value) => {
        if (live) setComparison(value);
      })
      .catch((e) => {
        if (live)
          setError(
            e?.safeDetail && typeof e.message === "string" && e.message.length <= 260
              ? e.message
              : "Não foi possível comparar os prazos. Confira o acesso e atualize a carteira.",
          );
      });
    return () => {
      live = false;
    };
  }, [id, revision, plan_id, plan_revision, tick, data]);
  const recalculate = (
    <button
      type="button"
      className="action"
      onClick={() => {
        setComparison(null);
        setTick((t) => t + 1);
      }}
    >
      <RefreshCw size={16} />
      Recalcular prazos
    </button>
  );
  if (error)
    return (
      <div role="alert">
        <p className="note">
          {error} Se o cadastro mudou, cancele e reabra a renovação após atualizar a lista.
        </p>
        {recalculate}
      </div>
    );
  if (!comparison) return <p role="status">Conferindo os prazos da renovação…</p>;
  const {
    as_of,
    previous,
    timezone,
    local,
    engine,
    engine_reason,
    converting_trial,
    difference_seconds: delta,
  } = comparison;
  return (
    <section aria-label="Comparação de vencimentos" className="space-y-4">
      <div>
        <h3>Comparação de vencimentos</h3>
        <p>
          {client.username} · Vencimento na carteira em {stamp(previous)}
        </p>
        <p className="hint">
          Cálculo de {stamp(as_of)} · Fuso {timezone}. Os dois cálculos usam as datas e a duração da
          carteira. O servidor XUI não foi consultado.
        </p>
      </div>
      <div className={grid}>
        <article className="rounded-xl border border-primary p-4">
          <p className="kicker">Carteira local</p>
          <strong className="text-lg">
            {local.expires_at ? stamp(local.expires_at) : "Prazo indisponível"}
          </strong>
          <p className="hint">
            Base em {stamp(local.base)}. A carteira soma o prazo à data mais tardia entre o
            vencimento e o momento da confirmação.
          </p>
          {!local.expires_at && (
            <p role="alert">
              O prazo ultrapassa o limite de data da carteira. Escolha outro plano.
            </p>
          )}
        </article>
        <article className="rounded-xl border bg-muted/30 p-4">
          <p className="kicker">Motor de datas XUI · referência</p>
          <strong className="text-lg">
            {engine ? stamp(engine.expires_at) : "Sem data de referência"}
          </strong>
          {engine ? (
            <p className="hint">
              Base em {stamp(engine.base)}.{" "}
              {engine.strategy === "trial_conversion"
                ? "A conversão de teste começa no instante do cálculo."
                : engine.strategy === "active_extension"
                  ? "O prazo começa no vencimento vigente."
                  : "O prazo vencido recomeça no instante do cálculo."}
            </p>
          ) : (
            <p className="hint">{engine_reason}</p>
          )}
        </article>
      </div>
      {converting_trial && (
        <p className="note">
          Conversão de teste para plano regular. A carteira preserva o tempo restante. O motor de
          referência conta o plano regular a partir de agora.
        </p>
      )}
      {delta === null ? (
        <p className="note">Não há dois prazos válidos para comparar.</p>
      ) : delta === 0 ? (
        <p className="tag">As datas coincidem nesta consulta.</p>
      ) : (
        <p className="note">
          Datas diferentes. O motor de referência termina {interval(delta)}{" "}
          {delta < 0 ? "antes" : "depois"} da carteira.{" "}
          {converting_trial && engine && engine.base !== local.base
            ? "A conversão usa outra data de partida."
            : "Regras de calendário e de horário local podem alterar o prazo."}
        </p>
      )}
      <p className="hint">
        O resultado de referência não confirma o contrato, o fuso nem a regra do servidor remoto. A
        confirmação atualiza somente a carteira, sem cobrança. O prazo local é recalculado ao salvar
        e pode avançar se o cadastro já venceu.
      </p>
      <div className={row}>
        <button
          type="button"
          className="action primary"
          disabled={!local.expires_at}
          onClick={() => confirm({ id, revision, plan_id, plan_revision, confirm: true })}
        >
          Confirmar renovação local
        </button>
        {recalculate}
      </div>
    </section>
  );
}
function ClientHistory({ client, call }: { client: Client; call: BusinessProps["call"] }) {
  type History = Pick<Result, "history" | "page" | "total"> & { until_seq: number };
  const [request, setRequest] = useState<{ page: number; until_seq?: number } | null>(null);
  const [result, setResult] = useState<History | null>(null);
  const [error, setError] = useState(false);
  const api = useRef(call);
  api.current = call;
  useEffect(() => {
    if (!request) return;
    let live = true;
    api
      .current<History>("clients.read", { journal_for: client.id, ...request })
      .then((value) => {
        if (live) setResult(value);
      })
      .catch(() => {
        if (live) setError(true);
      });
    return () => {
      live = false;
    };
  }, [client.id, request]);
  function load(next: typeof request) {
    setResult(null);
    setError(false);
    setRequest(next);
  }
  return (
    <details className="mt-4" onToggle={(e) => load(e.currentTarget.open ? { page: 1 } : null)}>
      <summary>Histórico recente</summary>
      <p>Cadastro em {stamp(client.created_at)} (Brasília)</p>
      {error ? (
        <p role="alert">Não foi possível consultar o histórico.</p>
      ) : (
        request && !result && <p role="status">Consultando histórico…</p>
      )}
      {result && (
        <>
          <small>
            {result.total} evento(s) do cadastro · Página {result.page} de{" "}
            {Math.max(1, Math.ceil(result.total / 25))}
          </small>
          {result.history.map((h, i) => (
            <p key={i} className="line">
              {stamp(h.at)} · {verbs[h.operation] || h.operation} · {brl(h.price_cents ?? 0)} ·{" "}
              {h.old_expiry ? stamp(h.old_expiry) + " → " : ""}
              {h.new_expiry && stamp(h.new_expiry)}
            </p>
          ))}
          {result.total > 25 && (
            <div className={row}>
              <button
                className="action"
                disabled={result.page === 1}
                onClick={() => load({ page: result.page - 1, until_seq: result.until_seq })}
              >
                Eventos mais novos
              </button>
              <button
                className="action"
                disabled={result.page * 25 >= result.total}
                onClick={() => load({ page: result.page + 1, until_seq: result.until_seq })}
              >
                Eventos anteriores
              </button>
            </div>
          )}
        </>
      )}
      <button
        className="action"
        disabled={!!request && !result && !error}
        onClick={() => load({ page: 1 })}
      >
        Atualizar histórico
      </button>
    </details>
  );
}

export function Clients({
  data,
  busy,
  call,
  refresh,
  run,
  notify,
  plansOnly,
}: BusinessProps & { plansOnly: boolean }) {
  const [result, setResult] = useState<Result | null>(null),
    [error, setError] = useState(""),
    [edit, setEdit] = useState<Edit | null>(null);
  const [filter, setFilter] = useState<Record<string, unknown>>({}),
    [tick, setTick] = useState(0);
  const [user, setUser] = useState(""),
    [password, setPassword] = useState(""),
    [assigned, setAssigned] = useState(""),
    [pid, setPid] = useState("");
  const [unit, setUnit] = useState<Plan["unit"]>("months");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const field = (name: string, fallback = "") => ({
    value: draft[name] ?? fallback,
    onChange: (e: { target: { value: string } }) => {
      const value = e.target.value;
      setDraft((v) => ({ ...v, [name]: value }));
    },
  });
  function clearFilters() {
    setDraft({});
    setFilter({});
  }
  const api = useRef(call);
  api.current = call;
  const target = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    let live = true;
    setError("");
    api
      .current<Result>("clients.read", filter)
      .then((r) => {
        if (live) setResult(r);
      })
      .catch((e) => {
        if (live) setError(e.message || "Falha ao consultar a carteira.");
      });
    return () => {
      live = false;
    };
  }, [filter, tick, data]);
  useEffect(() => {
    if (edit) target.current?.focus();
  }, [edit]);
  function open(e: Edit | null) {
    const c = e && e.mode !== "plan" ? e.item : undefined;
    setUser(c?.username || "");
    setPassword("");
    setAssigned(c?.reseller_id || "");
    setPid(c?.plan_id || "");
    if (e?.mode === "plan") setUnit(e.item?.unit ?? "months");
    setEdit(e);
  }
  const write = (action: string, payload: object) =>
    run(async () => {
      const saved = await call<{ expires_at?: number }>("clients." + action, payload);
      open(null);
      notify(
        action === "renew" && saved.expires_at
          ? "Renovação local registrada. Vencimento em " + stamp(saved.expires_at) + " (Brasília)."
          : "Alteração registrada na empresa.",
      );
      await refresh();
    });
  if (error)
    return (
      <div className="box" role="alert">
        {error}{" "}
        <button className="action" onClick={() => setTick((t) => t + 1)}>
          Tentar novamente
        </button>
        {!plansOnly && (
          <button className="action" onClick={clearFilters}>
            Limpar filtros
          </button>
        )}
      </div>
    );
  if (!result) return <p role="status">Consultando a carteira…</p>;
  const { plans, items, total, page, rules } = result;
  const servers = data.servers.map((s) => (
    <option key={s.id} value={s.id}>
      {s.name}
    </option>
  ));
  const p = plans.find((x) => x.id === pid);
  const dealers = data.resellers.map((r) => (
    <option
      key={r.id}
      value={r.id}
      disabled={!!edit && (!!r.effective_blocked || (!!p && !r.server_ids.includes(p.server_id)))}
    >
      {r.name || r.username} · {r.username}
      {r.effective_blocked
        ? " (bloqueada)"
        : edit && p && !r.server_ids.includes(p.server_id)
          ? " (sem este servidor)"
          : ""}
    </option>
  ));
  const serverName = (id: string) =>
    data.servers.find((s) => s.id === id)?.name || "Servidor indisponível";
  const planName = (id: string) => plans.find((p) => p.id === id)?.name || "Plano indisponível";
  const options = (list: Plan[]) =>
    list.map((x) => (
      <option key={x.id} value={x.id}>
        {x.name} · {serverName(x.server_id)} · {brl(x.price_cents)}
      </option>
    ));
  const cancel = (
    <button type="button" className="action" onClick={() => open(null)}>
      Cancelar
    </button>
  );
  const save = (
    <button className="action primary">
      <Save size={16} />
      Salvar {plansOnly ? "plano" : "cliente"}
    </button>
  );
  const privacy = (
    <p className="hint">
      A carteira registra condições comerciais da empresa. As alterações ficam no Gestor, sem
      comandos ao XUI, cobrança ou movimentação de créditos.
    </p>
  );
  if (edit?.mode === "plan" && plansOnly) {
    const x = edit.item;
    return (
      <section className="box">
        <h2 ref={target} tabIndex={-1}>
          {x ? "Editar plano" : "Novo plano de clientes"}
        </h2>
        {privacy}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            write("plan", {
              ...rev(x),
              name: f.get("name"),
              server_id: x?.server_id || f.get("server"),
              price_cents: Math.round(Number(f.get("price")) * 100),
              connections: Number(f.get("connections")),
              amount: Number(f.get("amount")),
              unit: f.get("unit"),
              active: f.has("active"),
              adult: f.has("adult"),
              trial: f.has("trial"),
            });
          }}
        >
          <fieldset disabled={busy} className={grid}>
            <label>
              Nome do plano
              <input name="name" required maxLength={120} defaultValue={x?.name} />
            </label>
            <label>
              Servidor do plano
              <select name="server" required disabled={!!x} defaultValue={x?.server_id || ""}>
                <option value="">Selecione</option>
                {servers}
              </select>
            </label>
            <label>
              Preço do plano (R$)
              <input
                type="number"
                name="price"
                min="0"
                max="99999999.99"
                step=".01"
                required
                defaultValue={x ? x.price_cents / 100 : undefined}
              />
            </label>
            <label>
              Conexões por cliente
              <input
                type="number"
                name="connections"
                min={1}
                max={100000}
                required
                defaultValue={x?.connections || 1}
              />
            </label>
            <label>
              Duração
              <input
                type="number"
                name="amount"
                min={1}
                max={limits[unit]}
                required
                defaultValue={x?.amount || 1}
              />
            </label>
            <label>
              Unidade de duração
              <select
                name="unit"
                value={unit}
                onChange={(e) => setUnit(e.target.value as Plan["unit"])}
              >
                {entries(units)}
              </select>
            </label>
            <Switch name="active" on={!x || !!x.active} title="Plano disponível" />
            <Switch name="trial" on={!!x?.trial} title="Período de teste" />
            <Switch name="adult" on={!!x?.adult} title="Conteúdo adulto" />
          </fieldset>
          <p className="hint">
            O limite é de {limits[unit].toLocaleString("pt-BR")} {units[unit].toLowerCase()},
            respeitando o vencimento máximo em 2099. A alteração vale para os próximos cadastros,
            edições e renovações que utilizarem este plano.
          </p>
          <fieldset disabled={busy} className={row}>
            {save}
            {cancel}
          </fieldset>
        </form>
      </section>
    );
  }
  if (plansOnly)
    return (
      <section className="box">
        <div className={row}>
          <h2>Planos de clientes</h2>
          <button
            className="action primary"
            disabled={busy || !servers.length}
            onClick={() => open({ mode: "plan" })}
          >
            <Plus size={16} />
            Novo plano
          </button>
        </div>
        {privacy}
        {!servers.length && <p>Cadastre um servidor para criar planos.</p>}
        {!plans.length && <p className="line">Nenhum plano cadastrado.</p>}
        {plans.map((x) => (
          <article className="line" key={x.id}>
            <h3>
              {x.name} · {brl(x.price_cents)}
            </h3>
            <p>
              {serverName(x.server_id)} · {x.amount} {units[x.unit].toLowerCase()} · Conexões{" "}
              {x.connections}
            </p>
            <p className="hint">
              {x.active ? "Disponível" : "Inativo"} · {x.trial ? "Teste" : "Regular"} ·{" "}
              {x.adult ? "Com conteúdo adulto" : "Sem conteúdo adulto"}
            </p>
            <button className="action" onClick={() => open({ mode: "plan", item: x })}>
              Editar plano
            </button>
          </article>
        ))}
      </section>
    );
  if (edit && edit.mode !== "plan") {
    const x = edit.item,
      renew = edit.mode === "renew",
      authorized =
        !assigned ||
        data.resellers.some(
          (r) =>
            r.id === assigned && !r.effective_blocked && !!p && r.server_ids.includes(p.server_id),
        ),
      available = plans.filter((a) => eligible(a, x)),
      valid = !!p && eligible(p, x);
    return (
      <section className="box">
        <h2 ref={target} tabIndex={-1}>
          {renew ? "Renovar na carteira" : x ? "Editar cliente" : "Novo cliente"}
        </h2>
        {privacy}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (renew || !valid || !p || !authorized) return;
            const f = new FormData(e.currentTarget),
              base = { ...rev(x), plan_id: p.id, plan_revision: p.revision };
            write("save", {
              ...base,
              username: user,
              password,
              name: f.get("name"),
              email: f.get("email"),
              whatsapp: f.get("whatsapp"),
              telegram: f.get("telegram"),
              notes: f.get("notes"),
              reseller_id: assigned,
              expires_at: f.get("expiry") ? Date.parse(String(f.get("expiry"))) / 1000 : null,
              price_cents: f.get("price") ? Math.round(Number(f.get("price")) * 100) : null,
            });
          }}
        >
          <fieldset disabled={busy} className="min-w-0 space-y-4">
            <label>
              Plano do cliente
              <select value={valid ? pid : ""} onChange={(e) => setPid(e.target.value)} required>
                <option value="">Selecione o plano</option>
                {options(available)}
              </select>
            </label>
            {!available.length && (
              <p className="hint">
                Cadastre ou ative um plano compatível para este servidor em Sistema → Planos.
              </p>
            )}
            {valid && p && (
              <p className="hint">
                {p.amount} {units[p.unit].toLowerCase()} · Conexões {p.connections} ·{" "}
                {p.trial ? "Teste" : "Regular"} ·{" "}
                {p.adult ? "Inclui conteúdo adulto" : "Sem conteúdo adulto"}
              </p>
            )}
            {renew && x ? (
              valid && p ? (
                <RenewalComparisonPanel
                  key={JSON.stringify([x.id, x.revision, p.id, p.revision])}
                  client={x}
                  plan={p}
                  call={call}
                  data={data}
                  confirm={(values) => write("renew", values)}
                />
              ) : null
            ) : (
              <>
                <div className={grid}>
                  <label>
                    Responsável
                    <select
                      name="owner"
                      value={assigned}
                      onChange={(e) => setAssigned(e.target.value)}
                    >
                      <option value="">Titular</option>
                      {dealers}
                    </select>
                  </label>
                  <label>
                    Preço individual (R$)
                    <input
                      type="number"
                      min="0"
                      step=".01"
                      max="99999999.99"
                      name="price"
                      placeholder="Usar preço do plano"
                      defaultValue={x ? x.price_cents / 100 : undefined}
                    />
                  </label>
                  <label>
                    Vencimento no horário deste dispositivo
                    <input
                      type="datetime-local"
                      step="1"
                      name="expiry"
                      defaultValue={x ? local(x.expires_at) : ""}
                      required={!!x}
                    />
                    {!x && <small>Deixe vazio para calcular pelo plano.</small>}
                  </label>
                  <label>
                    Usuário do cliente
                    <input
                      required
                      minLength={4}
                      maxLength={128}
                      value={user}
                      autoComplete="off"
                      onChange={(e) => setUser(e.target.value)}
                    />
                  </label>
                </div>
                <div className={row}>
                  <button
                    type="button"
                    className="action"
                    disabled={!valid}
                    onClick={() =>
                      run(async () =>
                        setUser(
                          (
                            await call<{ username: string }>("clients.suggest", {
                              format: rules.format,
                              length: rules.length,
                              server_id: p!.server_id,
                            })
                          ).username,
                        ),
                      )
                    }
                  >
                    <RefreshCw size={16} />
                    Gerar usuário
                  </button>
                  <button
                    type="button"
                    className="action"
                    disabled={!user}
                    onClick={() =>
                      run(async () => {
                        await navigator.clipboard.writeText(user);
                        notify("Usuário copiado.");
                      })
                    }
                  >
                    <Copy size={16} />
                    Copiar usuário
                  </button>
                </div>
                <XuiStrongPasswordField
                  label="Senha do cliente"
                  required={!x}
                  editing={!!x}
                  minimum={12}
                  maximum={128}
                  value={password}
                  onChange={setPassword}
                />
                <p className="hint">
                  Guarde a senha antes de salvar. Ela fica criptografada e não será exibida na
                  consulta.
                </p>
                <div className={grid}>
                  <label>
                    Nome do cliente
                    <input name="name" maxLength={120} defaultValue={x?.name} />
                  </label>
                  <label>
                    E-mail do cliente
                    <input type="email" name="email" defaultValue={x?.email} />
                  </label>
                  <label>
                    WhatsApp
                    <input name="whatsapp" maxLength={32} defaultValue={x?.whatsapp} />
                  </label>
                  <label>
                    Telegram
                    <input name="telegram" maxLength={80} defaultValue={x?.telegram} />
                  </label>
                </div>
                <label>
                  Observações
                  <textarea name="notes" maxLength={2000} defaultValue={x?.notes} />
                </label>
              </>
            )}
            <div className={row}>
              {renew ? null : authorized ? (
                save
              ) : (
                <p role="alert">
                  Selecione um responsável liberado com acesso ao servidor deste plano.
                </p>
              )}
              {cancel}
            </div>
          </fieldset>
        </form>
      </section>
    );
  }
  return (
    <div className="space-y-4">
      <section className="box">
        <div className={row}>
          <h2>Carteira de clientes</h2>
          <button
            className="action primary"
            disabled={busy || !plans.some((x) => x.active)}
            onClick={() => open({ mode: "client" })}
          >
            <Plus size={16} />
            Novo cliente
          </button>
        </div>
        {privacy}
        {!plans.some((x) => x.active) && (
          <p className="note">Cadastre um servidor e disponibilize um plano em Sistema → Planos.</p>
        )}
        <details className="line">
          <summary>Geração de usuários</summary>
          <RulesForm rules={rules} busy={busy} save={(d) => write("rules", d)} />
        </details>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const next: Record<string, unknown> = {};
            new FormData(e.currentTarget).forEach((v, k) => {
              if (k === "reseller_id" && v === "*") return;
              if (k.endsWith("_from") || k.endsWith("_to")) {
                if (v)
                  next[k] = Date.parse(v + (k.endsWith("_to") ? "T23:59:59" : "T00:00:00")) / 1000;
              } else next[k] = v;
            });
            setFilter(next);
          }}
        >
          <div className={grid}>
            <label>
              Buscar na carteira
              <input
                name="q"
                {...field("q")}
                maxLength={128}
                placeholder="Nome, usuário, e-mail ou WhatsApp"
              />
            </label>
            <label>
              Situação
              <select name="status" {...field("status")}>
                <option value="">Todas</option>
                {entries(statuses)}
              </select>
            </label>
          </div>
          <details>
            <summary>
              Mais filtros
              {Object.entries(filter).some(
                ([k, v]) =>
                  !["q", "status", "page"].includes(k) && (v !== "" || k === "reseller_id"),
              )
                ? " · aplicados"
                : ""}
            </summary>
            <div className={grid}>
              <label>
                Servidor
                <select name="server_id" {...field("server_id")}>
                  <option value="">Todos</option>
                  {servers}
                </select>
              </label>
              <label>
                Plano
                <select name="plan_id" {...field("plan_id")}>
                  <option value="">Todos</option>
                  {options(plans)}
                </select>
              </label>
              <label>
                Responsável
                <select name="reseller_id" {...field("reseller_id", "*")}>
                  <option value="*">Todos</option>
                  <option value="">Titular</option>
                  {dealers}
                </select>
              </label>
              {(draft.reseller_id ?? "*") !== "*" && (
                <label>
                  Alcance da carteira
                  <select name="scope" {...field("scope", "direct")}>
                    {entries(scopes)}
                  </select>
                </label>
              )}
              <label>
                Tipo
                <select name="trial" {...field("trial")}>
                  <option value="">Todos</option>
                  <option value="1">Teste</option>
                  <option value="0">Regular</option>
                </select>
              </label>
              <label>
                Conexões
                <input type="number" min={1} name="connections" {...field("connections")} />
              </label>
              {["created_from", "created_to", "expires_from", "expires_to"].map((k, i) => (
                <label key={k}>
                  {["Cadastro de", "Cadastro até", "Vencimento de", "Vencimento até"][i]}
                  <input type="date" name={k} {...field(k)} />
                </label>
              ))}
            </div>
            <p className="hint">Os filtros de data usam o horário deste dispositivo.</p>
          </details>
          <div className={row}>
            <button className="action">
              <Search size={16} />
              Filtrar clientes
            </button>
            <button type="button" className="action" onClick={clearFilters}>
              Limpar filtros
            </button>
            <span aria-live="polite">{total} registro(s)</span>
          </div>
        </form>
      </section>
      {items.map((x) => (
        <article className="box" key={x.id}>
          <div className="kicker">
            {statuses[x.status]} {x.inherited ? "· Bloqueio da revenda" : ""}
          </div>
          <h3>
            {x.username} {x.name && "· " + x.name}
          </h3>
          <p>
            {planName(x.plan_id)} · {serverName(x.server_id)} · {brl(x.price_cents)} · Conexões{" "}
            {x.connections}
          </p>
          <p className="hint">
            {owner(data, x.reseller_id)} · Vencimento em {stamp(x.expires_at)} (Brasília)
          </p>
          <div className={row}>
            <button className="action" onClick={() => open({ mode: "client", item: x })}>
              Editar cliente
            </button>
            <button
              className="action"
              disabled={busy}
              onClick={() => write("suspend", { ...rev(x), suspended: !x.suspended })}
            >
              {x.suspended ? "Reativar na carteira" : "Suspender na carteira"}
            </button>
            <button
              className="action"
              disabled={busy || !!x.suspended || x.inherited || !plans.some((a) => eligible(a, x))}
              onClick={() => open({ mode: "renew", item: x })}
            >
              Renovar na carteira
            </button>
          </div>
          <ClientHistory key={x.revision} client={x} call={call} />
        </article>
      ))}
      {(page > 1 || total > 25) && (
        <div className={row}>
          <button
            className="action"
            disabled={page === 1}
            onClick={() => setFilter({ ...filter, page: page - 1 })}
          >
            Anterior
          </button>
          Página {page}
          <button
            className="action"
            disabled={page * 25 >= total}
            onClick={() => setFilter({ ...filter, page: page + 1 })}
          >
            Próxima
          </button>
        </div>
      )}
    </div>
  );
}
