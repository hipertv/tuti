import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Check, Network, Shield, Undo2 } from "lucide-react";
import { XuiCommercialSwitch as Switch } from "../src/components/XuiCommercialSwitch";
import { type BusinessProps, type Reseller } from "./business-types";

type Rights = Pick<Reseller, "permissions" | "server_ids">;
type Request = Rights & Pick<Reseller, "id" | "revision">;
type Change = Pick<Reseller, "id" | "username"> & { before: Rights; after: Rights };
type Result = { id: string; changes: Change[] };
type Preview = Result & { proof: string };
type Review = Preview & { request: Request };

const normal = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
const status = (r: Reseller) =>
  r.blocked ? "Bloqueio próprio" : r.effective_blocked ? "Bloqueio herdado" : "Sem bloqueio";
const changed = (a: string[], b: string[]) => a.filter((key) => !b.includes(key));

function branch(rows: Reseller[], selected: Reseller) {
  const byId = new Map(rows.map((r) => [r.id, r]));
  const children = new Map<string, Reseller[]>();
  for (const r of rows) {
    if (!children.has(r.parent_id)) children.set(r.parent_id, []);
    children.get(r.parent_id)!.push(r);
  }
  const parents = new Set<Reseller>();
  for (let r = byId.get(selected.parent_id); r && !parents.has(r); r = byId.get(r.parent_id))
    parents.add(r);
  const descendants = new Set(children.get(selected.id) || []);
  for (const r of descendants) for (const child of children.get(r.id) || []) descendants.add(child);
  return { byId, ancestors: Array.from(parents).reverse(), descendants: Array.from(descendants) };
}

function Editor(p: BusinessProps & { selected: Reseller }) {
  const { selected: r, data, busy } = p;
  const { byId, ancestors, descendants } = useMemo(
    () => branch(data.resellers, r),
    [data.resellers, r],
  );
  const parent = byId.get(r.parent_id);
  const [rights, setRights] = useState<Rights>({
    permissions: r.permissions,
    server_ids: r.server_ids,
  });
  const [review, setReview] = useState<Review | null>(null);
  const [accepted, setAccepted] = useState(false);
  const summary = useRef<HTMLElement>(null);
  const names = new Map(data.servers.map((s) => [s.id, s.name]));
  const cascade = review?.changes.filter((c) => c.id !== r.id).length || 0;
  useEffect(() => {
    if (review) summary.current?.focus();
  }, [review]);

  function invalidate() {
    setReview(null);
    setAccepted(false);
  }
  function edit(field: keyof Rights, id: string, on: boolean) {
    invalidate();
    setRights((old) => ({
      ...old,
      [field]: on ? [...old[field], id] : old[field].filter((x) => x !== id),
    }));
  }
  function preview() {
    invalidate();
    const request = { id: r.id, revision: r.revision, ...rights };
    p.run(async () => {
      const result = await p.call<Preview>("business.permissions_preview", request);
      if (
        result.id !== r.id ||
        !Array.isArray(result.changes) ||
        (result.changes.length && !result.proof)
      )
        throw new Error("Prévia incompleta. Atualize o cadastro antes de continuar.");
      setReview({ ...result, request });
    });
  }
  function save() {
    if (!review?.changes.length || (cascade && !accepted)) return;
    p.run(async () => {
      try {
        const result = await p.call<Result>("business.permissions", {
          ...review.request,
          proof: review.proof,
        });
        if (
          result.id !== r.id ||
          !Array.isArray(result.changes) ||
          result.changes.length !== review.changes.length
        )
          throw new Error("Confirmação incompleta. Atualize os dados e confira a auditoria.");
        p.notify("Permissões locais atualizadas.");
        await p.refresh();
      } finally {
        invalidate();
      }
    });
  }
  function differences(a: Rights, b: Rights) {
    return [
      ...changed(a.permissions, b.permissions).map((k) => data.permissions[k] || k),
      ...changed(a.server_ids, b.server_ids).map(
        (k) => "Servidor · " + (names.get(k) || "Cadastro indisponível"),
      ),
    ];
  }
  return (
    <>
      <section className="box" aria-label="Ramo selecionado">
        <div className="tools">
          <Network size={20} aria-hidden />
          <strong className="text-base">{r.username}</strong>
          <span className="tag">{data.roles[r.role]}</span>
          <span className="tag">{status(r)}</span>
        </div>
        <p className="hint">Superior direto · {parent?.username || "Titular da empresa"}</p>
        <p className="hint">
          {["Titular", ...ancestors.map((a) => a.username), r.username].join(" → ")}
        </p>
        {r.effective_blocked && (
          <p className="note">Ajustar permissões mantém o bloqueio existente.</p>
        )}
        {descendants.length ? (
          <details>
            <summary>Subrevendas deste ramo ({descendants.length})</summary>
            <ul>
              {descendants.map((child) => (
                <li className="line" key={child.id}>
                  {byId.get(child.parent_id)?.username} → <strong>{child.username}</strong> ·{" "}
                  {status(child)}
                </li>
              ))}
            </ul>
          </details>
        ) : (
          <p className="hint">Esta revenda não tem subrevendas.</p>
        )}
      </section>
      <section className="box space-y-5" aria-label="Concessões locais">
        <div>
          <h2>Direitos da revenda</h2>
          <p className="hint">
            {parent
              ? "Os controles fora do limite concedido a " +
                parent.username +
                " ficam indisponíveis."
              : "A revenda responde diretamente ao titular. Os servidores disponíveis pertencem a esta empresa."}
          </p>
          <p className="hint">
            Ao retirar um direito ou servidor, as subrevendas que dependem dele também o perdem. Uma
            concessão posterior vale apenas para a revenda selecionada.
          </p>
        </div>
        <fieldset className="space-y-3">
          <legend className="text-base font-semibold">Créditos em homologação</legend>
          {Object.entries(data.permissions).map(([key, label]) => {
            const outside = !!parent && !parent.permissions.includes(key);
            const restricted =
              key === "credits.infinite" &&
              !rights.permissions.includes(key) &&
              (r.balance_hundredths > 0 || r.reload_credits > 0);
            return (
              <Switch
                key={key}
                label={label}
                checked={rights.permissions.includes(key)}
                description={
                  outside
                    ? "O superior não possui este direito."
                    : restricted
                      ? "Para habilitar, confira o saldo existente e a recarga da revenda."
                      : undefined
                }
                disabled={busy || outside || restricted}
                onChange={(on) => edit("permissions", key, on)}
              />
            );
          })}
        </fieldset>
        <fieldset className="space-y-3">
          <legend className="text-base font-semibold">Servidores da empresa</legend>
          {data.servers.length === 0 && (
            <p className="hint">Nenhum servidor cadastrado nesta empresa.</p>
          )}
          {data.servers.map((s) => {
            const outside = !!parent && !parent.server_ids.includes(s.id);
            return (
              <Switch
                key={s.id}
                label={"Servidor · " + s.name}
                checked={rights.server_ids.includes(s.id)}
                description={outside ? "O superior não tem acesso a este servidor." : undefined}
                disabled={busy || outside}
                onChange={(on) => edit("server_ids", s.id, on)}
              />
            );
          })}
          <p className="hint">
            Se houver clientes vinculados a um servidor que sairá do ramo, a validação pode impedir
            a retirada.
          </p>
        </fieldset>
        <div className="tools">
          <button className="action primary" disabled={busy} onClick={preview}>
            <Shield size={16} />
            Revisar alterações
          </button>
          <button
            className="action"
            disabled={busy}
            onClick={() => {
              invalidate();
              setRights({ permissions: r.permissions, server_ids: r.server_ids });
            }}
          >
            <Undo2 size={16} />
            Descartar alterações
          </button>
        </div>
      </section>
      {review && (
        <section className="box" tabIndex={-1} ref={summary} aria-label="Revisão de permissões">
          <h2>Revisão de permissões</h2>
          {!review.changes.length ? (
            <p role="status">Nenhuma alteração para aplicar.</p>
          ) : (
            <>
              <p className="hint">
                Confira todas as contas abaixo. A confirmação aplica o conjunto inteiro. Os demais
                direitos são preservados.
              </p>
              {review.changes.map((change) => {
                const added = differences(change.after, change.before),
                  removed = differences(change.before, change.after);
                return (
                  <article className="line" key={change.id}>
                    <div className="tools">
                      <strong>{change.username}</strong>
                      <span className="tag">
                        {change.id === r.id ? "Selecionada" : "Subrevenda"}
                      </span>
                    </div>
                    {added.length > 0 && (
                      <p>
                        <strong>Conceder</strong> · {added.join(" · ")}
                      </p>
                    )}
                    {removed.length > 0 && (
                      <p>
                        <strong>Retirar</strong> · {removed.join(" · ")}
                      </p>
                    )}
                  </article>
                );
              })}
              {cascade > 0 && (
                <div className="mb-4">
                  <p className="note">
                    Subrevendas com retiradas neste ramo · {cascade}. Reativar o direito no superior
                    depois não o devolve automaticamente às subrevendas.
                  </p>
                  <Switch
                    label="Conferi as retiradas nas subrevendas"
                    checked={accepted}
                    disabled={busy}
                    onChange={setAccepted}
                  />
                </div>
              )}
              <div className="tools">
                <button
                  className="action primary"
                  disabled={busy || (cascade > 0 && !accepted)}
                  onClick={save}
                >
                  <Check size={16} />
                  Confirmar alterações locais
                </button>
                <button className="action" disabled={busy} onClick={invalidate}>
                  Cancelar revisão
                </button>
              </div>
            </>
          )}
        </section>
      )}
    </>
  );
}

