import { useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  CalendarClock,
  CalendarPlus,
  Copy,
  Network,
  UserRoundCheck,
  LockKeyhole,
  type LucideIcon,
} from "lucide-react";
import { useAnimatedNumber } from "../src/hooks/use-animated-number";
import { dateLabel, day, owner, type Business, type Reseller } from "./business-types";
import {
  branchReport,
  calendar,
  deadline,
  defaultMessage,
  invalidPeriod,
  localMinute,
  matches,
  pastDays,
  reminderText,
  reminders,
  type Period,
  type ReminderFilters,
} from "./reseller-reports";
import "./ResellerReports.css";

type Props = { data: Business };
const count = (n: number) => n.toLocaleString("pt-BR");
function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 15000);
    return () => clearInterval(timer);
  }, []);
  return localMinute(now);
}
function Tile({
  label,
  value,
  icon: Icon,
  detail,
}: {
  label: string;
  value: number;
  icon: LucideIcon;
  detail: string;
}) {
  const n = useAnimatedNumber(value, 420);
  return (
    <article className="tile" aria-label={label + " · " + count(value)}>
      <span className="tile-icon">
        <Icon size={19} />
      </span>
      <p>{label}</p>
      <strong>{count(Math.round(n))}</strong>
      <small>{detail}</small>
    </article>
  );
}
function Branch({
  data,
  value,
  onChange,
}: {
  data: Business;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <label>
      Responsável pelo ramo
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Titular da empresa</option>
        {data.resellers.map((r) => (
          <option key={r.id} value={r.id}>
            {r.username}
          </option>
        ))}
      </select>
    </label>
  );
}
function Status({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label>
      Situação da revenda
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Todas</option>
        <option value="active">Liberada</option>
        <option value="blocked">Bloqueada</option>
      </select>
    </label>
  );
}
function Dates({
  period,
  set,
  start,
  end,
}: {
  period: Period;
  set: (v: Period) => void;
  start: string;
  end: string;
}) {
  return (
    <>
      <label>
        {start}
        <input
          type="date"
          value={period.from}
          onChange={(e) => set({ ...period, from: e.target.value })}
        />
      </label>
      <label>
        {end}
        <input
          type="date"
          value={period.to}
          onChange={(e) => set({ ...period, to: e.target.value })}
        />
      </label>
    </>
  );
}
const invalidDates = (
  <p role="alert" className="note">
    A data final deve ser igual ou posterior à inicial.
  </p>
);
const access = (r: Reseller) =>
  r.blocked ? "Bloqueio próprio" : r.effective_blocked ? "Bloqueio herdado" : "Liberada";
const initialStats = { root: "", role: "", status: "", scope: "", period: "30", from: "", to: "" };

