import { useEffect, useRef, useState } from "react";
import pb from "@/lib/pocketbase/client";
import { Server, Plus, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { XuiCommercialNumber } from "./XuiCommercialNumber";
import { XuiCommercialSwitch } from "./XuiCommercialSwitch";
import {
  listXuiPanels,
  preflightXuiConnection,
  registerCompleteXuiPanel,
  testXuiConnection,
  type CompleteXuiRegistration,
  type XuiPanel,
} from "@/services/xui";

const empty: CompleteXuiRegistration = {
  name: "",
  endpoint: "",
  apiKey: "",
  groupId: "",
  accessType: "reseller",
  apiVersion: "1",
  useProxy: false,
  displayOrder: 0,
  visibility: "inactive",
  timezone: "America/Sao_Paulo",
  primaryDns: "",
  randomDns: "",
  defaultPassword: "",
  trialTemplate: "",
  templateLanguage: "pt-BR",
  billMembershipClients: false,
  connectionsToDiscount: 0,
  singleReseller: false,
  singleResellerId: "",
  allowRestreamer: false,
  allowBulkMigration: false,
  allowMultiServer: false,
  maxClientConnections: 0,
  maxServerClients: 0,
};
const input = "mt-1 block w-full min-w-0 rounded-lg border bg-background px-3 py-2 text-sm";
type Group = { id: string; name: string };
type EditablePanel = { id: string; name: string; revision: string; configuration: {
  revision: string; primaryDns: string; randomDns: string[]; timezone: string;
  displayOrder: number; maxClientConnections: number; maxServerClients: number;
  templateLanguage: string; trialTemplate: string;
} | null };
const tenantPath = "/backend/v1/xui/tenant/panels";


export default function XuiPanels() {
  const [rows, setRows] = useState<XuiPanel[] | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(true);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [form, setForm] = useState({ ...empty });
  const [groups, setGroups] = useState<Group[]>([]);
  const [integers, setIntegers] = useState<Record<string, string>>({});
  const lock = useRef(false);
  const [editable, setEditable] = useState<EditablePanel[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  async function loadEditable() {
    setEditable([]);
    try {
      const reply = await pb.send<{ success: boolean; data: EditablePanel[] }>(tenantPath, { method: "GET", requestKey: null });
      if (reply.success && Array.isArray(reply.data)) setEditable(reply.data);
    } catch { /* Optional authorization: no edit without a confirmed grant. */ }
  }
  async function saveEdit(panel: EditablePanel, action: "rename" | "settings" | "profile", formData: FormData) {
    const str = (key: string) => String(formData.get(key) ?? "");
    const num = (key: string, max: number) => {
      const value = str(key);
      if (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)) || Number(value) > max) throw new Error("INVALID_CONFIGURATION");
      return Number(value);
    };
    const c = panel.configuration;
    let body: Record<string, unknown>;
    if (action === "rename") body = { panelId: panel.id, revision: panel.revision, name: str("name") };
    else {
      if (!c) throw new Error("CONFIGURATION_NOT_FOUND");
      body = action === "settings" ? { panelId: panel.id, revision: c.revision, primaryDns: str("primaryDns"), randomDns: str("randomDns"), timezone: str("timezone"), displayOrder: num("displayOrder", 1000000) } : { panelId: panel.id, revision: c.revision, maxClientConnections: num("maxClientConnections", 1000000), maxServerClients: num("maxServerClients", 100000000), templateLanguage: str("templateLanguage"), trialTemplate: str("trialTemplate") };
    }
    // Never retry a write automatically, and discard stale authorizations.
    setEditable([]);
    try {
      const reply = await pb.send<{ success: boolean }>(`${tenantPath}/${action}`, { method: "POST", body, requestKey: null });
      if (!reply.success) throw new Error("SAVE_FAILED");
      setNotice("Alteração local confirmada.");
    } finally {
      await load();
    }
  }

  const field = (name: keyof CompleteXuiRegistration, value: string | boolean) => {
    const invalidate = name === "apiKey" || name === "endpoint";
    setForm((prev) => ({ ...prev, [name]: value, ...(invalidate ? { groupId: "" } : {}) }));
    if (invalidate) setGroups([]);
    setNotice("");
    setError("");
  };
  function clear() {
    setOpen(false);
    setGroups([]);
    setForm({ ...empty });
    setIntegers({});
  }
  async function run(work: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await work();
    } catch {
      setError(
        "Operação sem confirmação. Consulte a lista e verifique as permissões antes de tentar novamente.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function load() {
    setRows(null);
    setEditable([]);
    setRows(await listXuiPanels());
    await loadEditable();
  }
  useEffect(() => {
    void run(load);
  }, []);
  function validConnection() {
    if (
      !window.isSecureContext ||
      !/^https:\/\/(?:\[[0-9a-f:]+\]|[a-z0-9.-]+)(?::\d{1,5})?\/[a-z0-9_-]{1,255}\/?$/i.test(
        form.endpoint,
      ) ||
      !form.apiKey.trim()
    ) {
      setError("Use conexão segura, endereço HTTPS com o código de acesso e uma chave válida.");
      return false;
    }
    return true;
  }
  async function check() {
    setGroups([]);
    field("groupId", "");
    if (!validConnection()) return;
    if (!window.confirm("Consultar os grupos do servidor autorizado sem cadastrar o painel?"))
      return;
    const r = await preflightXuiConnection(form.endpoint, form.apiKey, false);
    if (
      !(
        r.success &&
        r.code === "XUI_HANDSHAKE_OK" &&
        r.connectionVerified &&
        r.encryptedTransport &&
        r.protocol === "https" &&
        r.groups?.length &&
        r.groups.length === r.groupsCount
      )
    ) {
      setError(
        "O servidor não confirmou a conexão HTTPS e os grupos. Nenhum cadastro foi solicitado.",
      );
      return;
    }
    setGroups(r.groups);
    setNotice("Conexão verificada. Selecione um grupo antes de salvar.");
  }
  async function save() {
    if (!validConnection() || !groups.some((g) => g.id === form.groupId)) return;
    try {
      new Intl.DateTimeFormat("pt-BR", { timeZone: form.timezone });
    } catch {
      setError("Informe um fuso horário válido.");
      return;
    }
    if (!window.confirm("Confirmar nova verificação remota e cadastro no Gestor?")) return;
    const payload = {
      ...form,
      ...Object.fromEntries(Object.entries(integers).map(([k, v]) => [k, Number(v)])),
    };
    await registerCompleteXuiPanel(payload);
    clear();
    setNotice("Cadastro confirmado. A sincronização automática começa desativada.");
    try {
      await load();
    } catch {
      setError("Cadastro confirmado, mas não foi possível recarregar a lista.");
    }
  }
  const text = (
    key: keyof CompleteXuiRegistration,
    label: string,
    max: number,
    required = false,
    secret = false,
  ) => (
    <label>
      {label}
      <input
        type={secret ? "password" : "text"}
        autoComplete={secret ? "new-password" : "off"}
        spellCheck={false}
        maxLength={max}
        required={required}
        className={input}
        value={String(form[key])}
        onChange={(e) => field(key, e.target.value)}
      />
    </label>
  );
  const number = (key: keyof CompleteXuiRegistration, label: string, max = 1000000) => (
    <XuiCommercialNumber
      required
      label={label}
      value={integers[key] ?? String(form[key])}
      max={max}
      onChange={(v) => setIntegers({ ...integers, [key]: v })}
    />
  );
  const toggle = (key: keyof CompleteXuiRegistration, label: string) => (
    <XuiCommercialSwitch
      label={label}
      checked={Boolean(form[key])}
      onChange={(v) => field(key, v)}
    />
  );
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-xl font-semibold">Servidores XUI</h1>
        <Button variant="outline" disabled={busy} onClick={() => run(load)}>
          <RefreshCw />
          Atualizar
        </Button>
        {!open && rows && (
          <Button
            disabled={busy}
            onClick={() => {
              setOpen(true);
              setNotice("");
              setError("");
            }}
          >
            <Plus />
            Novo servidor
          </Button>
        )}
      </div>
      {open && (
        <Card>
          <CardHeader>
            <CardTitle>Cadastro de servidor</CardTitle>
          </CardHeader>
          <CardContent>
            <form
              autoComplete="off"
              onSubmit={(e) => {
                e.preventDefault();
                void run(save);
              }}
            >
              <fieldset disabled={busy} className="grid min-w-0 gap-4 text-sm sm:grid-cols-2">
                {text("name", "Nome", 150, true)}
                {text("endpoint", "Endereço HTTPS com código de acesso", 500, true, true)}
                {text("apiKey", "Chave da API", 512, true, true)}
                <Button
                  type="button"
                  className="self-end"
                  variant="outline"
                  onClick={() => run(check)}
                >
                  Consultar grupos sem salvar
                </Button>
                <label>
                  Grupo verificado
                  <select
                    className={input}
                    required
                    value={form.groupId}
                    onChange={(e) => field("groupId", e.target.value)}
                  >
                    <option value="">Selecione</option>
                    {groups.map((g) => (
                      <option key={g.id} value={g.id}>
                        {g.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Acesso
                  <select
                    className={input}
                    value={form.accessType}
                    onChange={(e) => field("accessType", e.target.value)}
                  >
                    <option value="reseller">Revenda</option>
                    <option value="admin">Administrador</option>
                  </select>
                </label>
                <label>
                  Versão da API
                  <select
                    className={input}
                    value={form.apiVersion}
                    onChange={(e) => field("apiVersion", e.target.value)}
                  >
                    <option>1</option>
                    <option>2</option>
                  </select>
                </label>
                <label>
                  Visibilidade
                  <select
                    className={input}
                    value={form.visibility}
                    onChange={(e) => field("visibility", e.target.value)}
                  >
                    <option value="inactive">Inativo</option>
                    <option value="active">Ativo</option>
                    <option value="hidden">Oculto</option>
                  </select>
                </label>
                {number("displayOrder", "Ordem")}
                {text("timezone", "Fuso horário", 100, true)}
                {text("primaryDns", "DNS principal", 500)}
                <label>
                  DNS alternativos, um por linha
                  <textarea
                    className={input}
                    maxLength={8000}
                    value={form.randomDns}
                    onChange={(e) => field("randomDns", e.target.value)}
                  />
                </label>
                {text("templateLanguage", "Idioma do modelo", 30)}
                {text("defaultPassword", "Senha padrão opcional", 255, false, true)}
                <label className="sm:col-span-2">
                  Modelo para teste
                  <textarea
                    className={input}
                    rows={4}
                    maxLength={20000}
                    value={form.trialTemplate}
                    onChange={(e) => field("trialTemplate", e.target.value)}
                  />
                </label>
                {number("maxClientConnections", "Limite de conexões por cliente")}
                {number("maxServerClients", "Limite de clientes do servidor", 100000000)}
                {toggle("billMembershipClients", "Cobrar clientes mensalistas")}
                {number("connectionsToDiscount", "Conexões a descontar")}
                {toggle("allowRestreamer", "Permitir restreamer")}
                {toggle("allowBulkMigration", "Permitir migração em massa")}
                {toggle("allowMultiServer", "Permitir múltiplos servidores")}
                {toggle("singleReseller", "Vincular a uma única revenda")}
                {form.singleReseller &&
                  text("singleResellerId", "Identificador da revenda", 100, true)}
                <p className="text-xs text-muted-foreground sm:col-span-2">
                  O cadastro valida novamente a conexão e grava a configuração local. Proxy
                  indisponível neste conector.
                </p>
                <Button type="button" variant="outline" onClick={clear}>
                  Cancelar
                </Button>
                <Button type="submit" disabled={!form.groupId || busy}>
                  Verificar e cadastrar
                </Button>
              </fieldset>
            </form>
          </CardContent>
        </Card>
      )}
      {busy && <p role="status">Processando…</p>}
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      {rows?.length === 0 && <p>Nenhum servidor cadastrado no escopo consultado.</p>}
      {rows?.length === 100 && (
        <p>A API retornou o limite de 100 servidores. A lista pode estar incompleta.</p>
      )}
      {rows?.map((row) => (
        <Card key={row.id}>
          <CardContent className="flex flex-wrap items-center gap-3 p-5">
            <Server className="text-primary" />
            <div className="mr-auto">
              <strong>{row.name}</strong>
              <p className="text-sm text-muted-foreground">
                {row.enabled ? "Ativo" : "Desativado"} ·{" "}
                {row.apiType === "admin" ? "Administrador" : "Revenda"} ·{" "}
                {row.status || "Sem estado informado"}
              </p>
            </div>
            <Button
              variant="outline"
              disabled={busy || !row.hasCredentials}
              onClick={() =>
                run(async () => {
                  if (!window.confirm("Verificar a conexão deste servidor autorizado?")) return;
                  const result = await testXuiConnection(row.id);
                  if (result.success && result.verified && result.code === "XUI_HANDSHAKE_OK")
                    setNotice("Conexão confirmada para " + row.name + ".");
                  else setError("Não foi possível confirmar a conexão de " + row.name + ".");
                })
              }
            >
              Verificar conexão
            </Button>
            {editable.some((p) => p.id === row.id) && (
              <Button variant="outline" disabled={busy} onClick={() => setEditing(editing === row.id ? null : row.id)}>
                {editing === row.id ? "Fechar edição" : "Editar"}
              </Button>
            )}
            {editing === row.id && editable.filter((p) => p.id === row.id).map((p) => (
              <div key={`${p.id}:${p.revision}:${p.configuration?.revision ?? ""}`} className="w-full space-y-4 border-t pt-4 text-sm">
                <form onSubmit={(e) => { e.preventDefault(); const data = new FormData(e.currentTarget); void run(() => saveEdit(p, "rename", data)); }}>
                  <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
                    <label>Nome<input name="name" className={input} defaultValue={p.name} maxLength={150} required /></label>
                    <Button type="submit" className="self-end">Salvar nome</Button>
                  </fieldset>
                </form>
                {p.configuration && <>
                  <form onSubmit={(e) => { e.preventDefault(); const data = new FormData(e.currentTarget); void run(() => saveEdit(p, "settings", data)); }}>
                    <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
                      <label>DNS principal<input name="primaryDns" className={input} defaultValue={p.configuration.primaryDns} maxLength={500} /></label>
                      <label>Fuso horário<input name="timezone" className={input} defaultValue={p.configuration.timezone} maxLength={100} required /></label>
                      <label>DNS alternativos, um por linha<textarea name="randomDns" className={input} defaultValue={p.configuration.randomDns.join("\n")} maxLength={8000} /></label>
                      <label>Ordem<input name="displayOrder" className={input} type="number" min={0} max={1000000} step={1} defaultValue={p.configuration.displayOrder} required /></label>
                      <Button type="submit">Salvar DNS e exibição</Button>
                    </fieldset>
                  </form>
                  <form onSubmit={(e) => { e.preventDefault(); const data = new FormData(e.currentTarget); void run(() => saveEdit(p, "profile", data)); }}>
                    <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
                      <label>Limite de conexões por cliente<input name="maxClientConnections" className={input} type="number" min={0} max={1000000} step={1} defaultValue={p.configuration.maxClientConnections} required /></label>
                      <label>Limite de clientes do servidor<input name="maxServerClients" className={input} type="number" min={0} max={100000000} step={1} defaultValue={p.configuration.maxServerClients} required /></label>
                      <label>Idioma do modelo<input name="templateLanguage" className={input} defaultValue={p.configuration.templateLanguage} maxLength={30} /></label>
                      <label>Modelo para teste<textarea name="trialTemplate" className={input} defaultValue={p.configuration.trialTemplate} maxLength={20000} rows={4} /></label>
                      <p className="text-xs text-muted-foreground sm:col-span-2">Configurações locais; a aplicação dos limites nos motores XUI ainda depende de integração.</p>
                      <Button type="submit">Salvar limites e modelo</Button>
                    </fieldset>
                  </form>
                </>}
              </div>
            ))}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
