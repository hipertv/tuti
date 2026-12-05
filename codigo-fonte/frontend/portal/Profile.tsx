import { useState, useRef } from "react";
import { XuiStrongPasswordField } from "../src/components/XuiStrongPasswordField";
type Props = {
  company: { name: string; brand?: string; color?: string; logo?: string; revision: string };
  allowed: boolean;
  busy: boolean;
  run: (f: () => Promise<void>) => void;
  write: (k: string, d: object) => Promise<unknown>;
  reload: () => Promise<void>;
  exit: () => void;
  notify: (s: string) => void;
};
export function StyleSettings({
  company,
  busy,
  run,
  write,
  reload,
  notify,
}: Omit<Props, "exit" | "allowed">) {
  return <BrandEditor key={company.revision} {...{ company, busy, run, write, reload, notify }} />;
}
function BrandEditor({
  company,
  busy,
  run,
  write,
  reload,
  notify,
}: Omit<Props, "exit" | "allowed">) {
  const [brand, setBrand] = useState(company.brand || ""),
    [color, setColor] = useState(company.color || "#047857");
  const [logo, setLogo] = useState(""),
    [remove, setRemove] = useState(false),
    [problem, issue] = useState(""),
    [loading, reading] = useState(false);
  const file = useRef<HTMLInputElement>(null),
    seq = useRef(0);
  const picture = remove ? "" : logo || (company.logo ? "./marca/" + company.logo : "");
  function reset() {
    seq.current++;
    reading(false);
    issue("");
    setBrand(company.brand || "");
    setColor(company.color || "#047857");
    setLogo("");
    setRemove(false);
    if (file.current) file.current.value = "";
  }
  async function select(f?: File) {
    const id = ++seq.current;
    setLogo("");
    setRemove(false);
    issue("");
    reading(!!f);
    if (!f) return;
    try {
      if (!["image/png", "image/jpeg"].includes(f.type) || !f.size || f.size > 1048576)
        throw Error();
      const bytes = new Uint8Array(await f.arrayBuffer());
      let raw = "";
      for (let i = 0; i < bytes.length; i += 16384)
        raw += String.fromCharCode(...bytes.subarray(i, i + 16384));
      const src = "data:" + f.type + ";base64," + btoa(raw);
      const img = new Image();
      img.src = src;
      await img.decode();
      if (!img.width || !img.height || img.width > 2048 || img.height > 2048) throw Error();
      if (id === seq.current) setLogo(src);
    } catch {
      if (id === seq.current) {
        if (file.current) file.current.value = "";
        issue("Use uma imagem PNG ou JPEG válida de até 1 MiB e 2048 pixels por lado.");
      }
    } finally {
      if (id === seq.current) reading(false);
    }
  }
  return (
    <section className="box">
      <h2>Identidade do painel</h2>
      <p className="hint">
        A marca aparece na entrada pública da empresa e no cabeçalho do portal. Escolha uma imagem
        autorizada para publicação.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (loading || problem) return;
          run(async () => {
            await write("profile", {
              brand,
              color,
              revision: company.revision,
              logo: logo.split(",")[1] || "",
              remove,
            });
            await reload();
            if (file.current) file.current.value = "";
            setLogo("");
            setRemove(false);
            notify("Identidade atualizada.");
          });
        }}
      >
        <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
          <label>
            Nome da marca
            <input
              name="brand"
              maxLength={120}
              value={brand}
              onChange={(e) => setBrand(e.target.value)}
              placeholder="Usar nome da empresa"
            />
          </label>
          <label>
            Cor da marca
            <input
              name="color"
              type="color"
              value={color}
              onChange={(e) => setColor(e.target.value)}
            />
          </label>
          <label className="sm:col-span-2">
            Logotipo público
            <input
              ref={file}
              name="file"
              type="file"
              accept="image/png,image/jpeg"
              onChange={(e) => void select(e.target.files?.[0])}
            />
          </label>
          {company.logo && (
            <label className="cl-switch">
              <input
                type="checkbox"
                role="switch"
                name="remove"
                checked={remove}
                onChange={(e) => {
                  seq.current++;
                  reading(false);
                  issue("");
                  setRemove(e.target.checked);
                  setLogo("");
                  if (file.current) file.current.value = "";
                }}
              />
              Remover logotipo
            </label>
          )}
        </fieldset>
        <p className="hint">
          PNG ou JPEG estático de até 1 MiB e 2048 pixels por lado. O servidor reduz a imagem ao
          salvar. A prévia fica neste dispositivo até a confirmação.
        </p>
        <div className="grid gap-3 sm:grid-cols-2" aria-label="Prévia da marca">
          {["Claro", "Escuro"].map((theme, i) => (
            <div
              key={theme}
              className={
                "min-w-0 rounded-xl border p-4 " +
                (i ? "bg-zinc-950 text-white" : "bg-white text-zinc-950")
              }
            >
              <small>{theme}</small>
              <div className="my-3 flex min-w-0 items-center gap-2">
                {picture ? (
                  <img className="h-10 w-14 object-contain" alt="" src={picture} />
                ) : (
                  <svg width="36" height="36" aria-hidden="true">
                    <rect width="36" height="36" rx="10" fill={color} />
                  </svg>
                )}
                <strong className="truncate">{brand.trim() || company.name}</strong>
              </div>
              <svg width="100%" height="6" aria-hidden="true">
                <rect width="100%" height="6" rx="3" fill={color} />
              </svg>
              <small>{color.toUpperCase()}</small>
            </div>
          ))}
        </div>
        {loading && <p role="status">Lendo imagem…</p>}
        {problem && <p role="alert">{problem}</p>}
        <div className="flex flex-wrap gap-2">
          <button disabled={busy || loading || !!problem} className="action primary">
            Salvar identidade
          </button>
          <button type="button" disabled={busy} className="action" onClick={reset}>
            Desfazer edição
          </button>
        </div>
      </form>
    </section>
  );
}
export function Profile({ company, allowed, busy, run, write, reload, exit, notify }: Props) {
  const [password, setPassword] = useState("");
  return (
    <>
      {allowed && <StyleSettings {...{ company, busy, run, write, reload, notify }} />}
      <section className="box">
        <h2>Segurança da conta</h2>
        <p className="hint">
          A troca de senha encerra todas as sessões do titular. Use de 12 a 256 caracteres.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const d = new FormData(e.currentTarget);
            run(async () => {
              await write("password", {
                current: d.get("current"),
                password,
                confirmation: d.get("confirmation"),
              });
              setPassword("");
              exit();
              notify("Senha alterada. Entre novamente.");
            });
          }}
        >
          <label>
            Senha atual
            <input
              name="current"
              autoComplete="current-password"
              type="password"
              maxLength={256}
              required
            />
          </label>
          <XuiStrongPasswordField
            label="Nova senha do titular"
            required
            minimum={12}
            value={password}
            onChange={setPassword}
          />
          <label>
            Confirme a nova senha
            <input
              name="confirmation"
              autoComplete="new-password"
              type="password"
              minLength={12}
              maxLength={256}
              required
            />
          </label>
          <button disabled={busy} className="action">
            Alterar senha e encerrar sessões
          </button>
        </form>
      </section>
    </>
  );
}
