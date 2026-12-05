import { day, offset, type BusinessProps } from "./business-types.ts";

export const states = {
  active: "Ativo",
  trial: "Teste vigente",
  expired: "Vencido",
  suspended: "Suspenso",
};
export type Filters = {
  q: string;
  status: string;
  trial: string;
  server_id: string;
  reseller_id: string;
  scope: string;
  plan_id: string;
  connections: string;
  created_from: string;
  created_to: string;
  expires_from: string;
  expires_to: string;
};
export function initial(agenda: boolean): Filters {
  const today = day(Date.now() / 1000);
  return {
    q: "",
    status: "",
    trial: "",
    server_id: "",
    reseller_id: "*",
    scope: "direct",
    plan_id: "",
    connections: "",
    created_from: "",
    created_to: "",
    expires_from: agenda ? today : "",
    expires_to: agenda ? offset(today, 6) : "",
  };
}
export class ReportError extends Error {}
function check(ok: unknown): asserts ok {
  if (!ok)
    throw new ReportError(
      "A consulta mudou ou trouxe páginas inconsistentes. Atualize o painel e consulte novamente.",
    );
}
// First second in a São Paulo civil day, including historical midnight transitions.
export function boundary(date: string) {
  if (
    !/^\d{4}-\d\d-\d\d$/.test(date) ||
    date < "1970-01-01" ||
    date > "2100-01-01" ||
    offset(date, 0) !== date
  )
    throw new ReportError("Confira as datas do período.");
  const midnight = Date.parse(date + "T00:00Z") / 1000;
  let a = midnight - 86400,
    b = midnight + 86400;
  while (a < b) {
    const m = Math.floor((a + b) / 2);
    if (day(m) < date) a = m + 1;
    else b = m;
  }
  return a;
}
function params(f: Filters) {
  const out: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(f)) {
    if (k === "scope" && (f.reseller_id === "*" || v === "direct")) continue;
    if (k === "reseller_id") {
      if (v !== "*") out[k] = v;
      continue;
    }
    if (!v) continue;
    if (k.endsWith("_from")) out[k] = boundary(v);
    else if (k.endsWith("_to")) out[k] = boundary(offset(v, 1)) - 1;
    else out[k] = v;
  }
  if (
    (f.created_from && f.created_to && f.created_from > f.created_to) ||
    (f.expires_from && f.expires_to && f.expires_from > f.expires_to)
  )
    throw new ReportError("A data inicial deve ser anterior ou igual à data final.");
  return out;
}
export type Plan = { id: string; name: string; server_id: string; revision: number };
export type Row = {
  id: string;
  name: string;
  reseller_id: string;
  server_id: string;
  plan_id: string;
  status: keyof typeof states;
  trial: number;
  created_at: number;
  expires_at: number;
  connections: number;
  price_cents: number;
  revision: number;
};
type Page = { items: Row[]; total: number; page: number; plans: Plan[] };
export type Report = { rows: Row[]; plans: Plan[]; checked: number };
const positive = (n: number) => Number.isSafeInteger(n) && n > 0;
const label = (s: string) => typeof s === "string" && s.length > 0;
function project(item: Row, plans: Map<string, Plan>) {
  const {
    id,
    name,
    reseller_id,
    server_id,
    plan_id,
    status,
    trial,
    created_at,
    expires_at,
    connections,
    price_cents,
    revision,
  } = item;
  check(
    label(id) &&
      typeof name === "string" &&
      typeof reseller_id === "string" &&
      label(server_id) &&
      plans.get(plan_id)?.server_id === server_id &&
      Object.hasOwn(states, status) &&
      (trial === 0 || trial === 1) &&
      positive(created_at) &&
      positive(expires_at) &&
      positive(connections) &&
      Number.isSafeInteger(price_cents) &&
      price_cents >= 0 &&
      positive(revision),
  );
  return {
    id,
    name,
    reseller_id,
    server_id,
    plan_id,
    status,
    trial,
    created_at,
    expires_at,
    connections,
    price_cents,
    revision,
  };
}
export async function collect(
  call: BusinessProps["call"],
  filters: Filters,
  live: () => boolean,
  progress: (text: string) => void,
): Promise<Report | null> {
  const args = params(filters),
    rows: Row[] = [],
    seen = new Set<string>();
  let expected = -1,
    plans: Plan[] = [],
    signature = "",
    byPlan = new Map<string, Plan>();
  // The listing endpoint returns 25 rows, newest first. Repeat to detect changes
  // across requests without treating separate HTTP requests as one transaction.
  for (let pass = 0; pass < 2; pass++) {
    let count = 0;
    for (let page = 1; page === 1 || count < expected; page++) {
      if (!live()) return null;
      progress(
        (pass ? "Conferindo" : "Lendo") +
          " página " +
          page +
          (expected >= 0 ? " de " + Math.max(1, Math.ceil(expected / 25)) : "") +
          "…",
      );
      const data = await call<Page>("clients.read", { ...args, page });
      if (!live()) return null;
      check(
        data &&
          data.page === page &&
          Number.isSafeInteger(data.total) &&
          data.total >= 0 &&
          Array.isArray(data.items) &&
          Array.isArray(data.plans),
      );
      const list = data.plans
        .map(({ id, name, server_id, revision }) => {
          check(label(id) && label(name) && label(server_id) && positive(revision));
          return { id, name, server_id, revision };
        })
        .sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
      if (expected < 0) {
        expected = data.total;
        plans = list;
        signature = JSON.stringify(list);
        byPlan = new Map(plans.map((p) => [p.id, p]));
        check(byPlan.size === plans.length);
      }
      check(
        expected === data.total &&
          data.items.length === Math.min(25, expected - count) &&
          JSON.stringify(list) === signature,
      );
      for (const item of data.items) {
        const row = project(item, byPlan);
        if (pass === 0) {
          const prev = rows.at(-1);
          check(
            !seen.has(row.id) &&
              (!prev ||
                prev.created_at > row.created_at ||
                (prev.created_at === row.created_at && prev.id < row.id)),
          );
          rows.push(row);
          seen.add(row.id);
        } else check(JSON.stringify(rows[count]) === JSON.stringify(row));
        count++;
      }
    }
    check(count === expected && seen.size === expected);
  }
  return { rows, plans, checked: Math.floor(Date.now() / 1000) };
}
export type Totals = { count: number; connections: number; price: number; current: number };
export const empty = (): Totals => ({ count: 0, connections: 0, price: 0, current: 0 });
export function add(t: Totals, r: Row) {
  t.count++;
  t.price += r.price_cents;
  if (r.status === "active" || r.status === "trial") {
    t.current++;
    t.connections += r.connections;
  }
  check(Number.isSafeInteger(t.price) && Number.isSafeInteger(t.connections));
  return t;
}
// Strip controls and invisible formatting. Normalize compatibility characters
// before checking for formula prefixes. Quote every field, including numbers.
function cell(input: string | number) {
  let text = String(input)
    .normalize("NFKC")
    .replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, " ")
    .trim();
  if (/^[=+@-]/u.test(text)) text = "'" + text;
  return '"' + text.replaceAll('"', '""') + '"';
}
const clock = new Intl.DateTimeFormat("pt-BR", {
  timeZone: "America/Sao_Paulo",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
const local = (n: number) => day(n) + " " + clock.format(n * 1000);
export function csv(rows: Row[], plans: Plan[], checked: number) {
  const names = new Map(plans.map((p) => [p.id, p.name]));
  const records: (string | number)[][] = [
    [
      "Consulta (São Paulo)",
      "ID local",
      "ID do responsável (vazio para titular)",
      "ID do servidor",
      "ID do plano",
      "Plano",
      "Cadastro (São Paulo)",
      "Vencimento (São Paulo)",
      "Situação",
      "Modalidade",
      "Conexões do cadastro",
      "Preço cadastrado em centavos (BRL)",
    ],
  ];
  for (const r of rows)
    records.push([
      local(checked),
      r.id,
      r.reseller_id,
      r.server_id,
      r.plan_id,
      names.get(r.plan_id) ?? "",
      local(r.created_at),
      local(r.expires_at),
      states[r.status],
      r.trial ? "Teste" : "Regular",
      r.connections,
      r.price_cents,
    ]);
  return new Blob(["\uFEFF", ...records.map((row) => row.map(cell).join(";") + "\r\n")], {
    type: "text/csv;charset=utf-8",
  });
}

export const scopes = {
  direct: "Somente a carteira direta",
  branch: "Carteira direta e subrevendas",
  descendants: "Somente subrevendas, em todos os níveis",
};

const measures = [
  "count",
  "active",
  "trial",
  "expired",
  "suspended",
  "connections",
  "price",
  "due_7d",
] as const;
type Measures = Record<(typeof measures)[number], number>;
export type Branch = Measures & { id: string; label: string; own: boolean };
export type BranchReport = {
  root: string;
  parent: string | null;
  label: string;
  scope: keyof typeof scopes;
  checked: number;
  branches: Branch[];
  plans: Plan[];
};

export function branchTotals(rows: Branch[]) {
  const total: Measures = {
    count: 0,
    active: 0,
    trial: 0,
    expired: 0,
    suspended: 0,
    connections: 0,
    price: 0,
    due_7d: 0,
  };
  for (const row of rows) {
    for (const k of measures) {
      check(Number.isSafeInteger(row[k]) && row[k] >= 0);
      total[k] += row[k];
      check(Number.isSafeInteger(total[k]));
    }
    const current = row.active + row.trial;
    check(
      row.count === current + row.expired + row.suspended &&
        row.due_7d <= current &&
        row.connections >= current,
    );
  }
  return total;
}

export async function compare(
  call: BusinessProps["call"],
  filters: Filters,
): Promise<BranchReport> {
  const all = filters.reseller_id === "*";
  const root = all ? "" : filters.reseller_id;
  const scope = all ? "branch" : filters.scope;
  const data = await call<BranchReport>("clients.read", {
    ...params(filters),
    branch_report: true,
  });
  check(
    data &&
      data.root === root &&
      data.scope === scope &&
      Object.hasOwn(scopes, scope) &&
      (root ? typeof data.parent === "string" && data.parent !== root : data.parent === null) &&
      label(data.label) &&
      positive(data.checked) &&
      Array.isArray(data.branches) &&
      Array.isArray(data.plans),
  );
  const ids = new Set<string>();
  for (const r of data.branches) {
    check(
      typeof r.id === "string" &&
        (r.id !== "" || root === "") &&
        !ids.has(r.id) &&
        label(r.label) &&
        r.own === (r.id === root),
    );
    ids.add(r.id);
  }
  check(ids.has(root) === (scope !== "descendants") && (scope !== "direct" || ids.size === 1));
  branchTotals(data.branches);
  return data;
}

export function branchCsv(report: BranchReport) {
  const rows = [
    [
      "Consulta (São Paulo)",
      "ID da origem (vazio para titular)",
      "Alcance",
      "ID do ramo (vazio para titular)",
      "Composição",
      "Cadastros",
      "Ativos",
      "Testes vigentes",
      "Vencidos",
      "Suspensos",
      "Conexões vigentes",
      "Preço cadastrado em centavos (BRL)",
      "Vigentes a vencer em 7 dias",
    ],
    ...report.branches.map((b) => [
      local(report.checked),
      report.root,
      scopes[report.scope],
      b.id,
      b.own ? "Diretos da origem" : "Ramo completo",
      ...measures.map((k) => b[k]),
    ]),
  ];
  return new Blob(["\uFEFF", ...rows.map((r) => r.map(cell).join(";") + "\r\n")], {
    type: "text/csv;charset=utf-8",
  });
}
