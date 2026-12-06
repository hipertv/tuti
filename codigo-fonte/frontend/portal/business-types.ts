export type Reseller = {
  id: string;
  revision: number;
  username: string;
  name: string;
  email: string;
  whatsapp: string;
  telegram: string;
  parent_id: string;
  role: string;
  permissions: string[];
  server_ids: string[];
  dns?: Record<string, string>;
  has_password?: boolean;
  force_password_change?: boolean;
  monthly: boolean;
  mode: "fixed" | "connection" | "plan";
  plan_id: string;
  value_cents: number;
  extra_cents: number;
  due_date: string;
  due_time: string;
  recurrence_days: number;
  reload_credits: number;
  reload_mode: "add" | "difference";
  minimum: number;
  max_clients: number;
  inactivity_days: number;
  blocked: boolean;
  effective_blocked: boolean;
  depth: number;
  balance_hundredths: number;
  remote_status: string;
  created_at: number;
  updated_at: number;
};
export type MonthlyPlan = {
  id: string;
  revision: number;
  name: string;
  mode: "fixed" | "connection";
  value_cents: number;
  minimum: number;
  maximum: number;
  active: boolean;
  sort_order: number;
};
export type Business = {
  resellers: Reseller[];
  plans: MonthlyPlan[];
  ledger: {
    at: number;
    from_id: string;
    to_id: string;
    amount_hundredths: number;
    target_balance_hundredths: number;
    debit_hundredths: number;
    reference: string;
    notes?: string;
    kind: string;
  }[];
  renewals: {
    at: number;
    id: string;
    connections: number;
    total_cents: number;
    old_due_date: string;
    new_due_date: string;
    old_balance_hundredths: number;
    new_balance_hundredths: number;
  }[];
  events: { at: number; action: string; id: string; actor: string }[];
  servers: { id: string; name: string }[];
  permissions: Record<string, string>;
  roles: Record<string, string>;
  settings: { min_create_hundredths: number; min_transfer_hundredths: number };
};
export type BusinessProps = {
  data: Business;
  busy: boolean;
  call: <T>(action: string, payload: object) => Promise<T>;
  refresh: () => Promise<void>;
  run: (fn: () => Promise<void>) => void;
  notify: (text: string) => void;
};
export type ClientMetrics = {
  total: number;
  active: number;
  expired: number;
  suspended: number;
  trial: number;
  due_7d: number;
  new_30d: number;
  connections: number;
  by_day: { day: string; count: number }[];
};
export const brl = (n: number) =>
  Number.isSafeInteger(n)
    ? (n / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })
    : "—";
export const credits = (n: number) =>
  Number.isSafeInteger(n) ? (n / 100).toLocaleString("pt-BR", { maximumFractionDigits: 2 }) : "—";
export const dateLabel = (s: string) =>
  /^\d{4}-\d\d-\d\d$/.test(s) ? s.split("-").reverse().join("/") : "—";
export const stamp = (n: number) =>
  Number.isFinite(n)
    ? new Date(n * 1000).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" })
    : "—";
const cal = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "America/Sao_Paulo",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
export const day = (n: number) => cal.format(new Date(n * 1000));
export const offset = (s: string, n: number) =>
  new Date(Date.parse(s + "T12:00:00Z") + n * 86400000).toISOString().slice(0, 10);
export const owner = (data: Business, id: string) =>
  !id ? "Titular" : data.resellers.find((r) => r.id === id)?.username || "Revenda não identificada";
