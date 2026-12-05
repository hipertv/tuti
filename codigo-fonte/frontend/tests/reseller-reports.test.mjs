import test from "node:test";
import assert from "node:assert/strict";
import {
  branchReport,
  calendar,
  deadline,
  defaultMessage,
  invalidPeriod,
  localMinute,
  pastDays,
  reminders,
  reminderText,
} from "../portal/reseller-reports.ts";

// Vetores locais exclusivos destes testes.
const row = (id, parent_id, extra = {}) => ({
  id,
  parent_id,
  username: "conta-" + id,
  name: "",
  role: "revenda",
  revision: 2,
  effective_blocked: false,
  monthly: true,
  due_date: "2028-03-01",
  due_time: "23:30",
  created_at: Date.parse("2028-03-01T01:00:00Z") / 1000,
  ...extra,
});
const a = row("a", "", { monthly: false }),
  b = row("b", "a", { name: "José" }),
  c = row("c", "b", { effective_blocked: true }),
  d = row("d", "", { due_date: "2028-03-08" });
const data = {
  resellers: [c, d, b, a],
  renewals: [
    { id: "b", at: a.created_at },
    { id: "d", at: a.created_at },
  ],
};
const period = { from: "2028-02-29", to: "2028-02-29" },
  f = { role: "", scope: "", status: "" };
const all = { parent: "", query: "", when: "", status: "", from: "", to: "" };
const now = "2028-03-01T15:00";
test("a raiz não conta como filha e o nível é relativo ao responsável", () => {
  const r = branchReport(data, "a", period, f);
  assert.equal(r.directCount, 1);
  assert.equal(r.records.length, 2);
  assert.deepEqual(
    [...r.levels],
    [
      [1, 1],
      [2, 1],
    ],
  );
  assert.equal(r.blocked, 1);
  assert.equal(r.monthly, 2);
  assert.equal(r.created, 2);
  assert.equal(r.renewals, 1);
  assert.equal(r.due, 0);
});
test("filtro mantém descendentes que correspondem mesmo quando a superior está fora do filtro", () => {
  const r = branchReport(data, "", all, { ...f, status: "blocked", scope: "nested" });
  assert.deepEqual(
    r.records.map((x) => x.row.id),
    ["c"],
  );
  assert.equal(r.records[0].level, 3);
  assert.equal(branchReport(data, "", all, { ...f, scope: "direct" }).records.length, 2);
  assert.equal(branchReport(data, "", all, { ...f, role: "sem-cadastro" }).records.length, 0);
});
test("período inclusivo e data civil de São Paulo", () => {
  assert.deepEqual(pastDays("2028-03-01", 2), { from: "2028-02-29", to: "2028-03-01" });
  assert.equal(invalidPeriod({ from: "2028-03-02", to: "2028-03-01" }), true);
  assert.equal(localMinute(new Date("2028-03-01T01:00:00Z")), "2028-02-29T22:00");
  const r = branchReport(data, "", { from: "2028-03-01", to: "2028-03-01" }, f);
  assert.equal(r.records.length, 4);
  assert.equal(r.created, 0);
  assert.equal(r.due, 2);
  assert.equal(r.renewals, 0);
});
test("lembretes restringem seleção às diretas e respeitam busca, situação e datas", () => {
  const ids = (patch) => reminders(data.resellers, { ...all, ...patch }, now).map((x) => x.id);
  assert.deepEqual(ids({}), ["d"]);
  assert.deepEqual(ids({ parent: "a", query: "JOSE" }), ["b"]);
  assert.deepEqual(ids({ parent: "b", status: "active" }), []);
  assert.deepEqual(ids({ parent: "b", status: "blocked" }), ["c"]);
  assert.deepEqual(ids({ when: "week" }), []);
  assert.deepEqual(ids({ parent: "a", when: "week" }), ["b"]);
  assert.deepEqual(ids({ from: "2028-03-09", to: "2028-03-07" }), []);
  assert.deepEqual(ids({ parent: "a", from: "2028-03-01", to: "2028-03-01" }), ["b"]);
});
test("prazo atingido no minuto indicado, sem inferir pagamento", () => {
  assert.equal(deadline(b, now), "today");
  assert.equal(deadline(b, "2028-03-01T23:30"), "overdue");
  assert.equal(deadline(d, now), "future");
});
test("mensagem usa somente os dados do destinatário e substitui cada marcador uma vez por ocorrência", () => {
  assert.match(reminderText(b, defaultMessage), /José.*01\/03\/2028.*23:30/);
  assert.equal(reminderText(c, "{revenda} {revenda}"), "conta-c conta-c");
  assert.equal(reminderText({ ...b, name: "{hora}" }, "{revenda}"), "{hora}");
});
test("calendário tem início UTC correto, identidade estável e um evento por seleção", () => {
  const s = calendar([b, d], new Date("2028-02-15T12:00:00Z"));
  assert.match(s, /DTSTART:20280302T023000Z\r\n/);
  assert.match(s, /DTSTAMP:20280215T120000Z/);
  assert.equal(s.match(/BEGIN:VEVENT/g).length, 2);
  assert.equal(s.match(/UID:.*\r/g)[0], calendar([b]).match(/UID:.*\r/g)[0]);
  assert.equal(s.includes("José"), false);
  assert.equal(s.endsWith("END:VCALENDAR\r\n"), true);
  assert.throws(() => calendar([]));
  assert.throws(() => calendar([a]));
  assert.throws(() => calendar([b, b]));
});
test("calendário dobra linhas respeitando 75 bytes e mantém UTF-8 e caracteres reservados", () => {
  const username = "á".repeat(64) + ",;\ntexto";
  const s = calendar([{ ...b, username }]);
  assert.ok(s.split("\r\n").every((line) => Buffer.byteLength(line) <= 75));
  assert.ok(s.replaceAll("\r\n ", "").includes("á".repeat(64) + "\\,\\;\\ntexto"));
});
