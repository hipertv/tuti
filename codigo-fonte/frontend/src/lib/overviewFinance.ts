import type { Invoice, Payment } from "@/types/iptv";
import { dateKey, offsetKey } from "./xuiIndicators.ts";

// Valores exibidos em BRL. Se o valor recebido não representa centavos exatos,
// omitir o total afetado e sinalizar inconsistência em vez de aproximá-lo.
function cents(amount: number) {
  const n = Math.round(amount * 100);
  if (!Number.isSafeInteger(n) || n / 100 !== amount) throw new Error("INVALID_AMOUNT");
  return n;
}
function sum(a: number, b: number) {
  if (!Number.isSafeInteger(a + b)) throw new Error("INVALID_TOTAL");
  return a + b;
}
export function overviewPayments(rows: Payment[], now = Date.now()) {
  const today = dateKey(now);
  const month = today.slice(0, 7);
  const prev = offsetKey(month + "-01", -1).slice(0, 7);
  const byDate = new Map<string, number>();
  const confirmed: Payment[] = [];
  let current = 0,
    previous = 0;
  for (const row of rows) {
    if (!row.confirmed_at) continue;
    const when = Date.parse(row.confirmed_at);
    if (!Number.isFinite(when) || when > now) throw new Error("INVALID_CONFIRMATION");
    const key = dateKey(when),
      value = cents(row.amount);
    byDate.set(key, sum(byDate.get(key) ?? 0, value));
    if (key.startsWith(month)) current = sum(current, value);
    if (key.startsWith(prev)) previous = sum(previous, value);
    if (row.payment_method?.trim().toUpperCase() === "PIX") confirmed.push(row);
  }
  const pix = confirmed
    .sort((a, b) => Date.parse(b.confirmed_at) - Date.parse(a.confirmed_at))
    .slice(0, 6);
  const days = Array.from({ length: 14 }, (_, i) => {
    const key = offsetKey(today, i - 13);
    return { dia: key.slice(8) + "/" + key.slice(5, 7), valor: (byDate.get(key) ?? 0) / 100 };
  });
  return { current: current / 100, previous: previous / 100, pix, days };
}
export function overviewInvoices(rows: Invoice[], now = Date.now()) {
  const month = dateKey(now).slice(0, 7);
  let total = 0,
    due = 0,
    count = 0,
    overdue = 0;
  for (const row of rows) {
    if (row.status !== "PENDING" && row.status !== "OVERDUE") continue;
    count++;
    if (row.status === "OVERDUE") overdue++;
    total = sum(total, cents(row.amount));
    const date = /^\d{4}-\d\d-\d\d$/.test(row.due_date)
      ? row.due_date
      : dateKey(Date.parse(row.due_date));
    if (date.startsWith(month)) due = sum(due, cents(row.amount));
  }
  return { count, overdue, total: total / 100, due };
}
export function forecast(current: number, due: number) {
  return sum(cents(current), due) / 100;
}

// Caso uma fatura esteja explicitamente marcada como demonstração, não
// incluir nem ela nem seus recebimentos associados nos indicadores.
export function withoutExamples(invoices: Invoice[], payments: Payment[]) {
  const excluded = new Set(
    invoices
      .filter((i) => i.client_name?.trim().toUpperCase().startsWith("[EXEMPLO]"))
      .map((i) => i.id),
  );
  return {
    invoices: invoices.filter((i) => !excluded.has(i.id)),
    payments: payments.filter((p) => !excluded.has(p.invoice_id)),
    excluded: excluded.size,
  };
}
