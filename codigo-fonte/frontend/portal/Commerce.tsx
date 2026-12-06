import { useState, useMemo, useEffect, type ReactNode, type FormEvent } from "react";
import {
  Plus,
  Pencil,
  Network,
  Lock,
  Unlock,
  Calculator,
  ArrowRight,
  Search,
  Undo2,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import {
  XuiCommercialSwitch as Switch,
  XuiCommercialExclusiveSwitches as Choices,
} from "../src/components/XuiCommercialSwitch";
import {
  brl,
  credits,
  dateLabel,
  stamp,
  day,
  owner,
  type BusinessProps,
  type Business,
  type Reseller,
  type MonthlyPlan,
} from "./business-types";

const modes = { connection: "Por conexão", fixed: "Valor fixo", plan: "Plano mensalista" };
const reload = { difference: "Completar até a meta", add: "Cumulativa" };
const basic = [
  { value: "connection", label: modes.connection },
  { value: "fixed", label: modes.fixed },
];
const lab = (
  <p className="note">
    <strong>Homologação comercial.</strong> Os lançamentos ficam registrados nesta empresa. Eles não
    movimentam dinheiro, não geram Pix e não alteram contas ou saldos no XUI.
  </p>
);
const limited = (r: Reseller) => !r.permissions.includes("credits.infinite");
type Values = Record<string, string>;
const read = (e: FormEvent<HTMLFormElement>) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Values;
};
function units(text: string) {
  if (!/^\d+(?:[.,]\d{1,2})?$/.test(text)) throw new Error("Valor inválido");
  const [n, f = ""] = text.split(/[.,]/);
  const v = Number(n + f.padEnd(2, "0"));
  if (!Number.isSafeInteger(v)) throw new Error("Valor fora do limite");
  return v;
}
function Num({
  name,
  label,
  n = 0,
  min = 0,
  max,
  decimal = false,
}: {
  name: string;
  label: string;
  n?: number | string;
  min?: number;
  max?: number;
  decimal?: boolean;
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        required
        type="number"
        min={min}
        max={max}
        inputMode={decimal ? "decimal" : "numeric"}
        step={decimal ? 0.01 : 1}
        defaultValue={n}
      />
    </label>
  );
}
function Text({
  label,
  name,
  value = "",
  type = "text",
  required = false,
  min,
  max = 160,
}: {
  label: string;
  name: string;
  value?: string;
  type?: string;
  required?: boolean;
  min?: number;
  max?: number;
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        type={type}
        required={required}
        minLength={min}
        maxLength={max}
        defaultValue={value}
        autoComplete="off"
      />
    </label>
  );
}
function Pager({
  items,
  empty = "Nenhum registro encontrado.",
}: {
  items: ReactNode[];
  empty?: string;
}) {
  const [p, set] = useState(0),
    max = Math.max(0, Math.ceil(items.length / 20) - 1),
    i = Math.min(p, max);
  return !items.length ? (
    <p className="hint">{empty}</p>
  ) : (
    <>
      {items.slice(i * 20, i * 20 + 20)}
      {max > 0 && (
        <div className="tools">
          <button className="action" disabled={!i} onClick={() => set(i - 1)}>
            <ChevronLeft size={16} />
            Anterior
          </button>
          <span>
            {i + 1} de {max + 1}
          </span>
          <button className="action" disabled={i === max} onClick={() => set(i + 1)}>
            Próxima
            <ChevronRight size={16} />
          </button>
        </div>
      )}
    </>
  );
}
function Footer({ busy, close, label }: { busy: boolean; close: () => void; label: string }) {
  return (
    <div className="tools">
      <button className="action primary" disabled={busy} type="submit">
        {label}
      </button>
      <button className="action" disabled={busy} type="button" onClick={close}>
        Cancelar
      </button>
    </div>
  );
}
function mutation(p: BusinessProps, action: string, body: object, note: string, done?: () => void) {
  p.run(async () => {
    const r = await p.call<{ id: string }>("business." + action, body);
    if (!r?.id) throw new Error("Operação não confirmada");
    done?.();
    p.notify(note);
    await p.refresh();
  });
}
function branch(rows: Reseller[], id: string) {
  const ids = new Set([id]);
  const children = new Map<string, string[]>();
  for (const r of rows) {
    let list = children.get(r.parent_id);
    if (!list) {
      list = [];
      children.set(r.parent_id, list);
    }
    list.push(r.id);
  }
  for (const k of ids) for (const child of children.get(k) || []) ids.add(child);
  return ids;
}
export function ResellerForm(p: BusinessProps & { row?: Reseller; close: () => void }) {
  const r = p.row,
    d = p.data;
  const [parent, setParent] = useState(r?.parent_id || ""),
    [rights, setRights] = useState(r?.permissions || []),
    [servers, setServers] = useState(r?.server_ids || d.servers.map((x) => x.id));
  const [password, setPassword] = useState("");
  const [forcePassword, setForcePassword] = useState(
    r?.force_password_change ?? false
  );

  function generatePassword() {
    const groups = [
      "ABCDEFGHJKLMNPQRSTUVWXYZ",
      "abcdefghijkmnopqrstuvwxyz",
      "23456789",
      "!@#$%*-_"
    ];

    function randomIndex(limit: number) {
      const value = new Uint32Array(1);
      const ceiling = Math.floor(4294967296 / limit) * limit;

      do {
        crypto.getRandomValues(value);
      } while (value[0] >= ceiling);

      return value[0] % limit;
    }

    const all = groups.join("");
    const chars = groups.map(
      (group) => group[randomIndex(group.length)]
    );

    while (chars.length < 16) {
      chars.push(all[randomIndex(all.length)]);
    }

    for (let i = chars.length - 1; i > 0; i--) {
      const j = randomIndex(i + 1);
      [chars[i], chars[j]] = [chars[j], chars[i]];
    }

    setPassword(chars.join(""));
  }

  const [dns, setDns] = useState<Record<string, string>>(
    r?.dns || {}
  );

  const [monthly, setMonthly] = useState(r?.monthly ?? false),
    [mode, setMode] = useState<string>(r?.mode || "connection"),
    [kind, setKind] = useState<string>(r?.reload_mode || "difference");
  const blocked = useMemo(() => (r ? branch(d.resellers, r.id) : new Set<string>()), [d, r]),
    superior = d.resellers.find((x) => x.id === parent),
    infinite = rights.includes("credits.infinite");
  const availableServers = d.servers.filter(
    (x) => !superior || superior.server_ids.includes(x.id)
  );
  const effectiveServers = servers.filter((id) => availableServers.some((x) => x.id === id));

  const allSelected =
    availableServers.length > 0 &&
    availableServers.every((x) => servers.includes(x.id));

  const toggle = (list: string[], id: string, on: boolean) =>
    on ? [...list, id] : list.filter((i) => i !== id);
  function move(id: string) {
    const next = d.resellers.find((x) => x.id === id);
    setParent(id);
    if (next) {
      setRights(rights.filter((v) => next.permissions.includes(v)));
      setServers(servers.filter((v) => next.server_ids.includes(v)));
    }
  }
  function save(e: FormEvent<HTMLFormElement>) {
    const v = read(e);

    if ((!r || !r.has_password) && !password) {
      p.notify("Informe a senha da revenda.");
      return;
    }

    if (password && password.length < 8) {
      p.notify("A senha precisa ter pelo menos 8 caracteres.");
      return;
    }
    const payload = {
      ...(r
        ? { id: r.id, revision: r.revision }
        : { initial_hundredths: infinite ? 0 : units(v.initial) }),
      username: v.username.trim(),
      ...(password ? { password } : {}),
      force_password_change: forcePassword,
      name: v.name,
      email: v.email,
      whatsapp: v.whatsapp,
      telegram: v.telegram,
      parent_id: parent,
      role: v.role,
      permissions: rights,
      server_ids: effectiveServers,
      dns: Object.fromEntries(
        Object.entries(dns)
          .filter(([id, value]) =>
            effectiveServers.includes(id) &&
            value.trim() !== ""
          )
          .map(([id, value]) => [id, value.trim()])
      ),
      inactivity_days: +v.inactivity,
      max_clients: +v.max_clients,
      monthly,
      ...(monthly
        ? {
            mode,
            plan_id: v.plan_id || "",
            value_cents: mode === "plan" ? 0 : units(v.value),
            extra_cents: units(v.extra),
            due_date: v.due_date,
            due_time: v.due_time,
            recurrence_days: +v.recurrence,
            reload_credits: infinite ? 0 : +v.reload,
            minimum: +v.minimum,
            reload_mode: kind,
          }
        : { due_date: "", reload_credits: 0, plan_id: "" }),
    };
    if (
      !confirm(
        r
          ? "Salvar estas alterações na revenda local?"
          : "Cadastrar esta revenda e registrar o saldo inicial de homologação?",
      )
    )
      return;
    mutation(p, "reseller", payload, "Revenda local salva.", p.close);
  }
  return (
    <section className="box">
      <h2>{r ? "Editar revenda" : "Nova revenda"}</h2>
      <p className="hint">
        Cadastro comercial interno. O perfil organiza a revenda e as permissões locais. Este
        cadastro não cria login nem conta no XUI. A inatividade é um parâmetro cadastral.
      </p>
      <form onSubmit={save}>
        <fieldset disabled={p.busy} className="space-y-5">
          <div className="fields">
            <Text
              label="Usuário"
              name="username"
              required
              min={6}
              max={64}
              value={r?.username}
            />

            <label>
              Senha
              <div className="tools">
                <input
                  name="password"
                  type="password"
                  required={!r || !r.has_password}
                  minLength={8}
                  maxLength={256}
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />

                <button
                  type="button"
                  className="action"
                  onClick={generatePassword}
                  title="Gerar senha"
                >
                  Gerar senha
                </button>
              </div>

              <small>
                Use pelo menos 8 caracteres, preferencialmente
                14 ou mais, com letras, números e símbolos.
              </small>

              {r?.has_password && (
                <small>
                  Deixe em branco para manter a senha atual.
                </small>
              )}
            </label>

            <Switch
              label="Forçar revenda a mudar a senha no próximo login"
              checked={forcePassword}
              onChange={setForcePassword}
            />

            <label>
              Permissão
              <select name="role" defaultValue={r?.role || "revenda"}>
                {Object.entries(d.roles).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            {!r && !infinite && (
              <Num
                name="initial"
                label={"Créditos iniciais · mínimo " + credits(d.settings.min_create_hundredths)}
                min={d.settings.min_create_hundredths / 100}
                n={d.settings.min_create_hundredths / 100}
                decimal
              />
            )}
          </div>
          <h3>Permissões</h3>
          <p className="hint">
            Ao trocar de superior, as concessões incompatíveis saem da seleção. A validação
            considera as revendas descendentes.
          </p>
          <div className="fields">
            {Object.entries(d.permissions)
              .filter(([k]) => !superior || superior.permissions.includes(k))
              .map(([k, v]) => (
                <Switch
                  key={k}
                  label={v}
                  checked={rights.includes(k)}
                  onChange={(on) => setRights(toggle(rights, k, on))}
                />
              ))}
          </div>

          <h3>Servidores (Opcional)</h3>
          <p className="hint">
            Escolha em quais servidores esta revenda poderá operar.
          </p>

          {availableServers.length > 0 && (
            <Switch
              label="Selecionar todos"
              checked={allSelected}
              onChange={(on) =>
                setServers(on ? availableServers.map((x) => x.id) : [])
              }
            />
          )}

          <div className="fields">
            {availableServers.map((x) => (
                <Switch
                  key={x.id}
                  label={x.name}
                  checked={servers.includes(x.id)}
                  onChange={(on) => setServers(toggle(servers, x.id, on))}
                />
              ))}
          </div>
          {availableServers.length === 0 ? (
            <p className="hint">
              Nenhum servidor disponível para esta conta.
            </p>
          ) : (
            <p className="hint">
              {effectiveServers.length} servidor(es) selecionado(s).
              {effectiveServers.length === 0 ? " A revenda ficará sem servidores autorizados." : ""}
            </p>
          )}
          <section className="space-y-3">
            <h3>DNS do Servidor (Opcional)</h3>

            <Switch
              label="Atualize o DNS para todos os revendas abaixo desse revenda"
              checked={false}
              disabled={true}
              onChange={() => {}}
            />

            <div className="fields">
              {availableServers.map((server) => (
                <label key={server.id}>
                  {server.name}
                  <input
                    type="text"
                    placeholder="Opcional"
                    maxLength={253}
                    autoComplete="off"
                    disabled={!effectiveServers.includes(server.id)}
                    value={dns[server.id] || ""}
                    onChange={(e) => {
                      const value = e.target.value;
                      setDns((previous) => ({
                        ...previous,
                        [server.id]: value,
                      }));
                    }}
                  />
                </label>
              ))}
            </div>
          </section>

          <div className="fields">
            <label>
              Revenda Master
              <select name="parent" value={parent} onChange={(e) => move(e.target.value)}>
                <option value="">Titular da empresa</option>
                {d.resellers
                  .filter((x) => !blocked.has(x.id) && (!x.effective_blocked || x.id === parent))
                  .map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.username}
                    </option>
                  ))}
              </select>
            </label>
            <Num name="inactivity" label="Desativar login se não recarregar - em dias" n={r?.inactivity_days} />
            <Num
              name="max_clients"
              label="Número Máximo de Clientes"
              n={r?.max_clients}
            />
          </div>
          <Switch
            label="Configuração de Revenda Mensalista"
            checked={monthly}
            onChange={setMonthly}
            description="Ativa os parâmetros de cálculo e renovação em homologação."
          />
          {monthly && (
            <>
              <Choices
                label="Tipo de Mensalista"
                value={mode}
                options={[
                  { value: "connection", label: "Valor por Conexão" },
                  { value: "fixed", label: "Valor Fixo" },
                  { value: "plan", label: "Plano Mensalista" },
                ]}
                onChange={setMode}
              />
              <div className="fields">
                {mode === "plan" ? (
                  <label>
                    Plano Mensalista
                    <select name="plan_id" required defaultValue={r?.plan_id || ""}>
                      <option value="">Selecione um plano ativo</option>
                      {d.plans
                        .filter((x) => x.active)
                        .map((x) => (
                          <option key={x.id} value={x.id}>
                            {x.name} · {brl(x.value_cents)}
                          </option>
                        ))}
                    </select>
                  </label>
                ) : (
                  <Num
                    name="value"
                    label="Valor"
                    n={(r?.value_cents || 0) / 100}
                    decimal
                  />
                )}
                <Num name="extra" label="Valor Adicional a Cobrar (Opcional)" n={(r?.extra_cents || 0) / 100} decimal />
                <Text
                  label="Vencimento"
                  type="date"
                  name="due_date"
                  value={r?.due_date}
                  required
                />
                <Text
                  label="Hora de Vencimento"
                  type="time"
                  name="due_time"
                  value={r?.due_time || "23:30"}
                  required
                />
                <Num
                  name="recurrence"
                  label="Dias de Recorrência"
                  min={1}
                  max={3650}
                  n={r?.recurrence_days || 30}
                />
                {!infinite && (
                  <Num name="reload" label="Créditos para Recarregar" n={r?.reload_credits} />
                )}
                <Num name="minimum" label="Mínimo de Conexões a Cobrar" n={r?.minimum} />
              </div>
              {!infinite && (
                <Choices
                  label="Recarga na renovação"
                  value={kind}
                  options={[
                    {
                      value: "add",
                      label: "Cumulativa",
                      description: "Soma a recarga ao saldo atual.",
                    },
                    {
                      value: "difference",
                      label: "Não cumulativa",
                      description: "Completa o saldo até a meta e preserva o excedente.",
                    },
                  ]}
                  onChange={setKind}
                />
              )}
            </>
          )}
          <div className="fields">
            <Text label="Nome" name="name" value={r?.name} />
            <Text label="E-mail" name="email" type="email" max={254} value={r?.email} />
            <Text label="Telegram" name="telegram" value={r?.telegram} />
            <Text label="WhatsApp" name="whatsapp" value={r?.whatsapp} />
          </div>
          <Footer busy={p.busy} close={p.close} label="Salvar" />
        </fieldset>
      </form>
    </section>
  );
}
function Plans(p: BusinessProps) {
  const [edit, set] = useState<MonthlyPlan | null | undefined>(),
    [mode, choose] = useState("connection"),
    [active, toggle] = useState(true),
    [query, search] = useState(""),
    [state, filter] = useState("");
  function start(row: MonthlyPlan | null) {
    set(row);
    choose(row?.mode || "connection");
    toggle(row?.active ?? true);
  }
  function save(e: FormEvent<HTMLFormElement>) {
    const v = read(e);
    mutation(
      p,
      "plan",
      {
        ...(edit ? { id: edit.id, revision: edit.revision } : {}),
        name: v.name,
        mode,
        value_cents: units(v.value),
        minimum: +v.minimum,
        maximum: +v.maximum,
        sort_order: +v.order,
        active,
      },
      "Plano mensalista salvo.",
      () => set(undefined),
    );
  }
  if (edit !== undefined)
    return (
      <section className="box">
        <h2>{edit ? "Editar plano" : "Novo plano mensalista"}</h2>
        <form onSubmit={save}>
          <fieldset className="space-y-4" disabled={p.busy}>
            <Text name="name" label="Nome do plano" required max={120} value={edit?.name} />
            <Choices label="Tipo do plano" options={basic} value={mode} onChange={choose} />
            <div className="fields">
              <Num name="value" label="Valor (R$)" decimal n={(edit?.value_cents || 0) / 100} />
              <Num name="minimum" label="Mínimo de conexões" n={edit?.minimum} />
              <Num name="maximum" label="Máximo de conexões (0 sem limite)" n={edit?.maximum} />
              <Num name="order" label="Ordem" min={-1000000} max={1000000} n={edit?.sort_order} />
            </div>
            <Switch label="Plano ativo" checked={active} onChange={toggle} />
            <Footer busy={p.busy} label="Salvar plano mensalista" close={() => set(undefined)} />
          </fieldset>
        </form>
      </section>
    );
  return (
    <section className="box">
      <div className="tools">
        <button className="action primary" onClick={() => start(null)}>
          <Plus size={16} />
          Novo plano mensalista
        </button>
        <label>
          Pesquisar plano
          <input type="search" value={query} onChange={(e) => search(e.target.value)} />
        </label>
        <label>
          Situação
          <select value={state} onChange={(e) => filter(e.target.value)}>
            <option value="">Todas</option>
            <option value="on">Ativo</option>
            <option value="off">Inativo</option>
          </select>
        </label>
      </div>
      <Pager
        items={p.data.plans
          .filter(
            (x) =>
              x.name.toLowerCase().includes(query.trim().toLowerCase()) &&
              (!state || x.active === (state === "on")),
          )
          .map((x) => (
            <div key={x.id} className="spread">
              <div>
                <strong>{x.name}</strong>
                <p className="hint">
                  {x.active ? "Ativo" : "Inativo"} · {modes[x.mode]} · {brl(x.value_cents)} · mínimo{" "}
                  {x.minimum} · máximo {x.maximum || "sem limite"}
                </p>
              </div>
              <button className="action" onClick={() => start(x)}>
                <Pencil size={16} />
                Editar
              </button>
            </div>
          ))}
      />
    </section>
  );
}
type Preview = {
  quantity: number;
  unit_cents: number;
  extra_cents: number;
  total_cents: number;
  new_due_date: string;
  new_balance_hundredths: number;
  connections: number;
  proof: string;
  source: string;
  old_due_date: string;
  old_balance_hundredths: number;
};
function Renewal(p: BusinessProps & { row: Reseller; close: () => void }) {
  const [source, setSource] = useState("local"),
    [amount, setAmount] = useState(""),
    [preview, setPreview] = useState<Preview | null>(null);
  const payload = {
    id: p.row.id,
    source,
    ...(source === "local" ? {} : { connections: Number(amount) }),
  };
  function calc(e: FormEvent) {
    e.preventDefault();
    setPreview(null);
    p.run(async () => {
      setPreview(await p.call<Preview>("business.preview", payload));
    });
  }
  return (
    <section className="box">
      <h2>Renovar · {p.row.username}</h2>
      <form onSubmit={calc}>
        <fieldset disabled={p.busy} className="space-y-4">
          <Choices
            label="Origem das conexões"
            value={source}
            onChange={(v) => {
              setSource(v);
              setPreview(null);
            }}
            options={[
              {
                value: "local",
                label: "Carteira local",
                description:
                  "Soma as conexões válidas do ramo, sem testes, suspensos ou ramos bloqueados. Não consulta o XUI.",
              },
              { value: "manual", label: "Informar quantidade para homologação" },
            ]}
          />
          {source === "manual" && (
            <label>
              Conexões informadas
              <input
                name="connections"
                type="number"
                min={0}
                step={1}
                required
                value={amount}
                onChange={(e) => {
                  setPreview(null);
                  setAmount(e.target.value);
                }}
              />
            </label>
          )}
          <div className="tools">
            <button className="action primary">
              <Calculator size={17} />
              Calcular prévia
            </button>
            <button className="action" type="button" onClick={p.close}>
              Voltar
            </button>
          </div>
        </fieldset>
      </form>
      {preview && (
        <div className="mt-6 rounded-xl border p-4" role="region" aria-label="Prévia da renovação">
          <h3>Conferência do ciclo</h3>
          <p className="spread">
            Conexões apuradas<strong>{preview.connections}</strong>
          </p>
          <p className="spread">
            Quantidade cobrada × valor unitário
            <strong>
              {preview.quantity} × {brl(preview.unit_cents)}
            </strong>
          </p>
          <p className="spread">
            Adicional<strong>{brl(preview.extra_cents)}</strong>
          </p>
          <p className="spread">
            Total calculado<strong>{brl(preview.total_cents)}</strong>
          </p>
          <p className="spread">
            Vencimento
            <strong>
              {dateLabel(preview.old_due_date)} → {dateLabel(preview.new_due_date)}
            </strong>
          </p>
          <p className="spread">
            Saldo local
            <strong>
              {credits(preview.old_balance_hundredths)} → {credits(preview.new_balance_hundredths)}
            </strong>
          </p>
          <button
            className="action primary"
            disabled={p.busy}
            onClick={() => {
              if (
                confirm(
                  "Registrar este ciclo em homologação e atualizar o vencimento e o saldo locais? Nenhuma cobrança será emitida.",
                )
              )
                mutation(
                  p,
                  "renew",
                  { ...payload, proof: preview.proof, lab: true },
                  "Renovação registrada em homologação.",
                  p.close,
                );
            }}
          >
            Confirmar renovação local
          </button>
        </div>
      )}
    </section>
  );
}
function Resellers(p: BusinessProps & { monthlyOnly: boolean }) {
  const [edit, set] = useState<Reseller | null | undefined>(),
    [renew, select] = useState<Reseller | null>(null);
  const defaults = {
    q: "",
    parent: "*",
    role: "",
    status: "",
    monthly: "",
    mode: "",
    dueFrom: "",
    dueTo: "",
    createdFrom: "",
    createdTo: "",
  };
  const [f, change] = useState(defaults);
  const field = (key: keyof typeof f) => ({
    value: f[key],
    onChange: (e: { target: { value: string } }) => change({ ...f, [key]: e.target.value }),
  });
  if (edit !== undefined)
    return <ResellerForm {...p} row={edit || undefined} close={() => set(undefined)} />;
  if (renew) return <Renewal {...p} row={renew} close={() => select(null)} />;
  const d = p.data;
  const rows = d.resellers.filter(
    (r) =>
      (!p.monthlyOnly || r.monthly) &&
      (!f.q ||
        [r.username, r.name, r.email, r.telegram, r.whatsapp]
          .join(" ")
          .toLowerCase()
          .includes(f.q.trim().toLowerCase())) &&
      (f.parent === "*" || r.parent_id === f.parent) &&
      (!f.role || f.role === r.role) &&
      (!f.status || r.effective_blocked === (f.status === "blocked")) &&
      (!f.monthly || r.monthly === (f.monthly === "yes")) &&
      (!f.mode || (r.monthly && r.mode === f.mode)) &&
      (!f.dueFrom || r.due_date >= f.dueFrom) &&
      (!f.dueTo || (!!r.due_date && r.due_date <= f.dueTo)) &&
      (!f.createdFrom || day(r.created_at) >= f.createdFrom) &&
      (!f.createdTo || day(r.created_at) <= f.createdTo),
  );
  return (
    <section className="box">
      <div className="tools">
        <strong>
          {rows.length} de {d.resellers.filter((r) => !p.monthlyOnly || r.monthly).length} registros
        </strong>
        {!p.monthlyOnly && (
          <button className="action primary" onClick={() => set(null)}>
            <Plus size={16} />
            Nova revenda
          </button>
        )}
      </div>
      <div className="fields my-4">
        <label>
          Usuário, nome ou contato
          <input type="search" {...field("q")} />
        </label>
        <label>
          Revenda superior
          <select {...field("parent")}>
            <option value="*">Toda a árvore</option>
            <option value="">Diretas do titular</option>
            {d.resellers.map((r) => (
              <option key={r.id} value={r.id}>
                {r.username}
              </option>
            ))}
          </select>
        </label>
        <label>
          Situação
          <select {...field("status")}>
            <option value="">Todas</option>
            <option value="active">Liberada</option>
            <option value="blocked">Bloqueada</option>
          </select>
        </label>
        <label>
          Perfil
          <select {...field("role")}>
            <option value="">Todos</option>
            {Object.entries(d.roles).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      <details>
        <summary>Modalidade e datas</summary>
        <div className="fields my-4">
          {!p.monthlyOnly && (
            <label>
              Mensalista
              <select {...field("monthly")}>
                <option value="">Todos</option>
                <option value="yes">Sim</option>
                <option value="no">Não</option>
              </select>
            </label>
          )}
          <label>
            Modalidade
            <select {...field("mode")}>
              <option value="">Todas</option>
              {Object.entries(modes).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          {(
            [
              ["dueFrom", "Vence a partir de"],
              ["dueTo", "Vence até"],
              ["createdFrom", "Cadastro a partir de"],
              ["createdTo", "Cadastro até"],
            ] as const
          ).map(([k, v]) => (
            <label key={k}>
              {v}
              <input type="date" {...field(k)} />
            </label>
          ))}
        </div>
      </details>
      <button className="link my-3" onClick={() => change(defaults)}>
        <Undo2 size={15} />
        Limpar filtros
      </button>
      <Pager
        key={JSON.stringify(f)}
        items={rows.map((r) => (
          <article className="line" key={r.id}>
            <div className="tools">
              <strong className="text-base">{r.username}</strong>
              <span className="tag">
                {r.blocked
                  ? "Bloqueio próprio"
                  : r.effective_blocked
                    ? "Bloqueio herdado"
                    : "Liberada"}
              </span>
              <span>{d.roles[r.role]}</span>
            </div>
            <p className="hint">
              Nível {r.depth} · superior {owner(d, r.parent_id)} · saldo{" "}
              {limited(r) ? credits(r.balance_hundredths) : "ilimitado"} · sem vínculo remoto
            </p>
            {r.monthly && (
              <p>
                {modes[r.mode]} ·{" "}
                {r.mode === "plan"
                  ? d.plans.find((x) => x.id === r.plan_id)?.name
                  : brl(r.value_cents)}{" "}
                · vence em {dateLabel(r.due_date)} às {r.due_time}
              </p>
            )}
            <div className="tools pt-2">
              {p.monthlyOnly ? (
                <button
                  className="action"
                  disabled={p.busy || r.effective_blocked}
                  onClick={() => select(r)}
                >
                  Prévia e renovação
                </button>
              ) : (
                <>
                  <button className="action" onClick={() => set(r)}>
                    <Pencil size={15} />
                    Editar
                  </button>
                  <button
                    className="action"
                    disabled={p.busy}
                    onClick={() => {
                      const count = branch(d.resellers, r.id).size - 1;
                      if (
                        confirm(
                          (r.blocked ? "Remover o bloqueio próprio de " : "Bloquear localmente ") +
                            r.username +
                            "? Há " +
                            count +
                            " descendente(s). Os bloqueios individuais são preservados.",
                        )
                      )
                        mutation(
                          p,
                          "block",
                          { id: r.id, revision: r.revision, blocked: !r.blocked },
                          "Bloqueio local atualizado.",
                        );
                    }}
                  >
                    {r.blocked ? <Unlock size={16} /> : <Lock size={16} />}
                    {r.blocked ? "Remover bloqueio próprio" : "Bloquear"}
                  </button>
                </>
              )}
            </div>
          </article>
        ))}
      />
    </section>
  );
}
function Credit(p: BusinessProps) {
  const [source, setSource] = useState(""),
    d = p.data,
    min = Math.max(1, d.settings.min_transfer_hundredths);
  const ids = branch(d.resellers, source);
  const targets = d.resellers.filter(
    (r) => ids.has(r.id) && r.id !== source && !r.effective_blocked && limited(r),
  );
  function save(e: FormEvent<HTMLFormElement>) {
    const f = e.currentTarget,
      v = read(e),
      amount = units(v.amount);
    if (
      !confirm(
        "Registrar " +
          credits(amount) +
          " créditos de homologação de " +
          owner(d, source) +
          " para " +
          owner(d, v.to) +
          "?",
      )
    )
      return;
    mutation(
      p,
      "credit",
      {
        from_id: source,
        to_id: v.to,
        amount_hundredths: amount,
        reference: v.ref.trim(),
        notes: v.notes.trim(),
        lab: true,
      },
      "Lançamento registrado no saldo local.",
      () => {
        f.reset();
        setSource("");
      },
    );
  }
  return (
    <>
      <section className="box">
        <h2>Concessão e transferência</h2>
        <form onSubmit={save}>
          <fieldset className="fields" disabled={p.busy}>
            <label>
              Origem
              <select name="from" value={source} onChange={(e) => setSource(e.target.value)}>
                <option value="">Titular · emissão local</option>
                {d.resellers
                  .filter(
                    (r) =>
                      !r.effective_blocked &&
                      r.permissions.some((k) => k === "credits.transfer" || k === "credits.sell"),
                  )
                  .map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.username} · {limited(r) ? credits(r.balance_hundredths) : "ilimitado"}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Destino
              <select name="to" required key={source} defaultValue="">
                <option value="">Selecione a revenda</option>
                {targets.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.username} · saldo {credits(r.balance_hundredths)}
                  </option>
                ))}
              </select>
            </label>
            <Num
              name="amount"
              label={"Créditos · mínimo " + credits(min)}
              min={min / 100}
              n=""
              decimal
            />
            <Text name="ref" label="Referência do lançamento" required max={180} />
            <label>
              Observação particular (opcional)
              <textarea name="notes" maxLength={1000} rows={3} placeholder="Não informe senhas ou tokens." />
            </label>
          </fieldset>
          <p className="hint">
            {targets.length
              ? "Informe uma referência única para esta origem e destino."
              : "Nenhuma revenda elegível nesta origem."}
          </p>
          <button className="action primary" disabled={p.busy || !targets.length}>
            Registrar movimentação local
          </button>
        </form>
      </section>
      <HistoryView data={d} kind="ledger" />
    </>
  );
}
const movement: Record<string, string> = {
  initial: "Saldo inicial",
  grant: "Concessão",
  transfer: "Transferência",
  reload: "Recarga mensal",
};
const events: Record<string, string> = {
  "business.reseller": "Cadastro de revenda",
  "business.block": "Bloqueio de revenda",
  "business.permissions": "Permissões de revenda",
  "business.plan": "Plano mensalista",
  "business.credit": "Movimentação de créditos",
  "business.renew": "Renovação local",
  "business.settings": "Configurações comerciais",
};
function HistoryView({
  data: d,
  kind,
}: {
  data: Business;
  kind: "ledger" | "renewals" | "events";
}) {
  const [q, setQ] = useState(""),
    [from, setFrom] = useState(""),
    [to, setTo] = useState("");
  const rows =
    kind === "ledger"
      ? d.ledger.map((x) => ({
          at: x.at,
          name: movement[x.kind] || x.kind,
          body:
            owner(d, x.from_id) +
            " → " +
            owner(d, x.to_id) +
            " · " +
            (x.reference || "Sem referência") + (x.notes ? " · Observação particular: " + x.notes : ""),
          value:
            credits(x.amount_hundredths) +
            " créditos · saldo de destino " +
            credits(x.target_balance_hundredths),
        }))
      : kind === "renewals"
        ? d.renewals.map((x) => ({
            at: x.at,
            name: owner(d, x.id),
            body:
              x.connections +
              " conexões · " +
              dateLabel(x.old_due_date) +
              " → " +
              dateLabel(x.new_due_date) +
              " · saldo " +
              credits(x.old_balance_hundredths) +
              " → " +
              credits(x.new_balance_hundredths),
            value: brl(x.total_cents),
          }))
        : d.events.map((x) => ({
            at: x.at,
            name: events[x.action] || x.action,
            body:
              x.actor +
              " · " +
              (d.resellers.find((r) => r.id === x.id)?.username ||
                d.plans.find((r) => r.id === x.id)?.name ||
                x.id),
            value: "",
          }));
  const show = rows.filter(
    (x) =>
      (!from || day(x.at) >= from) &&
      (!to || day(x.at) <= to) &&
      (x.name + " " + x.body + " " + x.value).toLowerCase().includes(q.trim().toLowerCase()),
  );
  return (
    <section className="box">
      <h2>
        {kind === "ledger"
          ? "Extrato de créditos"
          : kind === "renewals"
            ? "Histórico de renovações"
            : "Operações do titular"}
      </h2>
      <div className="fields">
        <label>
          Pesquisar registro
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <label>
          De
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label>
          Até
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
      </div>
      <p className="hint">{show.length} registros · horário de Brasília</p>
      <Pager
        key={JSON.stringify([q, from, to])}
        items={show.map((x, i) => (
          <article key={i} className="spread">
            <div>
              <strong>{x.name}</strong>
              <p>{x.body}</p>
              <small>{stamp(x.at)}</small>
            </div>
            <strong>{x.value}</strong>
          </article>
        ))}
      />
    </section>
  );
}
export function Commerce(p: BusinessProps & { route: string }) {
  const cfg = p.data.settings;
  return (
    <>
      {lab}
      {p.route === "config-revendas" && (
        <section className="box">
          <h2>Mínimos de crédito</h2>
          <form
            key={JSON.stringify(cfg)}
            onSubmit={(e) => {
              const v = read(e);
              mutation(
                p,
                "settings",
                { min_create_hundredths: units(v.start), min_transfer_hundredths: units(v.move) },
                "Mínimos locais atualizados.",
              );
            }}
          >
            <div className="fields">
              <Num
                name="start"
                label="Abertura de revenda"
                n={cfg.min_create_hundredths / 100}
                decimal
              />
              <Num
                name="move"
                label="Transferência"
                n={cfg.min_transfer_hundredths / 100}
                decimal
              />
            </div>
            <button className="action primary" disabled={p.busy}>
              Salvar mínimos
            </button>
          </form>
        </section>
      )}
      {p.route === "creditos" && <Credit {...p} />}
      {p.route === "planos-mensalista" && <Plans {...p} />}
      {(p.route === "revendas" || p.route === "renovar-mensalistas") && (
        <Resellers {...p} monthlyOnly={p.route !== "revendas"} />
      )}
      {p.route === "renovacoes-mensalistas" && <HistoryView data={p.data} kind="renewals" />}
      {p.route === "auditoria" && <HistoryView data={p.data} kind="events" />}
    </>
  );
}
