// A API decide cada operação. Este acompanhamento retira telas antigas mesmo
// quando a pessoa deixou o painel aberto sem enviar outro formulário.
export type Access = {
  allowed: boolean;
  renewal_allowed: boolean;
  status: string;
  maintenance: boolean;
  generation: number;
  expires_at: number;
  server_time: number;
};
type State = Access & { session_expires: number };

export function remaining(s: State) {
  const end = s.allowed ? Math.min(s.session_expires, s.expires_at) : s.session_expires;
  return Math.max(0, end - s.server_time) * 1000;
}

export function changed(a: State, b: State | null) {
  return (
    !b ||
    a.generation !== b.generation ||
    a.allowed !== b.allowed ||
    a.renewal_allowed !== b.renewal_allowed ||
    a.status !== b.status ||
    a.maintenance !== b.maintenance ||
    a.expires_at !== b.expires_at ||
    a.session_expires !== b.session_expires
  );
}

export function watchAccess(
  initial: State,
  read: () => Promise<State | null>,
  reload: () => void,
) {
  let closed = false;
  let checking = false;
  const refresh = () => {
    if (closed) return;
    closed = true;
    reload();
  };
  // A sessão do portal dura uma hora. Usamos o relógio do servidor e um
  // temporizador independente da rede, inclusive se uma consulta ficar pendente.
  const deadline = window.setTimeout(refresh, remaining(initial));
  const check = async () => {
    if (closed || checking || document.hidden) return;
    checking = true;
    try {
      if (changed(initial, await read())) refresh();
    } catch {
      // Falha transitória de conexão. O prazo local permanece programado.
    } finally {
      checking = false;
    }
  };
  const timer = window.setInterval(check, 45000);
  window.addEventListener("pageshow", check);
  document.addEventListener("visibilitychange", check);
  return () => {
    closed = true;
    clearTimeout(deadline);
    clearInterval(timer);
    window.removeEventListener("pageshow", check);
    document.removeEventListener("visibilitychange", check);
  };
}