export function ResellerStats({ data }: Props) {
  const [f, set] = useState(initialStats),
    [q, search] = useState(""),
    [page, go] = useState(0);
  const now = useClock(),
    today = now.slice(0, 10);
  const period =
    f.period === "custom" ? { from: f.from, to: f.to } : pastDays(today, Number(f.period));
  const invalid = invalidPeriod(period);
  const report = useMemo(
    () => branchReport(data, f.root, period, f),
    [data, f, period.from, period.to],
  );
  const { records, levels, directCount, blocked, monthly, created, due, renewals } = report;
  const visible = records.filter(({ row }) => matches(row.username + " " + row.name, q));
  const last = Math.max(0, Math.ceil(visible.length / 25) - 1),
    current = Math.min(page, last);
  const parentNames = useMemo(() => new Map(data.resellers.map((r) => [r.id, r.username])), [data]);
  const update = (v: Partial<typeof initialStats>) => {
    set({ ...f, ...v });
    go(0);
  };
  return (
    <>
      <section className="box space-y-4">
        <h2>Rede comercial</h2>
        <p className="hint">
          O responsável selecionado é a origem da consulta. A contagem começa nas revendas abaixo
          dele. O período se aplica a cadastros, vencimentos e renovações.
        </p>
        <div className="fields">
          <Branch data={data} value={f.root} onChange={(root) => update({ root })} />
          <label>
            Alcance
            <select value={f.scope} onChange={(e) => update({ scope: e.target.value })}>
              <option value="">Ramo completo</option>
              <option value="direct">Somente diretas</option>
              <option value="nested">Somente subrevendas</option>
            </select>
          </label>
          <label>
            Perfil
            <select value={f.role} onChange={(e) => update({ role: e.target.value })}>
              <option value="">Todos</option>
              {Object.entries(data.roles).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <Status value={f.status} onChange={(status) => update({ status })} />
          <label>
            Período da análise
            <select value={f.period} onChange={(e) => update({ period: e.target.value })}>
              {[7, 30, 90, 365].map((n) => (
                <option key={n} value={n}>
                  Últimos {n} dias
                </option>
              ))}
              <option value="0">Todo o histórico disponível</option>
              <option value="custom">Escolher datas</option>
            </select>
          </label>
          {f.period === "custom" && (
            <Dates period={period} set={update} start="Início do período" end="Fim do período" />
          )}
          <button
            type="button"
            className="action"
            onClick={() => {
              set(initialStats);
              search("");
              go(0);
            }}
          >
            Limpar filtros
          </button>
        </div>
        {invalid && invalidDates}
      </section>
      <div className="tiles">
        <Tile
          label="Revendas no ramo"
          value={records.length}
          icon={Network}
          detail={
            count(directCount) + " diretas · " + count(records.length - directCount) + " indiretas"
          }
        />
        <Tile
          label="Liberadas"
          value={records.length - blocked}
          icon={UserRoundCheck}
          detail="Sem bloqueio próprio ou herdado"
        />
        <Tile
          label="Bloqueadas"
          value={blocked}
          icon={LockKeyhole}
          detail="Inclui bloqueios herdados"
        />
        <Tile
          label="Mensalistas"
          value={monthly}
          icon={CalendarClock}
          detail="Com mensalidade habilitada"
        />
      </div>
      <div className="fields reports-columns">
        <section className="box">
          <p className="kicker">Estrutura atual</p>
          <h2>Revendas por nível</h2>
          {!levels.size && <p className="hint">Nenhuma revenda neste recorte.</p>}
          {[...levels].map(([level, value]) => (
            <div key={level} className="mb-4">
              <div className="flex justify-between gap-2">
                <span>{level === 1 ? "Nível 1 · Diretas" : "Nível " + level}</span>
                <strong>{count(value)}</strong>
              </div>
              <progress
                className="reports-bar"
                aria-label={"Participação do nível " + level}
                value={value}
                max={records.length}
              />
            </div>
          ))}
        </section>
        <section className="box">
          <p className="kicker">Horário de Brasília</p>
          <h2>Movimento do período</h2>
          {invalid ? (
            <p className="hint">Corrija o intervalo para consultar o movimento.</p>
          ) : (
            <>
              <p className="hint">
                {period.from ? dateLabel(period.from) : "Sem início definido"} até{" "}
                {period.to ? dateLabel(period.to) : "o fim dos registros"}
              </p>
              <p className="spread">
                Novas revendas<strong>{count(created)}</strong>
              </p>
              <p className="spread">
                Vencimentos cadastrados<strong>{count(due)}</strong>
              </p>
              <p className="spread">
                Renovações locais de homologação<strong>{count(renewals)}</strong>
              </p>
              <small>
                O cálculo usa o ramo e o vencimento atuais. Cada renovação registrada conta uma vez.
                Exclusões históricas e dados do XUI estão indisponíveis.
              </small>
            </>
          )}
        </section>
      </div>
      <section className="box">
        <h2>Composição do ramo</h2>
        <label>
          Buscar apenas na lista
          <input
            type="search"
            value={q}
            onChange={(e) => {
              search(e.target.value);
              go(0);
            }}
            placeholder="Usuário ou nome"
          />
        </label>
        <p className="hint">
          {count(visible.length)} de {count(records.length)} revendas
        </p>
        {visible
          .slice(current * 25, current * 25 + 25)
          .map(({ row: r, level, created: isNew, due: isDue }) => (
            <article className="line" key={r.id}>
              <div className="tools">
                <strong>{r.username}</strong>
                <span className="tag">Nível {level}</span>
                <span className="tag">{access(r)}</span>
                {!invalid && isNew && <span className="tag">Cadastro no período</span>}
                {!invalid && isDue && <span className="tag">Vence no período</span>}
              </div>
              <p>
                {data.roles[r.role] || r.role} · Superior{" "}
                {r.parent_id ? parentNames.get(r.parent_id) : "Titular"} · Cadastro em{" "}
                {dateLabel(day(r.created_at))}
              </p>
              {r.monthly && (
                <p>
                  Vencimento em {dateLabel(r.due_date)} às {r.due_time}
                </p>
              )}
            </article>
          ))}
        {last > 0 && (
          <div className="tools">
            <button className="action" disabled={current === 0} onClick={() => go(current - 1)}>
              Anterior
            </button>
            <span>
              Página {current + 1} de {last + 1}
            </span>
            <button className="action" disabled={current === last} onClick={() => go(current + 1)}>
              Próxima
            </button>
          </div>
        )}
      </section>
    </>
  );
}

const initialReminder: ReminderFilters = {
  parent: "",
  query: "",
  when: "",
  status: "",
  from: "",
  to: "",
};
function CopyMessage({ row, template }: { row: Reseller; template: string }) {
  const field = useRef<HTMLTextAreaElement>(null);
  const [outcome, set] = useState("");
  const value = reminderText(row, template);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      set("Texto copiado.");
    } catch {
      field.current?.focus();
      field.current?.select();
      set("O navegador recusou a cópia automática. Copie o texto selecionado.");
    }
  }
  useEffect(() => set(""), [value]);
  return (
    <article className="line">
      <label>
        Mensagem para {row.username}
        <textarea ref={field} readOnly rows={4} value={value} />
      </label>
      <div className="tools">
        <button
          type="button"
          className="action"
          disabled={!value}
          onClick={copy}
          aria-label={"Copiar mensagem para " + row.username}
        >
          <Copy size={16} />
          Copiar mensagem
        </button>
        <span role="status">{outcome}</span>
      </div>
    </article>
  );
}