export function Permissions(p: BusinessProps) {
  const [id, setId] = useState(""),
    [search, setSearch] = useState("");
  const selected = p.data.resellers.find((r) => r.id === id);
  const term = normal(search.trim());
  const options = p.data.resellers.filter(
    (r) => r.id === id || normal(r.username + " " + r.name).includes(term),
  );
  // Uma nova leitura com revisões ou servidores diferentes descarta a prova anterior.
  const snapshot =
    selected &&
    JSON.stringify([id, p.data.resellers.map((r) => [r.id, r.revision]), p.data.servers]);
  return (
    <div className="space-y-5">
      <section className="box">
        <h2>Permissões por revenda</h2>
        <p className="hint">
          O titular controla os direitos comerciais locais de cada ramo. Esta tela não cria acesso
          de revendedor ao portal nem envia alterações ao XUI.
        </p>
        {p.data.resellers.length ? (
          <div className="fields">
            <label>
              Buscar por usuário ou nome
              <input
                type="search"
                value={search}
                disabled={p.busy}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <label>
              Revenda
              <select
                name="permission_target"
                value={selected?.id || ""}
                disabled={p.busy}
                onChange={(e) => setId(e.target.value)}
              >
                <option value="">Escolha a revenda</option>
                {options.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.username}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : (
          <p className="hint">Cadastre uma revenda para configurar permissões.</p>
        )}
        <div className="tools mt-3">
          <a className="link" href="#revendas">
            Ver revendas <ArrowRight size={15} />
          </a>
          <a className="link" href="#auditoria">
            Auditoria comercial <ArrowRight size={15} />
          </a>
        </div>
      </section>
      {selected && <Editor key={snapshot} {...p} selected={selected} />}
    </div>
  );
}
