import { useState, useEffect, useRef, type FormEvent, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  Tv,
  ArrowRight,
  Check,
  Sun,
  Moon,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Server,
  LifeBuoy,
  CreditCard,
} from "lucide-react";
import { XuiStrongPasswordField } from "../src/components/XuiStrongPasswordField";
import "../src/main.css";
import "./portal.css";
import { Invite, readInvite } from "./Invite";
import { Profile, StyleSettings } from "./Profile";
import { Orders } from "./Orders";
import { Workspace } from "./Workspace";
import { watchAccess, type Access } from "./watch-access";
import type { Business, ClientMetrics } from "./business-types";
const invitation = readInvite();

type Company = {
  revision: string;
  logo?: string;
  color?: string;
  name: string;
  brand?: string;
  slug: string;
};
type Plan = {
  id: string;
  name: string;
  description: string;
  amount_cents: number;
  final_cents: number;
  duration_days: number;
  features: string[];
};
type Catalog = {
  plans: Plan[];
  trial_hours: number;
  channel: "smtp" | "whatsapp" | "telegram";
  signup_enabled: boolean;
  tenant: Company | null;
  base_domain: string;
  prefer_subdomains?: boolean;
  order_history?: boolean;
};
type ServerSettings = {
  revision: string;
  primary_dns: string;
  alternate_dns: string;
  timezone: string;
  display_order: number;
  template_language: string;
  trial_template: string;
};
type Me = {
  identity_linked?: boolean;
  provisioning?: { status: string };
  client_metrics?: ClientMetrics | null;
  ai?: { providers: string[]; used: number; limit: number | null };
  username: string;
  company: Company;
  license: Access;
  session_expires: number;
  orders: { status: string; amount_cents: number; plan_name: string; url?: string }[];
  checkout_enabled: boolean;
  posts: { title: string; body: string }[];
  tickets: {
    id: string;
    title: string;
    body: string;
    response?: string;
    status: string;
    messages?: { at: number; body: string; author: string }[];
  }[];
  servers: { id: string; revision: string; name: string; url: string }[];
  server_settings?: Record<string, ServerSettings>;
  csrf: string;
};
const money = (c: number) =>
  Number.isSafeInteger(c)
    ? (c / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })
    : "Valor indisponível";
const date = (v: number | string) => {
  const d = new Date(typeof v === "number" ? 1000 * v : v);
  return Number.isFinite(+d)
    ? d.toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" })
    : "indisponível";
};
const label = (key: string) =>
  (
    ({
      active: "Ativa",
      trial: "Em teste",
      suspended: "Suspensa",
      expired: "Vencida",
      open: "Aberto",
      closed: "Encerrado",
      answered: "Respondido",
      paid: "Pago",
      pending: "Pendente",
      failed: "Falhou",
      cancelled: "Cancelado",
      created: "Criado",
      approved: "Aprovado",
      uncertain: "Aguardando conferência",
      creating: "Em emissão",
      review: "Em revisão",
    }) as Record<string, string>
  )[key] || key;
