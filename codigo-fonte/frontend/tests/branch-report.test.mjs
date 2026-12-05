import test from "node:test";
import assert from "node:assert/strict";
import { initial, compare, branchTotals, branchCsv, ReportError } from "../portal/client-report.ts";

const own = {
  id: "",
  label: "Titular",
  own: true,
  count: 3,
  active: 1,
  trial: 1,
  expired: 1,
  suspended: 0,
  connections: 4,
  price: 3000,
  due_7d: 1,
};
const sub = {
  ...own,
  id: "sub",
  label: "revenda-interna",
  own: false,
  count: 1,
  active: 0,
  trial: 0,
  expired: 0,
  suspended: 1,
  connections: 0,
  price: 200,
  due_7d: 0,
};
const full = {
  root: "",
  parent: null,
  label: "Titular",
  scope: "branch",
  checked: 1760000000,
  branches: [own, sub],
  plans: [],
};

test("resumo de toda a carteira solicita apenas uma consulta sem página", async () => {
  let calls = 0;
  const report = await compare(async (name, data) => {
    calls++;
    assert.equal(name, "clients.read");
    assert.deepEqual(data, { branch_report: true });
    return full;
  }, initial(false));
  assert.equal(calls, 1);
  assert.deepEqual(branchTotals(report.branches), {
    count: 4,
    active: 1,
    trial: 1,
    expired: 1,
    suspended: 1,
    connections: 4,
    price: 3200,
    due_7d: 1,
  });
});

test("agenda conserva período, situação e alcance mesmo em ramo vazio", async () => {
  const filters = { ...initial(true), reseller_id: "sub", scope: "descendants", status: "active" };
  const report = await compare(async (_, data) => {
    assert.equal(data.reseller_id, "sub");
    assert.equal(data.scope, "descendants");
    assert.equal(data.status, "active");
    assert.equal(data.expires_to - data.expires_from, 604799);
    return { ...full, root: "sub", parent: "", scope: "descendants", branches: [] };
  }, filters);
  assert.equal(branchTotals(report.branches).count, 0);
});

test("totais incoerentes, duplicatas ou origem divergente interrompem a comparação", async () => {
  for (const fields of [
    { root: "outra" },
    { scope: "direct" },
    { branches: [sub] },
    { branches: [own, sub, sub] },
    { branches: [{ ...own, due_7d: 3 }] },
    { branches: [{ ...own, price: -1 }] },
    { branches: [{ ...own, count: 1 }] },
    { branches: [{ ...own, price: Number.MAX_SAFE_INTEGER }, sub] },
  ])
    await assert.rejects(
      compare(async () => ({ ...full, ...fields }), initial(false)),
      ReportError,
    );
});

test("CSV agrega todos os ramos, omite nomes e protege identificadores", async () => {
  const rows = Array.from({ length: 27 }, (_, i) => ({ ...sub, id: i ? "id" + i : "=1+2" }));
  const csv = await branchCsv({ ...full, branches: [own, ...rows] }).text();
  assert.equal(csv.trim().split("\r\n").length, 29);
  assert.ok(csv.includes('"\'=1+2"'));
  assert.ok(csv.includes('"id26"'));
  assert.ok(!csv.includes("revenda-interna"));
});
