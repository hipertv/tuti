import { useRef, useState, type FormEvent } from "react";
import { MailCheck, ShieldCheck } from "lucide-react";
import { XuiStrongPasswordField } from "../src/components/XuiStrongPasswordField";

// Ler antes da primeira renderização. O segredo permanece apenas na memória desta aba.
export function readInvite(): string {
  if (!window.location.hash.startsWith("#convite=")) return "";
  const raw = window.location.hash.slice("#convite=".length);
  window.history.replaceState(null, "", window.location.pathname);
  return /^[A-Za-z0-9_-]{43}$/.test(raw) ? raw : "invalid";
}

type Result = { ok?: boolean; confirm?: boolean; expires_at?: number; error?: string };
const known = new Set([
  "Convite indisponível, expirado ou já utilizado.",
  "Código inválido ou expirado.",
  "Envio não confirmado. Solicite um novo convite à administração.",
  "Dados de titular indisponíveis.",
  "Já há uma confirmação em andamento. Use os mesmos dados ou aguarde a expiração.",
  "Confira o nome de usuário.",
  "Use uma senha de 12 a 256 caracteres.",
]);

export function Invite({ invite }: { invite: string }) {
  const [username, setUsername] = useState("");
  const [responsible, setResponsible] = useState("");
  const [password, setPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [expires, setExpires] = useState(0);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  const valid = /^[A-Za-z0-9_-]{43}$/.test(invite);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!valid || lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      const res = await fetch("./api/accept", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Request-ID": crypto.randomUUID() },
        credentials: "omit",
        redirect: "error",
        cache: "no-store",
        referrerPolicy: "no-referrer",
        body: JSON.stringify({
          invite,
          username,
          responsible,
          password,
          ...(expires ? { otp } : {}),
        }),
      });
      const result = (await res.json()) as Result;
      if (!res.ok) {
        setError(
          result.error && known.has(result.error)
            ? result.error
            : res.status === 429
              ? "Limite de tentativas atingido. Aguarde antes de tentar novamente."
              : "Confira os dados, a validade do convite e o código informado.",
        );
      } else if (result.ok === true && expires) {
        setOtp("");
        setPassword("");
        setDone(true);
      } else if (result.confirm === true && result.expires_at && !expires) {
        setExpires(result.expires_at);
      } else {
        throw new Error();
      }
    } catch {
      setError(
        "Resultado sem confirmação. Confira o e-mail e o acesso ao painel antes de repetir.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  return (
    <section className="box mx-auto max-w-lg" aria-labelledby="invite-title">
      <p className="kicker">Titular do painel</p>
      <h1 id="invite-title">
        {!valid
          ? "Convite inválido"
          : done
            ? "Titular confirmado"
            : expires
              ? "Confira seu e-mail"
              : "Aceitar convite"}
      </h1>
      {!valid && (
        <p className="hint" role="alert">
          Abra o link completo da mensagem mais recente.
        </p>
      )}
      {done && (
        <p className="hint" role="status">
          O acesso foi vinculado. Entre com o usuário e a senha que você cadastrou.
        </p>
      )}
      {valid && !done && (
        <form className="mt-5" onSubmit={submit} aria-busy={busy}>
          {!expires ? (
            <>
              <p className="hint">
                Defina seu acesso. Você receberá um código no e-mail cadastrado pela administração.
                O plano e o vencimento serão mantidos.
              </p>
              <label>
                Nome do responsável
                <input
                  autoComplete="name"
                  required
                  maxLength={120}
                  disabled={busy}
                  value={responsible}
                  onChange={(e) => setResponsible(e.target.value)}
                />
              </label>
              <label>
                Usuário
                <input
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  required
                  minLength={3}
                  maxLength={64}
                  pattern={"[A-Za-z0-9_.\\-]{3,64}"}
                  disabled={busy}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  aria-describedby="invite-user"
                />
              </label>
              <p className="hint" id="invite-user">
                Use de 3 a 64 letras sem acentos, números, ponto, hífen ou sublinhado.
              </p>
              <XuiStrongPasswordField
                value={password}
                onChange={setPassword}
                required
                disabled={busy}
                minimum={12}
              />
              <p className="hint">Use de 12 a 256 caracteres. Guarde a senha antes de continuar.</p>
            </>
          ) : (
            <>
              <p className="hint" role="status">
                Enviamos um código para o e-mail do convite. A confirmação vinculará o usuário{" "}
                <strong>{username}</strong> como titular.
              </p>
              <label>
                Código de seis dígitos
                <input
                  autoFocus
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  required
                  disabled={busy}
                  value={otp}
                  onChange={(e) => setOtp(e.target.value)}
                />
              </label>
              <p className="hint">
                Válido até{" "}
                {new Date(expires * 1000).toLocaleString("pt-BR", {
                  timeZone: "America/Sao_Paulo",
                })}{" "}
                no horário de Brasília. Se vencer, abra o convite novamente para solicitar outro
                código.
              </p>
            </>
          )}
          {error && (
            <p role="alert" className="note">
              {error}
            </p>
          )}
          <button type="submit" className="action primary w-full" disabled={busy}>
            {expires ? <ShieldCheck size={18} aria-hidden /> : <MailCheck size={18} aria-hidden />}
            {busy ? "Aguarde…" : expires ? "Confirmar titularidade" : "Receber código por e-mail"}
          </button>
        </form>
      )}
      <button
        type="button"
        disabled={busy}
        className="action mt-4"
        onClick={() => window.location.replace("./")}
      >
        {done ? "Entrar no painel" : "Voltar ao acesso"}
      </button>
    </section>
  );
}
