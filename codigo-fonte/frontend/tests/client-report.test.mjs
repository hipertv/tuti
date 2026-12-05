import test from "node:test";
import assert from "node:assert/strict";
import {
  collect,
  initial,
  boundary,
  ReportError,
  csv,
  empty,
  add,
} from "../portal/client-report.ts";

const plan = { id: "idp", server_id: "ids", name: "Plano", revision: 1 };
const records = Array.from({ length: 26 }, (_, i) => ({
  id: String(i).padStart(4, "0"),
  name: "privado",
  username: "login-privado",
  notes: "nota privada",
  email: "interno@example.test",
  server_id: "ids",
  plan_id: "idp",
  reseller_id: "",
  status: "active",
  trial: 0,
  created_at: 1760000000,
  expires_at: 1800000000,
  connections: 2,
  price_cents: 165,
  revision: 1,
}));
const scan = (mutate = () => {}, live = () => true, filters = initial(false), items = records) => {
  let n = 0;
  return collect(
    async (action, d) => {
      assert.equal(action, "clients.read");
      const result = structuredClone({
        items: items.slice((d.page - 1) * 25, d.page * 25),
        plans: [plan],
        total: items.length,
        page: d.page,
      });
      mutate(result, ++n, d);
      return result;
    },
    filters,
    live,
    () => {},
  );
};
test("páginas completas e ordenadas, duas passagens e redução sem contatos", async () => {
  const pages = [];
  const result = await scan((_r, _n, d) => pages.push(d.page));
  assert.deepEqual(pages, [1, 2, 1, 2]);
  assert.equal(result.rows.length, 26);
  assert.deepEqual(result.rows.reduce(add, empty()), {
    count: 26,
    connections: 52,
    price: 4290,
    current: 26,
  });
  assert.ok(
    !("notes" in result.rows[0]) && !("username" in result.rows[0]) && !("email" in result.rows[0]),
  );
});
test("carteira vazia e múltiplo exato de 25", async () => {
  for (const n of [0, 25]) {
    const calls = [];
    const result = await scan(
      (_r, _n, d) => calls.push(d.page),
      undefined,
      undefined,
      records.slice(0, n),
    );
    assert.equal(result.rows.length, n);
    assert.deepEqual(calls, [1, 1]);
  }
});
for (const [name, modify] of [
  ["página incorreta", (r) => r.page++],
  ["total divergente", (r) => r.total++],
  ["página truncada", (r) => r.items.pop()],
  ["duplicação entre páginas", (r) => (r.items[0].id = records[0].id)],
  ["mudança no catálogo", (r) => r.plans[0].revision++],
  ["preço inválido", (r) => (r.items[0].price_cents = 1.5)],
  ["plano desconhecido", (r) => (r.items[0].plan_id = "outro")],
])
  test("recusa " + name, () =>
    assert.rejects(
      scan((r, n) => {
        if (n === 2) modify(r);
      }),
      ReportError,
    ),
  );
test("alterações na segunda leitura e inversão de ordem descartam o resultado", async () => {
  await assert.rejects(
    scan((r, n) => {
      if (n === 3) r.items[0].revision++;
    }),
    ReportError,
  );
  await assert.rejects(
    scan((r, n) => {
      if (n === 1) r.items.reverse();
    }),
    ReportError,
  );
});
test("cancelamento e falha de transporte não devolvem lista parcial", async () => {
  let live = true;
  assert.equal(
    await scan(
      () => {
        live = false;
      },
      () => live,
    ),
    null,
  );
  await assert.rejects(
    scan((_r, n) => {
      if (n === 2) throw new Error("rede");
    }),
    /rede/,
  );
});
test("intervalo civil inclusivo de São Paulo e filtro exclusivo do titular", async () => {
  assert.equal(boundary("2018-11-05") - boundary("2018-11-04"), 23 * 3600);
  assert.equal(boundary("2019-02-17") - boundary("2019-02-16"), 25 * 3600);
  const date = "2028-02-29";
  await scan(
    (_r, _n, d) => {
      assert.equal(d.expires_from, Date.parse(date + "T03:00:00Z") / 1000);
      assert.equal(d.expires_to - d.expires_from, 86399);
      assert.equal(d.reseller_id, "");
    },
    undefined,
    { ...initial(false), expires_from: date, expires_to: date, reseller_id: "" },
  );
  await assert.rejects(
    scan(undefined, undefined, {
      ...initial(false),
      created_from: "2028-04-02",
      created_to: "2028-04-01",
    }),
    ReportError,
  );
});
test("CSV cita campos, neutraliza fórmulas e exclui identidade, notas e contato", async () => {
  for (const prefix of ["=", "+", "-", "@", "＝"]) {
    const blob = csv(
      records,
      [{ ...plan, name: "\u200b\t" + prefix + '1;"item"\r\n' }],
      1760000000,
    );
    const value = await blob.text();
    assert.equal(value.split("\r\n").length, 28);
    assert.ok(value.includes("\"'" + prefix.normalize("NFKC") + '1;""item"""'));
    assert.doesNotMatch(value, /privad|example\.test/);
  }
});
test("vencidos e suspensos conservam o preço e ficam fora das conexões vigentes", () => {
  const rows = ["active", "trial", "expired", "suspended"].map((status) => ({
    ...records[0],
    status,
  }));
  assert.deepEqual(rows.reduce(add, empty()), { count: 4, current: 2, connections: 4, price: 660 });
});
