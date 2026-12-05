import { useEffect, useRef, useState } from "react";
import { Copy, RefreshCw, Save } from "lucide-react";
import type { BusinessProps } from "./business-types";
type Rules = { format: string; length: number; blocked: string[] };
export function RulesForm({
  rules,
  busy,
  save,
}: {
  rules: Rules;
  busy: boolean;
  save: (r: Rules) => void;
}) {
  const [error, setError] = useState("");
  return (
    <form
      key={JSON.stringify(rules)}
      onChange={() => setError("")}
      onSubmit={(e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        const blocked = [
          ...new Set(
            String(f.get("blocked"))
              .split(/\r?\n/)
              .map((x) => x.trim().toLowerCase())
              .filter(Boolean),
          ),
        ];
        if (blocked.length > 80 || blocked.some((x) => Array.from(x).length > 48)) {
          setError("Use até 80 sequências com no máximo 48 caracteres cada.");
          return;
        }
        save({ format: String(f.get("format")), length: Number(f.get("length")), blocked });
      }}
    >
      <fieldset disabled={busy} className="grid min-w-0 gap-4 sm:grid-cols-2">
        <label>
          Formato
          <select name="format" defaultValue={rules.format}>
            <option value="mixed">Letras e números</option>
            <option value="numbers">Somente números</option>
            <option value="letters">Somente letras</option>
          </select>
        </label>
        <label>
          Quantidade de caracteres
          <input
            name="length"
            type="number"
            required
            min={4}
            max={128}
            defaultValue={rules.length}
          />
        </label>
        <label className="sm:col-span-2">
          Sequências bloqueadas, uma por linha
          <textarea rows={4} name="blocked" defaultValue={rules.blocked.join("\n")} />
        </label>
      </fieldset>
      <p className="hint">
        O formato e o tamanho orientam as sugestões. As sequências bloqueadas também se aplicam ao
        digitar um usuário. A carteira verifica a disponibilidade local em cada servidor.
      </p>
      {error && <p role="alert">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button className="action primary" disabled={busy}>
          <Save size={16} />
          Salvar preferências
        </button>
        <button type="reset" className="action" disabled={busy} onClick={() => setError("")}>
          Desfazer edição
        </button>
      </div>
    </form>
  );
}
export function ClientSettings({ data, busy, call, run, notify }: BusinessProps) {
  const [rules, setRules] = useState<Rules | null>(null),
    [error, setError] = useState(""),
    [sid, select] = useState(""),
    [user, suggest] = useState(""),
    [tick, reload] = useState(0);
  const api = useRef(call);
  api.current = call;
  useEffect(() => {
    let live = true;
    setError("");
    suggest("");
    api
      .current<{ rules: Rules }>("clients.read", {})
      .then((r) => {
        if (live) setRules(r.rules);
      })
      .catch(() => {
        if (live) setError("Preferências indisponíveis. Atualize a consulta.");
      });
    return () => {
      live = false;
    };
  }, [tick, data]);
  if (error)
    return (
      <section role="alert" className="box">
        {error}{" "}
        <button className="action" onClick={() => reload((x) => x + 1)}>
          Atualizar preferências
        </button>
      </section>
    );
  if (!rules) return <p role="status">Carregando preferências…</p>;
  return (
    <div className="space-y-4">
      <section className="box">
        <h2>Geração de usuários</h2>
        <RulesForm
          rules={rules}
          busy={busy}
          save={(d) =>
            run(async () => {
              const fresh = await call<{ rules: Rules }>("clients.read", {});
              if (JSON.stringify(fresh.rules) !== JSON.stringify(rules)) {
                setError("As preferências mudaram em outra consulta. Recarregue antes de editar.");
                return;
              }
              await call("clients.rules", d);
              setRules(null);
              reload((x) => x + 1);
              notify("Preferências de clientes salvas.");
            })
          }
        />
      </section>
      <section className="box">
        <h2>Conferir a configuração salva</h2>
        <p className="hint">
          A sugestão usa as regras já gravadas. Nenhum cliente será criado e o nome continuará
          disponível até o cadastro. A compatibilidade do formato com o XUI depende do contrato do
          servidor.
        </p>
        {data.servers.length ? (
          <>
            <label>
              Servidor para conferência
              <select
                disabled={busy}
                value={sid}
                onChange={(e) => {
                  select(e.target.value);
                  suggest("");
                }}
              >
                <option value="">Selecione</option>
                {data.servers.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                className="action"
                disabled={busy || !data.servers.some((s) => s.id === sid)}
                onClick={() =>
                  run(async () => {
                    suggest("");
                    suggest(
                      (
                        await call<{ username: string }>("clients.suggest", {
                          server_id: sid,
                          format: rules.format,
                          length: rules.length,
                        })
                      ).username,
                    );
                  })
                }
              >
                <RefreshCw size={16} />
                Gerar sugestão
              </button>
              {user && (
                <button
                  className="action"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await navigator.clipboard.writeText(user);
                      notify("Sugestão copiada.");
                    })
                  }
                >
                  <Copy size={16} />
                  Copiar sugestão
                </button>
              )}
            </div>
            <output
              aria-label="Usuário sugerido"
              className="mt-4 block break-all font-mono text-lg"
            >
              {user}
            </output>
          </>
        ) : (
          <p>Cadastre um servidor para conferir a geração.</p>
        )}
      </section>
    </div>
  );
}