export function MonthlyReminders({ data }: Props) {
  const [f, set] = useState(initialReminder),
    [ids, select] = useState<string[]>([]),
    [template, edit] = useState(defaultMessage),
    [error, warn] = useState("");
  const now = useClock();
  const rows = reminders(data.resellers, f, now);
  const selected = new Set(ids),
    chosen = rows.filter((r) => selected.has(r.id));
  const update = (v: Partial<ReminderFilters>) => {
    set({ ...f, ...v });
    select([]);
    warn("");
  };
  const save = () => {
    try {
      const href = URL.createObjectURL(
        new Blob([calendar(chosen)], { type: "text/calendar;charset=utf-8" }),
      );
      const a = document.createElement("a");
      a.href = href;
      a.download = "vencimentos-mensalistas.ics";
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(href), 30000);
      warn("");
    } catch (e) {
      warn(e instanceof Error ? e.message : "Não foi possível gerar a agenda.");
    }
  };
  return (
    <>
      <section className="box space-y-4">
        <div className="tools">
          <span className="tile-icon">
            <Bell size={19} />
          </span>
          <strong>Preparar lembretes</strong>
        </div>
        <p className="hint">
          Escolha o responsável para ver seus mensalistas diretos. Você pode copiar uma mensagem por
          vez ou baixar a agenda. Nenhum aviso é enviado pelo painel.
        </p>
        <div className="fields">
          <Branch data={data} value={f.parent} onChange={(parent) => update({ parent })} />
          <label>
            Buscar mensalista
            <input
              type="search"
              value={f.query}
              onChange={(e) => update({ query: e.target.value })}
              placeholder="Usuário ou nome"
            />
          </label>
          <label>
            Vencimentos
            <select value={f.when} onChange={(e) => update({ when: e.target.value })}>
              <option value="">Todas as datas</option>
              <option value="overdue">Prazo já atingido</option>
              <option value="today">Ainda hoje</option>
              <option value="week">Hoje e próximos seis dias</option>
              <option value="future">Após hoje</option>
            </select>
          </label>
          <Status value={f.status} onChange={(status) => update({ status })} />
          <Dates period={f} set={update} start="Vencimento a partir de" end="Vencimento até" />
        </div>
        <div className="tools">
          <button className="action" onClick={() => update(initialReminder)}>
            Limpar filtros
          </button>
          <button
            className="action"
            onClick={() => update({ from: now.slice(0, 10), to: now.slice(0, 10), when: "" })}
          >
            Somente hoje
          </button>
        </div>
        {invalidPeriod(f) && invalidDates}
      </section>
      <section className="box">
        <h2>Vencimentos de {owner(data, f.parent)}</h2>
        <p className="hint">
          Horário de Brasília. Alterar um filtro limpa a seleção. Um vencimento passado, por si só,
          não confirma inadimplência.
        </p>
        <div className="tools mb-4">
          <button
            className="action"
            disabled={!rows.length || chosen.length === rows.length}
            onClick={() => select(rows.map((r) => r.id))}
          >
            Selecionar visíveis
          </button>
          <button className="action" disabled={!chosen.length} onClick={() => select([])}>
            Limpar seleção
          </button>
          <span role="status">
            {count(chosen.length)} de {count(rows.length)} selecionados
          </span>
        </div>
        {!rows.length && !invalidPeriod(f) && (
          <p className="hint">
            Nenhum mensalista direto atende aos filtros. Se necessário, escolha outra revenda
            responsável.
          </p>
        )}
        {rows.map((r) => (
          <label className="reminder-row" key={r.id}>
            <input
              type="checkbox"
              aria-label={"Selecionar " + r.username}
              checked={selected.has(r.id)}
              onChange={(e) =>
                select(e.target.checked ? [...ids, r.id] : ids.filter((i) => i !== r.id))
              }
            />
            <span className="min-w-0">
              <strong>{r.username}</strong>
              {r.name && " · " + r.name}
              <br />
              <small>
                {access(r)} ·{" "}
                {
                  { overdue: "Prazo atingido", today: "Ainda hoje", future: "A vencer" }[
                    deadline(r, now)
                  ]
                }
              </small>
            </span>
            <span className="tag">
              {dateLabel(r.due_date)} · {r.due_time}
            </span>
          </label>
        ))}
        <div className="tools mt-4">
          <button className="action primary" disabled={!chosen.length} onClick={save}>
            <CalendarPlus size={17} />
            Baixar agenda (.ics)
          </button>
          <small>
            O arquivo inclui os usuários e os vencimentos selecionados. Importe em um calendário
            privado.
          </small>
        </div>
        {error && (
          <p role="alert" className="note">
            {error}
          </p>
        )}
      </section>
      <section className="box">
        <h2>Texto individual</h2>
        <label>
          Modelo da mensagem
          <textarea
            rows={4}
            value={template}
            maxLength={2000}
            onChange={(e) => edit(e.target.value)}
          />
        </label>
        <p className="hint">
          Use {"{revenda}"} para nome ou usuário, {"{data}"} para vencimento e {"{hora}"} para
          horário. A edição vale enquanto esta página permanecer aberta.
        </p>
        <button
          className="action mb-3"
          disabled={template === defaultMessage}
          onClick={() => edit(defaultMessage)}
        >
          Restaurar texto padrão
        </button>
        {!chosen.length && <p className="hint">Selecione os mensalistas para revisar os textos.</p>}
        {chosen.map((r) => (
          <CopyMessage key={r.id} row={r} template={template} />
        ))}
      </section>
    </>
  );
}
