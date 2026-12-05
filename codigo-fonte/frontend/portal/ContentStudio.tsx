import { useRef, useState, type FormEvent } from "react";
import { Download, Image as ImageIcon, Search } from "lucide-react";
import { XuiCommercialSwitch } from "../src/components/XuiCommercialSwitch";
import { day, stamp, type BusinessProps } from "./business-types";
import "./ContentStudio.css";

const labels = {
  jogos: "Jogos do dia",
  placar: "Placares",
  tabela: "Classificação",
  ufc: "UFC",
  filmes_series: "Filmes e séries",
};
type Kind = keyof typeof labels;
type Source = {
  items: { title: string; detail?: string }[];
  subtitle: string;
  fetched_at: number;
  cached: boolean;
  truncated: boolean;
};

async function encodeLogo(file?: File) {
  if (!file) return "";
  if (!["image/jpeg", "image/png"].includes(file.type) || file.size > 1048576)
    throw new Error("Selecione um logotipo PNG ou JPEG de até 1 MiB.");
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Não foi possível ler o logotipo."));
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
}

export function ContentStudio({ call, busy, run, notify }: BusinessProps) {
  const [kind, setKind] = useState<Kind>("jogos");
  const [title, setTitle] = useState<string>(labels.jogos);
  const [subtitle, setSubtitle] = useState("");
  const [lines, setLines] = useState("");
  const [league, setLeague] = useState("");
  const [matchDay, setDay] = useState(() => day(Date.now() / 1000));
  const [palette, setPalette] = useState("verde");
  const [consent, setConsent] = useState(false);
  const [origin, setOrigin] = useState("");
  const [images, setImages] = useState<string[]>([]);
  const logo = useRef<HTMLInputElement>(null);
  const revision = useRef(0);
  const sports = kind === "jogos" || kind === "placar" || kind === "tabela";
  const count = lines.split(/\r?\n/).filter(s => s.trim()).length;
  function invalidate() {
    revision.current++;
    setImages([]);
    setConsent(false);
  }
  function switchKind(next: Kind) {
    invalidate();
    if (title === labels[kind]) setTitle(labels[next]);
    setKind(next);
    setOrigin("");
  }
  function lookup(event: FormEvent) {
    event.preventDefault();
    if (busy || !sports) return;
    if ((lines.trim() || subtitle.trim()) &&
        !window.confirm("Substituir os itens e o subtítulo pelos dados da consulta?")) return;
    const ticket = revision.current;
    run(async () => {
      const result = await call<Source>("content.fetch", {
        kind, league: Number(league), ...(kind === "tabela" ? {} : { day: matchDay }),
      });
      if (revision.current !== ticket) return;
      invalidate();
      setLines(result.items.map(item => item.title + (item.detail ? " | " + item.detail : "")).join("\n"));
      setSubtitle(result.subtitle);
      setOrigin("Última importação em " + stamp(result.fetched_at) + " (Brasília)" +
        (result.cached ? " · Consulta em cache" : "") +
        (result.truncated ? " · Lista parcial" : "") + ". Confira os itens antes de gerar.");
    });
  }
  function render(event: FormEvent) {
    event.preventDefault();
    if (busy || !consent || count < 1 || count > 40) return;
    const ticket = revision.current;
    const file = logo.current?.files?.[0];
    run(async () => {
      const encoded = await encodeLogo(file);
      if (revision.current !== ticket) return;
      const result = await call<{ images: string[] }>("content.render", {
        kind, title, subtitle, lines, palette, logo: encoded, authorized: true,
      });
      if (revision.current !== ticket) return;
      if (!Array.isArray(result.images) || result.images.length !== Math.ceil(count / 8))
        throw new Error("A quantidade de imagens recebidas diverge dos itens. Confira a edição.");
      setImages(result.images);
      notify("Prévia gerada. Baixe as páginas antes de sair. Nenhuma publicação foi enviada.");
    });
  }
  return <div className="content-studio">
    <section className="box">
      <h2>Fonte do conteúdo</h2>
      <label>Categoria da arte
        <select name="kind" disabled={busy} value={kind} onChange={e => switchKind(e.target.value as Kind)}>
          {Object.entries(labels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select>
      </label>
      {sports ? <details>
        <summary>Importar da API-Football</summary>
        <p className="hint">A consulta pode consumir a cota da empresa. Use uma liga autorizada na integração. A temporada e o fuso vêm da configuração administrativa.</p>
        <form onSubmit={lookup}>
          <div className="studio-fields">
            <label>ID da liga
              <input name="league" type="number" min={1} required disabled={busy} value={league} onChange={e => setLeague(e.target.value)}/>
            </label>
            {kind !== "tabela" && <label>Data na liga
              <input name="day" type="date" required disabled={busy} value={matchDay} onChange={e => setDay(e.target.value)}/>
            </label>}
          </div>
          <button type="submit" className="action" disabled={busy}><Search size={17}/>Consultar API-Football</button>
        </form>
      </details> : <p className="hint">Preencha os itens manualmente com dados confirmados de uma fonte autorizada.</p>}
      {origin && <p className="note" role="status">{origin}</p>}
    </section>
    <div className="studio-grid">
      <section className="box">
        <h2>Editar banner</h2>
        <form onSubmit={render}>
          <label>Título da arte
            <input name="title" required maxLength={44} disabled={busy} value={title} onChange={e=>{invalidate();setTitle(e.target.value)}}/>
          </label>
          <label>Subtítulo opcional
            <input name="subtitle" maxLength={100} disabled={busy} value={subtitle} onChange={e=>{invalidate();setSubtitle(e.target.value)}}/>
          </label>
          <label>Itens do banner
            <textarea name="lines" rows={8} maxLength={12000} required disabled={busy} value={lines} onChange={e=>{invalidate();setLines(e.target.value)}}/>
          </label>
          <p className="hint">Digite um item por linha. Use | para separar o título dos detalhes. Cada imagem comporta até oito itens.</p>
          <p role="status">{count} de 40 itens · {Math.ceil(count / 8)} página(s){count > 40 && " · Reduza a lista antes de gerar."}</p>
          <label>Paleta
            <select name="palette" disabled={busy} value={palette} onChange={e=>{invalidate();setPalette(e.target.value)}}>
              <option value="verde">Verde e grafite</option>
              <option value="azul">Azul e gelo</option>
              <option value="vinho">Vinho e creme</option>
            </select>
          </label>
          <label>Logotipo opcional
            <input name="logo" ref={logo} type="file" accept="image/png,image/jpeg" disabled={busy} onChange={invalidate}/>
          </label>
          <p className="hint">PNG ou JPEG de até 1 MiB e 2048 pixels por lado.</p>
          <XuiCommercialSwitch label="Tenho autorização para usar estes textos e imagens" checked={consent} disabled={busy}
            onChange={yes=>{setConsent(yes);if(!yes){revision.current++;setImages([])}}}/>
          <button type="submit" className="action primary" disabled={busy || !consent || !title.trim() || !count || count>40}>
            <ImageIcon size={17}/>Gerar prévia em PNG
          </button>
        </form>
      </section>
      <section className="box">
        <h2>Prévia e download</h2>
        <p className="hint">Formato vertical de 1080 × 1350 pixels. A edição fica nesta tela. Salve cada imagem antes de mudar de página.</p>
        {images.length===0 && <p className="studio-empty">Preencha os itens, confirme a autorização e gere a prévia para baixar.</p>}
        {images.map((image,i)=>{
          const src="data:image/png;base64,"+image;
          return <figure key={i}>
            <img src={src} alt={title+", página "+(i+1)} width={1080} height={1350}/>
            <figcaption><a className="action" href={src} download={kind+"-"+(i+1)+".png"}>
              <Download size={17}/>Baixar PNG {i+1} de {images.length}
            </a></figcaption>
          </figure>
        })}
      </section>
    </div>
  </div>;
}
