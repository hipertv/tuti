import test from "node:test";
import assert from "node:assert/strict";
import { changed, remaining } from "../portal/watch-access.ts";

const access = {
  generation: 2,
  allowed: true,
  renewal_allowed: true,
  status: "trial",
  maintenance: false,
  expires_at: 250,
  session_expires: 300,
  server_time: 200,
};

test("o painel usa o primeiro prazo do servidor, mesmo com relógio local diferente", () => {
  assert.equal(remaining(access), 50000);
  assert.equal(remaining({ ...access, session_expires: 242 }), 42000);
  assert.equal(remaining({ ...access, server_time: 260 }), 0);
  assert.equal(remaining({ ...access, allowed: false, server_time: 260 }), 40000);
});

test("a consulta de acesso preserva formulários enquanto a autorização permanece estável", () => {
  assert.equal(changed(access, { ...access, server_time: 202 }), false);
  assert.equal(changed(access, null), true);
  for (const patch of [
    { allowed: false },
    { renewal_allowed: false },
    { status: "suspended" },
    { maintenance: true },
    { generation: 3 },
    { expires_at: 310 },
    { session_expires: 201 },
  ])
    assert.equal(changed(access, { ...access, ...patch }), true);
});