const channel = { smtp: "e-mail", whatsapp: "WhatsApp", telegram: "Telegram" };
const mounted = location.pathname.startsWith("/gestor-saas/");
function safeUrl(value?: string, internal = false, domain = "") {
  if (!value) return "";
  try {
    const u = new URL(value, location.href);
    const local =
      ["localhost", "127.0.0.1"].includes(u.hostname) || u.hostname.endsWith(".localhost");
    if (
      u.username ||
      u.password ||
      !(u.protocol === "https:" || (internal && local && u.protocol === "http:"))
    )
      return "";
    if (internal && mounted && u.origin !== location.origin) {
      const label = u.hostname.split(".")[0];
      return domain === location.hostname &&
        u.hostname === label + "." + domain &&
        /^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$/.test(label) &&
        u.protocol === location.protocol &&
        u.port === location.port &&
        u.pathname === "/" && !u.search && !u.hash
        ? u.href
        : "";
    }
    if (internal && mounted) {
      if (
        u.origin !== location.origin ||
        !/^\/gestor-saas\/empresa\/[a-z0-9][a-z0-9-]{1,28}[a-z0-9]\/$/.test(u.pathname) ||
        u.search ||
        u.hash
      )
        return "";
      return u.href;
    }
    if (
      internal &&
      u.origin !== location.origin &&
      !(domain && (u.hostname === domain || u.hostname.endsWith("." + domain)))
    )
      return "";
    return u.href;
  } catch {
    return "";
  }
}
class Failure extends Error {
  constructor(
    public status: number,
    public code: string,
    public safeDetail = false,
  ) {
    super(code);
  }
}
async function api<T>(
  action: string,
  data: object = {},
  csrf = "",
  request = crypto.randomUUID() as string,
): Promise<T> {
  let res: Response;
  try {
    res = await fetch("./api/" + action, {
      method: "POST",
      redirect: "error",
      cache: "no-store",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-Request-ID": request,
        ...(csrf ? { "X-CSRF": csrf } : {}),
      },
      body: JSON.stringify(data),
    });
  } catch {
    throw new Failure(0, "unknown");
  }
  const r = await res.json().catch(() => null);
  if (!res.ok || !r || r.error)
    throw new Failure(
      res.status,
      r?.error || "unknown",
      (action.startsWith("business.") || action.startsWith("clients.")) && res.status === 400,
    );
  return r as T;
}
function message(err: unknown) {
  if (!(err instanceof Failure)) return "Não foi possível concluir a operação.";
  if (mounted && err.code === "Subdomínio inválido ou reservado.")
    return "Identificador inválido ou reservado.";
  if (
    [
      "Código inválido ou expirado.",
      "Subdomínio inválido ou reservado.",
      "Confira o nome de usuário.",
      "Confira o contato do canal selecionado.",
      "Reinicie o cadastro.",
      "Endereço indisponível. Reinicie o cadastro e escolha outro.",
      "Use uma senha de 12 a 256 caracteres.",
      "Não foi possível confirmar o envio. Confira o canal configurado.",
      "Licença ou cadastro alterado. Entre novamente.",
    ].includes(err.code)
  )
    return err.code;
  if (err.safeDetail && typeof err.code === "string" && err.code.length <= 260) return err.code;
  const known: Record<string, string> = {
    invalid_otp: "Código incorreto ou vencido.",
    invalid_credentials: "Confira o usuário e a senha.",
    invalid_password: "Confira os requisitos da senha.",
    unavailable: "Serviço indisponível.",
    expired: "A confirmação expirou. Inicie o cadastro novamente.",
  };
  return (
    known[String(err.code).toLowerCase()] ||
    (
      {
        400: "Confira os campos e as regras do cadastro.",
        401: "Acesso não confirmado. Confira suas credenciais ou entre novamente.",
        403: "A operação não está liberada neste painel.",
        409: "Há um cadastro ou uma solicitação em conflito. Atualize antes de repetir.",
        429: "Limite de tentativas atingido. Aguarde para tentar novamente.",
        503: "Serviço indisponível. Consulte o histórico antes de repetir.",
      } as Record<number, string>
    )[err.status] ||
    "Resultado sem confirmação. Atualize a consulta antes de repetir a operação."
  );
}
function Field({
  label,
  name,
  type = "text",
  required = true,
  hint = "",
  auto = "off",
  min = 1,
  max = 160,
  pattern,
}: {
  label: string;
  name: string;
  type?: string;
  required?: boolean;
  hint?: string;
  auto?: string;
  min?: number;
  max?: number;
  pattern?: string;
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        type={type}
        autoComplete={auto}
        required={required}
        minLength={min}
        maxLength={max}
        pattern={pattern}
        spellCheck={false}
      />
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
}
type Address = { available: boolean; slug: string; url: string };
function AddressField({ name, byPath }: { name: string; byPath: boolean }) {
  const [slug, setSlug] = useState("");
  const [preview, setPreview] = useState<Address | null>(null);
  const [status, setStatus] = useState("");
  useEffect(() => {
    setPreview(null);
    setStatus("");
    if (!name.trim() && !slug.trim()) return;
    let active = true;
    const timer = window.setTimeout(() => {
      setStatus("Consultando o cadastro…");
      void api<Address>("address", { name, slug }).then(
        (value) => {
          if (!active) return;
          setStatus("");
          setPreview(value);
        },
        (error) => {
          if (active) setStatus(message(error));
        },
      );
    }, 450);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [name, slug]);
  return (
    <div className="min-w-0">
      <label>
        {byPath ? "Identificador opcional do endereço" : "Subdomínio opcional"}
        <input name="slug" maxLength={30} value={slug} spellCheck={false} autoComplete="off"
          aria-describedby="address-help address-result"
          onChange={(event) => setSlug(event.target.value)} />
        <span className="hint" id="address-help">
          Deixe em branco para gerar pelo nome da empresa ou escolha de 3 a 30 caracteres.
          Use letras sem acento, números e hífens internos. A reserva ocorre na confirmação.
        </span>
      </label>
      <div id="address-result" role="status" className="hint break-words">
        {status}
        {preview && (
          <>
            <p>{preview.available
              ? "Disponível no cadastro nesta consulta"
              : "Endereço ocupado. Alternativa disponível no cadastro"}</p>
            <strong className="break-all">{preview.url}</strong>
            {!preview.available && (
              <div className="mt-2">
                <button type="button" className="action" onClick={() => setSlug(preview.slug)}>
                  Usar sugestão
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
function Plans({
  plans,
  choose,
  text,
  busy,
}: {
  plans: Plan[];
  choose?: (id: string) => void;
  text: string;
  busy: boolean;
}) {
  return plans.length ? (
    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
      {plans.map((p) => (
        <article className="box flex flex-col" key={p.id}>
          <h3>{p.name}</h3>
          <p className="hint">{p.description}</p>
          <div className="mt-3">
            {p.amount_cents > p.final_cents && (
              <del className="mr-2 text-muted-foreground">{money(p.amount_cents)}</del>
            )}
            <strong className="text-2xl">{money(p.final_cents)}</strong>
          </div>
          <p className="hint">por {p.duration_days} dia(s)</p>
          <ul className="mb-6 space-y-2">
            {p.features?.map((f, i) => (
              <li className="flex gap-2" key={i}>
                <Check size={17} className="shrink-0 text-emerald-600" />
                {f}
              </li>
            ))}
          </ul>
          {choose && (
            <button className="action primary mt-auto" disabled={busy} onClick={() => choose(p.id)}>
              {text}
              <ArrowRight size={16} />
            </button>
          )}
        </article>
      ))}
    </div>
  ) : (
    <p className="hint">Nenhum plano disponível nesta consulta.</p>
  );
}
function App() {
  const [dark, setDark] = useState(() => localStorage.getItem("gestor-theme") !== "light");
  const [catalog, setCatalog] = useState<Catalog | null>(null),
    [me, setMe] = useState<Me | null>(null);
  const [mode, setMode] = useState<
    "home" | "signup" | "verify" | "done" | "reset" | "resetConfirm"
  >("home");
  const [business, setBusiness] = useState<Business | null>(null),
    [checked, setChecked] = useState(0);
  const [answer, setAnswer] = useState("");
  const [selected, setSelected] = useState(""),
    [password, setPassword] = useState(""),
    [challenge, setChallenge] = useState("");
  const [link, setLink] = useState(""),
    [notice, setNotice] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const ref = useRef(false),
    noticeEl = useRef<HTMLDivElement>(null),
    keys = useRef(new Map<string, string>());
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("gestor-theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    if (!me || !Number.isFinite(me.license.server_time)) return;
    return watchAccess(
      { ...me.license, session_expires: me.session_expires },
      async () => {
        try {
          return await api<Access & { session_expires: number }>("access");
        } catch (e) {
          if (e instanceof Failure && [401, 403, 404].includes(e.status)) return null;
          throw e;
        }
      },
      () => location.reload(),
    );
  }, [me]);
  useEffect(() => {
    if (error || notice) noticeEl.current?.focus();
  }, [error, notice]);
  const identity = me?.company || catalog?.tenant;
  const brand = identity?.brand || identity?.name || "Gestor XUI";
  const color = identity?.color;
  useEffect(() => {
    const root = document.documentElement.style;
    if (!color || !/^#[0-9a-f]{6}$/i.test(color)) {
      root.removeProperty("--company");
      root.removeProperty("--company-ink");
      return;
    }
    const [r, g, b] = [1, 3, 5]
      .map((i) => parseInt(color.slice(i, i + 2), 16) / 255)
      .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    root.setProperty("--company", color);
    root.setProperty(
      "--company-ink",
      r * 0.2126 + g * 0.7152 + b * 0.0722 > 0.179 ? "#000" : "#fff",
    );
  }, [color]);
  useEffect(() => {
    document.title = brand + " · Portal da empresa";
  }, [brand]);
  useEffect(() => {
    const clear = () => {
      setNotice("");
      setError("");
    };
    window.addEventListener("hashchange", clear);
    return () => window.removeEventListener("hashchange", clear);
  }, []);
  function home() {
    setAnswer("");
    setPassword("");
    setMode("home");
    setChallenge("");
    setLink("");
    setNotice("");
    setError("");
    window.scrollTo(0, 0);
  }
  async function run(fn: () => Promise<void>) {
    if (ref.current) return;
    ref.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (e) {
      if (e instanceof Failure && e.status === 401) {
        setAnswer("");
        setMe(null);
      }
      setError(message(e));
    } finally {
      ref.current = false;
      setBusy(false);
    }
  }
  async function load() {
    const c = await api<Catalog>("catalog");
    setCatalog(c);
    if (c.tenant && !invitation) {
      try {
        const user = await api<Me>("me");
        let data: Business | null = null;
        if (user.license.allowed) {
          try {
            data = await api<Business>("business.read", {}, user.csrf);
          } catch (e) {
            if (e instanceof Failure && e.status === 401) throw e;
          }
        }
        setChecked(Math.floor(Date.now() / 1000));
        setBusiness(data);
        setMe(user);
      } catch (e) {
        setAnswer("");
        setMe(null);
        if (!(e instanceof Failure && (e.status === 401 || e.status === 403))) throw e;
      }
    } else setMe(null);
  }
  useEffect(() => {
    void run(load);
  }, []);
  function submit(fn: (values: Record<string, string>, form: HTMLFormElement) => Promise<void>) {
    return (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      const form = e.currentTarget,
        values = Object.fromEntries(new FormData(form)) as Record<string, string>;
      void run(() => fn(values, form));
    };
  }
  async function write<T>(action: string, data: object = {}) {
    // Preserve a request identifier across uncertain retries without keeping contact data in the map.
    const tagged =
      ["checkout", "ticket", "profile", "server", "server.edit", "server.settings"].includes(action) ||
      action.startsWith("business.") ||
      action.startsWith("clients.");
    const key =
      action +
      (tagged
        ? Array.from(
            new Uint8Array(
              await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(data))),
            ),
          ).join("-")
        : "");
    if (!keys.current.has(key)) keys.current.set(key, crypto.randomUUID());
    const result = await api<T>(action, data, me!.csrf, keys.current.get(key)!);
    keys.current.delete(key);
    return result;
  }
  function enter(url?: string) {
    const target = safeUrl(url, true, catalog?.base_domain?.split(":")[0]);
    if (!target) {
      throw new Failure(0, "unknown");
    }
    setLink(target);
    setMode("done");
    setPassword("");
    setChallenge("");
  }
  const [signupName, setSignupName] = useState("");
  function choose(id: string) {
    home();
    setSignupName("");
    setSelected(id);
    setMode("signup");
  }
  const alert = (
    <div ref={noticeEl} tabIndex={-1}>
      {error && (
        <p className="note" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="note" role="status">
          {notice}
        </p>
      )}
    </div>
  );
  let body: ReactNode;
  if (!catalog)
    body = busy ? (
      <p role="status">Consultando o portal…</p>
    ) : (
      <button className="action" onClick={() => run(load)}>
        Consultar novamente
      </button>
    );
  else if (invitation && catalog.tenant) body = <Invite invite={invitation} />;
  else if (me) {
    const allowed = me.license.allowed;
    const renew = (id: string) =>
      void run(async () => {
        const plan = catalog.plans.find((p) => p.id === id)!;
        if (!confirm("Abrir cobrança de " + money(plan.final_cents) + " para " + plan.name + "?"))
          return;
        const result = await write<{ url: string }>("checkout", { plan_id: id });
        const url = safeUrl(result.url);
        if (!url) throw new Failure(0, "unknown");
        location.assign(url);
      });
    const sync =
      (
        {
          pending: "Pendente",
          synced: "Sincronizado",
          disabled: "Desativado",
          error: "Falha na sincronização",
        } as Record<string, string>
      )[me.provisioning?.status || ""] || "Indisponível";
    const account = (
      <>
        <section className="box">
          <h2>Conta do titular</h2>
          <p className="spread">
            <span>Empresa</span>
            <strong>{me.company.name}</strong>
          </p>
          <p className="spread">
            <span>Usuário</span>
            <strong>{me.username}</strong>
          </p>
          <p className="spread">
            <span>Endereço</span>
            <strong>{location.host + (mounted ? location.pathname : "")}</strong>
          </p>
          <p className="spread">
            <span>Provisionamento no PocketBase</span>
            <strong>{sync}</strong>
          </p>
        </section>{" "}
        <section className="cover">
          <p className="mb-3 flex items-center gap-2 text-amber-300">
            <ShieldCheck size={18} />
            Licença do painel
          </p>
          <h2>{label(me.license.status)}</h2>
          <p>Vencimento em {date(me.license.expires_at)} · horário de Brasília</p>
          <p className="mt-4 max-w-xl text-zinc-300">
            {allowed
              ? "Acesso ao portal liberado. Aqui você acompanha a assinatura e os recursos disponíveis para esta empresa."
              : "O acesso operacional está restrito. Consulte sua assinatura e os pedidos abaixo. Em caso de suspensão, contate a administração."}
          </p>
        </section>
      </>
    );
    const subscription = (
      <>
        {" "}
        <section className="cover">
          <p className="mb-3 flex items-center gap-2 text-amber-300">
            <ShieldCheck size={18} />
            Licença do painel
          </p>
          <h2>{label(me.license.status)}</h2>
          <p>Vencimento em {date(me.license.expires_at)} · horário de Brasília</p>
          <p className="mt-4 max-w-xl text-zinc-300">
            {allowed
              ? "Acesso ao portal liberado. Aqui você acompanha a assinatura e os recursos disponíveis para esta empresa."
              : "O acesso operacional está restrito. Consulte sua assinatura e os pedidos abaixo. Em caso de suspensão, contate a administração."}
          </p>
        </section>
        <section>
          <h2 className="flex items-center gap-2">
            <CreditCard size={19} />
            Assinatura
          </h2>
          {!me.checkout_enabled && (
            <p className="hint">
              Pagamento online indisponível. Para regularizar a licença, procure a administração.
            </p>
          )}
          <Plans
            plans={catalog.plans}
            choose={me.checkout_enabled ? renew : undefined}
            text="Abrir cobrança"
            busy={busy}
          />
        </section>
        {catalog.order_history ? (
          <Orders key={checked} api={api} csrf={me.csrf} money={money} date={date} safeUrl={safeUrl} />
        ) : (
        <section className="box">
          <h2>Pedidos</h2>
          <p className="hint">
            A emissão da cobrança não confirma o pagamento. Atualize a consulta após pagar.
          </p>
          {!me.orders.length && <p>Sem pedidos registrados.</p>}
          {me.orders.map((o, i) => (
            <div key={i} className="line flex flex-wrap items-center justify-between gap-2">
              <strong>{o.plan_name}</strong>
              <span>
                {money(o.amount_cents)} · {label(o.status)}
              </span>
              {safeUrl(o.url) &&
                ["pending", "created", "open"].includes(o.status.toLowerCase()) && (
                  <a className="action" rel="noreferrer" href={safeUrl(o.url)}>
                    Ver cobrança
                  </a>
                )}
            </div>
          ))}
        </section>
        )}
      </>
    );
    const servers = (
      <section className="box">
        <h2 className="flex items-center gap-2">
          <Server size={19} />
          Servidores
        </h2>
        <p className="hint">
          Este cadastro grava a configuração no portal da empresa. A chave fica cifrada. O cadastro
          local não testa a conexão nem altera o XUI.
        </p>
        {me.servers.map((row) => ({ ...row, settings: me.server_settings?.[row.id] })).map((s) => (
          <div className="line" key={s.id + s.revision + (s.settings?.revision ?? "")}>
            <strong>{s.name}</strong>
            <p>{s.url}</p>
            <details>
              <summary>Editar servidor ou trocar chave</summary>
              <form
                onSubmit={submit(async (d, f) => {
                  await write("server.edit", {
                    id: s.id,
                    revision: s.revision,
                    name: d.server_name,
                    url: d.server_url,
                    secret: d.replacement,
                  });
                  f.reset();
                  await load();
                  setNotice("Servidor atualizado na empresa.");
                })}
              >
                <label>
                  Nome atualizado
                  <input name="server_name" defaultValue={s.name} required maxLength={100} />
                </label>
                <label>
                  Endereço HTTPS
                  <input
                    type="url"
                    name="server_url"
                    defaultValue={s.url}
                    required
                    maxLength={500}
                  />
                </label>
                <label>
                  Nova chave de integração
                  <input
                    name="replacement"
                    type="password"
                    autoComplete="new-password"
                    maxLength={2048}
                    placeholder="Deixe vazio para manter a chave atual"
                  />
                </label>
                <p className="hint">
                  Para mudar o endereço, forneça outra chave. Se já houver planos vinculados,
                  cadastre outro servidor.
                </p>
                <button disabled={busy} className="action">
                  Salvar alterações do servidor
                </button>
              </form>
            </details>
            {s.settings && (
              <details>
                <summary>Configurações locais do servidor</summary>
                <p className="hint">
                  DNS, fuso e modelo ficam gravados para integração futura. Apenas a ordem de
                  exibição tem efeito imediato nesta lista. Não testa nem altera o XUI.
                </p>
                <form onSubmit={submit(async (d) => {
                  await write("server.settings", {
                    id: s.id, revision: s.settings!.revision,
                    settings: {
                      primary_dns: d.primary_dns, alternate_dns: d.alternate_dns,
                      timezone: d.timezone, display_order: Number(d.display_order),
                      template_language: d.template_language, trial_template: d.trial_template,
                    },
                  });
                  await load();
                  setNotice("Configurações locais salvas.");
                })}>
                  <label>DNS principal<input name="primary_dns" maxLength={500} defaultValue={s.settings.primary_dns} /></label>
                  <label>DNS alternativos (um por linha)<textarea name="alternate_dns" rows={4} maxLength={8000} defaultValue={s.settings.alternate_dns} /></label>
                  <label>Fuso horário (IANA)<input name="timezone" required maxLength={100} defaultValue={s.settings.timezone} /></label>
                  <label>Ordem de exibição<input name="display_order" type="number" min={0} max={1000000} step={1} required defaultValue={s.settings.display_order} /></label>
                  <label>Idioma do modelo<input name="template_language" required maxLength={30} defaultValue={s.settings.template_language} /></label>
                  <label>Modelo de mensagem de teste (use variáveis, não senhas reais)<textarea name="trial_template" rows={5} maxLength={20000} defaultValue={s.settings.trial_template} /></label>
                  <button className="action" disabled={busy}>Salvar configurações locais</button>
                </form>
              </details>
            )}
          </div>
        ))}
        <form
          onSubmit={submit(async (d, f) => {
            await write("server", d);
            f.reset();
            setNotice("Configuração local registrada.");
            await load();
          })}
        >
          <Field name="name" max={100} label="Nome do servidor" />
          <Field name="url" label="Endereço HTTPS sem credenciais" type="url" max={500} />
          <Field
            name="secret"
            type="password"
            auto="new-password"
            label="Chave de integração"
            max={2048}
          />
          <button disabled={busy} className="action primary">
            Salvar configuração local
          </button>
        </form>
      </section>
    );

    const support = (
      <section className="box">
        <h2 className="flex items-center gap-2">
          <LifeBuoy size={19} />
          Suporte
        </h2>
        <form
          onSubmit={submit(async (d, f) => {
            await write("ticket", d);
            f.reset();
            setNotice("Solicitação registrada.");
            await load();
          })}
        >
          <Field name="title" label="Assunto" />
          <label>
            Mensagem
            <textarea required name="body" rows={4} maxLength={3000} />
          </label>
          <button disabled={busy} className="action primary">
            Abrir chamado
          </button>
        </form>
        {me.tickets.map((t) => (
          <article className="line mt-4" key={t.id}>
            <strong>{t.title}</strong> · {label(t.status)}
            {t.messages?.map((m, j) => (
              <div key={j} className="py-2">
                <small>
                  {m.author === "empresa" ? "Empresa" : "Suporte"} · {date(m.at)}
                </small>
                <p>{m.body}</p>
              </div>
            ))}
            <form
              onSubmit={submit(async (d, f) => {
                await write("ticket", { id: t.id, body: d.reply });
                f.reset();
                await load();
                setNotice("Resposta registrada.");
              })}
            >
              <label>
                Resposta ao chamado
                <textarea name="reply" required rows={3} maxLength={8000} />
              </label>
              <button disabled={busy} className="action">
                {t.status === "closed" ? "Reabrir e responder" : "Responder ao chamado"}
              </button>
            </form>
          </article>
        ))}
      </section>
    );

    const assistant = allowed && me.ai && (me.ai.providers.length > 0 || !!answer) && (
      <section className="box">
        <h2>Assistente de texto</h2>
        <p className="hint">
          Solicitações reservadas no mês · {me.ai.used}
          {me.ai.limit === null ? " · limite não informado" : " de " + me.ai.limit}
        </p>
        {me.ai.providers.length > 0 && (
          <>
            {" "}
            <p className="hint">
              A mensagem será enviada ao provedor selecionado. Evite dados pessoais, credenciais e
              informações privadas. O assistente responde em texto e não executa operações
              comerciais.
            </p>
            <form
              onSubmit={submit(async (d, f) => {
                setAnswer("");
                let result: { answer: string };
                try {
                  result = await write<{ answer: string }>("chat", d);
                } catch {
                  await load();
                  setError(
                    "Resposta sem confirmação. A solicitação pode ter consumido a cota. Confira o consumo antes de iniciar outra mensagem.",
                  );
                  return;
                }
                if (!result.answer) throw new Failure(0, "unknown");
                setAnswer(result.answer);
                f.reset();
                await load();
              })}
            >
              <label>
                Provedor
                <select required name="provider">
                  {me.ai.providers.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Pergunta
                <textarea required name="message" maxLength={4000} rows={4} />
              </label>
              <button
                className="action primary"
                disabled={busy || (me.ai.limit !== null && me.ai.used >= me.ai.limit)}
              >
                Enviar ao provedor
              </button>
            </form>
          </>
        )}
        {answer && (
          <div className="line mt-4" role="status">
            <h3>Resposta do assistente</h3>
            <p>{answer}</p>
          </div>
        )}
      </section>
    );
    const posts = me.posts.length ? (
      <section className="box">
        <h2>Avisos</h2>
        {me.posts.map((p, i) => (
          <article key={i} className="line">
            <h3>{p.title}</h3>
            <p>{p.body}</p>
          </article>
        ))}
      </section>
    ) : (
      <p className="box">Nenhum aviso publicado para a empresa.</p>
    );
    body = (
      <Workspace
        key={me.company.slug + ":" + me.username}
        data={business}
        company={me.company.name}
        username={me.username}
        allowed={allowed}
        metrics={me.client_metrics || null}
        styleSettings={
          <StyleSettings
            company={me.company}
            busy={busy}
            run={run}
            write={write}
            reload={load}
            notify={setNotice}
          />
        }
        account={
          <>
            {account}
            {me.identity_linked && (
              <section className="box">
                <h2>Vínculo com o Gestor</h2>
                <p>Remover o vínculo encerra todas as sessões desta empresa no portal.
                  A conta original do Gestor permanece ativa. Após trocar a senha, remova o vínculo
                  e confirme novamente para voltar a usar esse ingresso.</p>
                <form onSubmit={submit(async (d, form) => {
                  form.reset();
                  await write("identity.unlink", { password: d.password });
                  location.replace(location.pathname);
                })}>
                  <Field name="password" type="password" label="Senha atual do portal"
                    auto="current-password" max={256} />
                  <button className="action" disabled={busy}>Desvincular e sair do portal</button>
                </form>
              </section>
            )}
            <Profile
              company={me.company}
              allowed={allowed}
              busy={busy}
              run={run}
              write={write}
              reload={load}
              notify={setNotice}
              exit={() => {
                keys.current.clear();
                setBusiness(null);
                history.replaceState(null, "", location.pathname);
                setMe(null);
                home();
              }}
            />
          </>
        }
        subscription={subscription}
        servers={servers}
        support={support}
        assistant={assistant}
        posts={posts}
        noticeCount={me.posts.length}
        ticketCount={me.tickets.length}
        checked={checked}
        license={label(me.license.status)}
        expiry={date(me.license.expires_at)}
        busy={busy}
        call={write}
        refresh={async () => {
          await load();
          keys.current.delete("chat");
        }}
        run={run}
        notify={setNotice}
      />
    );
  } else if (mode === "done")
    body = (
      <section className="box mx-auto max-w-lg">
        <h2>Acesse o endereço da empresa</h2>
        <p className="hint">Entre no painel da empresa para iniciar a sessão.</p>
        <p className="hint">{link}</p>
        <a className="action primary" href={link}>
          Ir ao painel <ArrowRight size={17} />
        </a>
      </section>
    );
  else if (mode === "reset")
    body = (
      <section className="box mx-auto max-w-lg">
        <h2>Recuperar senha</h2>
        <form
          onSubmit={submit(async (d) => {
            const r = await api<{ challenge: string }>("reset", d);
            if (!r.challenge) throw new Failure(0, "unknown");
            setChallenge(r.challenge);
            setMode("resetConfirm");
          })}
        >
          <Field name="username" label="Usuário" auto="username" max={64} />
          <button className="action primary" disabled={busy}>
            Solicitar recuperação
          </button>
        </form>
      </section>
    );
  else if (mode === "resetConfirm")
    body = (
      <section className="box mx-auto max-w-lg">
        <h2>Definir nova senha</h2>
        <p className="hint">
          Se a conta existir, você poderá receber um código no canal cadastrado. O código vale por
          15 minutos. A troca encerra as sessões da conta.
        </p>
        <form
          onSubmit={submit(async ({ otp }) => {
            const r = await api<{ ok: boolean }>("reset_confirm", { challenge, otp, password });
            if (!r.ok) throw new Failure(0, "unknown");
            home();
            setNotice("Senha alterada. Entre novamente.");
          })}
        >
          <Field
            name="otp"
            label="Código de seis dígitos"
            auto="one-time-code"
            min={6}
            max={6}
            pattern="[0-9]{6}"
          />
          <XuiStrongPasswordField
            required
            minimum={12}
            label="Nova senha (12 a 256 caracteres)"
            value={password}
            onChange={setPassword}
            disabled={busy}
          />
          <button className="action primary" disabled={busy}>
            Alterar senha
          </button>
        </form>
      </section>
    );
  else if (mode === "verify")
    body = (
      <section className="box mx-auto max-w-lg">
        <h2>Confirmar cadastro</h2>
        <p className="hint">Digite o código recebido por {channel[catalog.channel]}.</p>
        <form
          onSubmit={submit(async ({ otp }) => {
            const r = await api<{ url: string; notified: boolean }>("verify", { challenge, otp });
            enter(r.url);
            setNotice(
              r.notified
                ? "Cadastro confirmado."
                : "Cadastro confirmado. O aviso adicional não foi confirmado.",
            );
          })}
        >
          <Field
            label="Código de verificação"
            name="otp"
            auto="one-time-code"
            min={6}
            max={6}
            pattern="[0-9]{6}"
            hint="Seis dígitos. Validade de 15 minutos."
          />
          <button className="action primary" disabled={busy}>
            Confirmar código
          </button>
        </form>
      </section>
    );
  else if (mode === "signup")
    body = (
      <section className="box mx-auto max-w-2xl">
        <h2>Criar painel da empresa</h2>
        <p className="hint">
          Teste por {catalog.trial_hours} hora(s). A confirmação será enviada por{" "}
          {channel[catalog.channel]}.
        </p>
        <form
          onSubmit={submit(async (d) => {
            const r = await api<{ challenge: string }>("signup", {
              ...d,
              password,
              contact: d.contact || "",
              plan_id: selected,
            });
            if (!r.challenge) throw new Failure(0, "unknown");
            setChallenge(r.challenge);
            setPassword("");
            setMode("verify");
          })}
        >
          <label>
            Plano
            <select value={selected} onChange={(e) => setSelected(e.target.value)} required>
              {catalog.plans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} · {money(p.final_cents)} por {p.duration_days} dia(s)
                </option>
              ))}
            </select>
          </label>
          <div className="grid gap-4 sm:grid-cols-2">
            <label>
              Empresa
              <input name="name" maxLength={120} required autoComplete="organization"
                value={signupName} onChange={(event) => setSignupName(event.target.value)} />
            </label>
            <Field label="Responsável" name="responsible" max={120} auto="name" />
            <Field label="E-mail" type="email" name="email" auto="email" max={254} />
            {catalog.channel !== "smtp" && (
              <Field
                name="contact"
                label={
                  catalog.channel === "telegram"
                    ? "Identificador do chat no Telegram"
                    : "WhatsApp com DDI e DDD"
                }
              />
            )}
            <Field
              label="Usuário"
              name="username"
              auto="username"
              min={3}
              max={64}
              hint="Use letras sem acento, números, ponto, hífen ou sublinhado."
            />
          </div>
          <AddressField name={signupName} byPath={mounted && !catalog.prefer_subdomains} />
          <XuiStrongPasswordField
            required
            minimum={12}
            label="Senha de acesso (12 a 256 caracteres)"
            value={password}
            onChange={setPassword}
            disabled={busy}
          />
          <button className="action primary" disabled={busy}>
            Solicitar código de confirmação
          </button>
        </form>
      </section>
    );
  else
    body = (
      <div className="space-y-9">
        <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          <section className="cover flex min-h-56 flex-col justify-center">
            <p className="mb-6 text-xs font-semibold uppercase tracking-widest text-amber-300">
              {catalog.tenant ? "Portal da empresa" : "Assinaturas"}
            </p>
            <h1 className="max-w-md">{catalog.tenant ? brand : "Um painel para a sua empresa"}</h1>
            <p className="mt-4 max-w-sm text-base leading-relaxed text-zinc-300">
              {catalog.tenant
                ? "Consulte sua licença, acompanhe pedidos e acesse o suporte do painel."
                : catalog.signup_enabled
                  ? "Escolha um plano e confirme seu cadastro para testar o portal por " +
                    catalog.trial_hours +
                    " hora(s)."
                  : "Consulte os planos e acesse um painel já cadastrado."}
            </p>
          </section>
          <section className="box">
            <h2>Entrar no painel</h2>
            <form
              onSubmit={submit(async (d, f) => {
                const r = await api<{ ok?: boolean; url?: string }>("login", d);
                f.reset();
                if (r.url) enter(r.url);
                else if (r.ok) await load();
                else throw new Failure(0, "unknown");
              })}
            >
              <Field name="username" label="Usuário" auto="username" />
              <Field
                name="password"
                label="Senha"
                type="password"
                auto="current-password"
                max={256}
              />
              <button disabled={busy} className="action primary w-full">
                Entrar
                <ArrowRight size={17} />
              </button>
            </form>
            {catalog.tenant && (
              <button
                className="mt-4 underline"
                disabled={busy}
                onClick={() => {
                  home();
                  setMode("reset");
                }}
              >
                Esqueci minha senha
              </button>
            )}
          </section>
        </div>
        {!catalog.tenant && (
          <section>
            <h2>Planos disponíveis</h2>
            {!catalog.signup_enabled && <p className="hint">Novos cadastros indisponíveis.</p>}
            <Plans
              plans={catalog.plans}
              choose={catalog.signup_enabled ? choose : undefined}
              text="Escolher plano"
              busy={busy}
            />
          </section>
        )}
      </div>
    );
  return (
    <main className={me ? "portal authenticated" : "portal"}>
      <header>
        <div className="flex min-w-0 items-center gap-3">
          {identity?.logo ? (
            <img
              className="h-10 w-14 shrink-0 object-contain"
              src={"./marca/" + identity.logo}
              alt="Logotipo da empresa"
            />
          ) : (
            <span className="mark">
              <Tv />
            </span>
          )}
          <strong className="truncate text-lg">{brand}</strong>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <button
            className="action"
            aria-label={dark ? "Usar tema claro" : "Usar tema escuro"}
            onClick={() => setDark(!dark)}
          >
            {dark ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          {me ? (
            <button
              className="action"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await write("logout");
                  keys.current.clear();
                  setBusiness(null);
                  history.replaceState(null, "", location.pathname);
                  setMe(null);
                  home();
                })
              }
            >
              <LogOut size={16} />
              Sair
            </button>
          ) : (
            mode !== "home" && (
              <button className="action" disabled={busy} onClick={home}>
                Voltar
              </button>
            )
          )}
        </div>
      </header>
      {alert}
      <div aria-busy={busy}>{body}</div>
    </main>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
