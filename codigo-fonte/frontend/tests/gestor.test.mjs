import { test } from "node:test";
import assert from "node:assert/strict";
import {
  generateIdentifier,
  generateStrongPassword,
  passwordComposition,
} from "../src/lib/xuiStrongPassword.ts";
import {
  nativeDashboardMetrics,
  nativeState,
  initialFilters,
  matchesClient,
} from "../src/lib/xuiIndicators.ts";
import {
  overviewPayments,
  overviewInvoices,
  forecast,
  withoutExamples,
} from "../src/lib/overviewFinance.ts";

// Dados efêmeros de testes unitários. Nenhuma chamada HTTP.
const now = Date.parse("2026-01-02T10:30:00Z");
const client = {
  status: "ACTIVE",
  enabled: true,
  adminEnabled: true,
  syncStatus: "verified",
  isTrial: false,
  created: "2026-01-01T02:30:00Z",
  lastSyncAt: "2026-01-02T10:00:00Z",
  expiresAt: now / 1000 + 3600,
  connections: 3,
  planId: "p",
};
const pix = { confirmed_at: "2026-01-01T03:00:00Z", payment_method: " PIX ", amount: 0.1 };
test("mil senhas de 24 caracteres satisfazem a composição, sem imprimir valores", () => {
  const values = new Set();
  for (let i = 0; i < 1000; i++) {
    const value = generateStrongPassword();
    assert.equal(value.length, 24);
    assert.equal(passwordComposition(value).classes, 4);
    values.add(value);
  }
  assert.equal(values.size, 1000);
});
test("formatos independentes, tamanhos e restrições locais", () => {
  for (const length of [4, 24, 128]) {
    assert.match(generateIdentifier("numbers", length), new RegExp("^[0-9]{" + length + "}$"));
    assert.match(generateIdentifier("letters", length), new RegExp("^[a-zA-Z]{" + length + "}$"));
    const mixed = generateIdentifier("mixed", length, ["AB", "12"]);
    assert.equal(mixed.length, length);
    assert.match(mixed, /[0-9]/);
    assert.match(mixed, /[a-z]/i);
    assert.doesNotMatch(mixed, /ab|12/i);
  }
  assert.throws(() => generateIdentifier("numbers", 4, [..."0123456789"]));
  for (const n of [NaN, 3, 129, 4.5]) assert.throws(() => generateIdentifier("letters", n));
  assert.throws(() => generateStrongPassword(13));
});
test("estado comercial, sincronização e datas de São Paulo", () => {
  const other = { ...client, syncStatus: "divergent", lastSyncAt: "" };
  const rows = [client, other, { ...client, isTrial: true }, { ...client, expiresAt: now / 1000 }];
  const m = nativeDashboardMetrics(rows, now);
  assert.deepEqual([m.active, m.inactive, m.trial, m.unknown, m.pending], [1, 1, 1, 1, 1]);
  assert.equal(m.latestSync, Date.parse(client.lastSyncAt));
  assert.equal(m.newClients.find((c) => c.key === "2025-12-31").valor, 4);
  assert.equal(nativeState({ ...client, enabled: false }, now), "inactive");
});
test("atalhos de vencimento abrem o mesmo conjunto do painel nos limites de sete dias", () => {
  const rows = [-8, -7, 0, 1, 7, 8].map((d) => ({ ...client, expiresAt: now / 1000 + d * 86400 }));
  rows.push({ ...client, syncStatus: "remote_missing" });
  const m = nativeDashboardMetrics(rows, now);
  for (const [filter, expected] of [
    ["vence-7d", m.upcoming],
    ["vencidos-7d", m.expired],
  ]) {
    assert.deepEqual(
      rows.filter((c) => matchesClient(c, initialFilters, filter, now)),
      expected,
    );
  }
});
test("filtros combinam plano, datas inclusivas, conexões, sincronização e modalidade", () => {
  const f = {
    ...initialFilters,
    plan: "p",
    createdTo: "2025-12-31",
    expiresFrom: "2026-01-02",
    connections: "3",
    sync: "verified",
    test: "no",
  };
  assert.equal(matchesClient(client, f, null, now), true);
  for (const x of [
    { test: "yes" },
    { plan: "q" },
    { sync: "pending" },
    { connections: "4" },
    { createdTo: "2025-12-30" },
    { expiresFrom: "2026-01-03" },
  ])
    assert.equal(matchesClient(client, { ...f, ...x }, null, now), false);
});
test("Pix confirmado é separado dos demais meios e o mês segue Brasília", () => {
  const prev = { ...pix, confirmed_at: "2026-01-01T02:59:59Z" };
  const p = overviewPayments(
    [
      prev,
      pix,
      { ...pix, payment_method: "CARTAO_CREDITO", amount: 0.2 },
      { ...pix, confirmed_at: "" },
    ],
    now,
  );
  assert.deepEqual(p.pix, [pix, prev]);
  assert.equal(p.current, 0.3);
  assert.equal(p.previous, 0.1);
  assert.equal(p.days.at(-2).valor, 0.3);
  assert.throws(() => overviewPayments([{ ...pix, amount: 0.123 }], now));
  assert.throws(() => overviewPayments([{ ...pix, confirmed_at: "inválida" }], now));
});
test("previsão em centavos inclui apenas abertas no mês e discrimina atrasadas", () => {
  const a = { due_date: "2026-01-04", status: "PENDING", amount: 0.2 };
  const m = overviewInvoices(
    [a, { ...a, status: "PAID" }, { ...a, status: "OVERDUE", due_date: "2025-12-31" }],
    now,
  );
  assert.deepEqual(m, { count: 2, overdue: 1, total: 0.4, due: 20 });
  assert.equal(forecast(0.1, m.due), 0.3);
});

test("exclui faturas marcadas e seus pagamentos relacionados", () => {
  const r = withoutExamples(
    [{ id: "a", client_name: "[EXEMPLO] Registro" }, { id: "b" }],
    [{ invoice_id: "a" }, { invoice_id: "b" }],
  );
  assert.deepEqual(r, { invoices: [{ id: "b" }], payments: [{ invoice_id: "b" }], excluded: 1 });
});
