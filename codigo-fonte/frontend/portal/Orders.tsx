import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";

const names = {
  creating: "Em emissão",
  uncertain: "Aguardando conferência",
  pending: "Pendente",
  paid: "Pago",
  review: "Em revisão",
};
type Order = {
  id: string;
  created_at: number;
  paid_at: number | null;
  plan_name: string;
  days: number;
  amount_cents: number;
  status: keyof typeof names;
  mode: string;
  url: string;
};
type Result = { orders: Order[]; page: number; size: number; total: number; review: boolean };
type Props = {
  api: <T>(action: string, data: object, csrf: string) => Promise<T>;
  csrf: string;
  money: (v: number) => string;
  date: (v: number) => string;
  safeUrl: (url: string) => string;
};
export function Orders({ api, csrf, money, date, safeUrl }: Props) {
  const [query, set] = useState({ page: 1, status: "" });
  const [data, result] = useState<Result | null>(null);
  const [error, failed] = useState(false);
  useEffect(() => {
    let current = true;
    result(null);
    failed(false);
    api<Result>("orders", query, csrf).then(
      (v) => {
        if (current) result(v);
      },
      () => {
        if (current) failed(true);
      },
    );
    return () => {
      current = false;
    };
  }, [api, csrf, query]);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.size)) : 1;
  const loading = !data && !error;
  return (
    <section className="box" aria-label="Histórico de pedidos">
      <h2>Pedidos</h2>
      <p className="hint">
        Horários de Brasília. A emissão da cobrança não confirma o pagamento. A atualização consulta
        os registros da empresa.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <label>
          Situação do pedido
          <select value={query.status} onChange={(e) => set({ page: 1, status: e.target.value })}>
            <option value="">Todas</option>
            {Object.entries(names).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="action"
          disabled={loading}
          onClick={() => set({ ...query })}
        >
          <RefreshCw size={16} />
          Atualizar pedidos
        </button>
      </div>
      {error && (
        <p role="alert">
          Não foi possível consultar os pedidos. Atualize a página e confira seu acesso.
        </p>
      )}
      {loading && <p role="status">Consultando pedidos…</p>}
      {data && (
        <>
          {data.review && (
            <p className="note">
              Há um pedido em revisão. Procure a administração antes de realizar outro pagamento.
            </p>
          )}
          <p role="status">
            {data.total === 0
              ? query.status
                ? "Nenhum pedido nesta situação."
                : "Sem pedidos registrados."
              : data.total +
                " " +
                (data.total === 1 ? "pedido" : "pedidos") +
                " · Página " +
                data.page +
                " de " +
                pages}
          </p>
          {data.orders.map((o) => (
            <article key={o.id} className="line flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0 break-words">
                <strong>
                  {o.plan_name} · {money(o.amount_cents)}
                </strong>
                <p>
                  {names[o.status]} · {o.days} {o.days === 1 ? "dia" : "dias"} ·{" "}
                  {o.mode === "live" ? "Produção" : "Homologação"}
                </p>
                <p className="hint">
                  Criado em {date(o.created_at)}
                  {o.paid_at !== null && " · Confirmação registrada em " + date(o.paid_at)}
                </p>
                <small className="break-all">Pedido {o.id}</small>
              </div>
              {o.status === "pending" && safeUrl(o.url) && (
                <a className="action" rel="noreferrer" href={safeUrl(o.url)}>
                  Ver cobrança
                </a>
              )}
            </article>
          ))}
          {pages > 1 && (
            <nav className="flex flex-wrap gap-2" aria-label="Páginas de pedidos">
              <button
                className="action"
                disabled={data.page <= 1}
                onClick={() => set({ ...query, page: data.page - 1 })}
              >
                <ChevronLeft size={15} />
                Pedidos anteriores
              </button>
              <button
                className="action"
                disabled={data.page >= pages}
                onClick={() => set({ ...query, page: data.page + 1 })}
              >
                Próximos pedidos
                <ChevronRight size={15} />
              </button>
            </nav>
          )}
        </>
      )}
    </section>
  );
}
