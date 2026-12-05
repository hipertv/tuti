import { useState, useId } from "react";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

import {
  RefreshCw,
  Pencil,
  Eye,
  Bell,
  MessageCircle,
  Send,
  FileText,
  Ban,
  Trash2,
  MoreVertical,
  PlayCircle,
  Package,
  Loader2,
} from "lucide-react";

import { toast } from "sonner";

import {
  getXuiRenewalOptions,
  updateXuiClientContact,
  formatXuiClientExpiry,
  formatXuiClientMoney,
  type XuiNativeClient,
  type XuiRenewalOption,
} from "@/services/xuiClients";

import { formatXuiDuration } from "@/services/xuiPlans";

import XuiRenewalExecute from "@/components/XuiRenewalExecute";
import CommercialRenewalSuccess from "@/components/CommercialRenewalSuccess";
import CommercialClientAccess from "@/components/CommercialClientAccess";
import CommercialClientShare from "@/components/CommercialClientShare";
interface Props {
  client: XuiNativeClient;
  onUpdated: (client: XuiNativeClient) => void;
}

type Mode = "menu" | "renew" | "edit" | "detail" | "success" | "whatsapp" | "telegram";

export default function XuiClientActions({ client, onUpdated }: Props) {
  const fieldId = useId();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>("menu");
  const [loading, setLoading] = useState(false);
  const [renewalBusy, setRenewalBusy] = useState(false);
  const [renewedClient, setRenewedClient] = useState<XuiNativeClient | null>(null);
  const [error, setError] = useState("");
  const [planId, setPlanId] = useState("");
  const [options, setOptions] = useState<XuiRenewalOption[]>([]);

  const [form, setForm] = useState({
    name: "",
    whatsapp: "",
    telegram: "",
    email: "",
    notes: "",
    notifyExpiry: false,
  });

  const selected = options.find((plan) => plan.id === planId);

  function openEdit() {
    setForm({
      name: client.name,
      whatsapp: client.whatsapp,
      telegram: client.telegram,
      email: client.email,
      notes: client.notes,
      notifyExpiry: client.notifyExpiry,
    });

    setError("");
    setMode("edit");
  }

  async function openRenew() {
    if (loading) return;

    setMode("renew");
    setLoading(true);
    setError("");
    setOptions([]);
    setPlanId("");

    try {
      const items: XuiRenewalOption[] = [];
      let offset = 0;

      for (;;) {
        const result = await getXuiRenewalOptions(client.id, 100, offset);

        items.push(...result.options);

        if (!result.hasMore) break;

        if (result.options.length === 0 || offset >= 1000) {
          throw new Error("Limite de consulta de planos atingido.");
        }

        offset += result.options.length;
      }

      setOptions(items);

      if (items.length === 1) {
        setPlanId(items[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao consultar planos.");
    } finally {
      setLoading(false);
    }
  }

  async function saveContact(event: FormEvent) {
    event.preventDefault();

    if (loading) return;

    setLoading(true);
    setError("");

    try {
      const saved = await updateXuiClientContact(client.id, form);

      onUpdated(saved);
      toast.success("Cadastro atualizado.");
      setOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao salvar cadastro.");
    } finally {
      setLoading(false);
    }
  }

  function openShare(channel: "whatsapp" | "telegram") {
    setError("");
    setMode(channel);
    setOpen(true);
  }

  const pending = [
    { icon: FileText, label: "Gerar cobrança" },
    { icon: Ban, label: "Suspender" },
    { icon: PlayCircle, label: "Reativar" },
    { icon: Package, label: "Trocar plano" },
    { icon: RefreshCw, label: "Sincronizar" },
    { icon: Trash2, label: "Excluir" },
  ];

  return (
    <>
      <div className="flex flex-wrap items-center justify-end gap-1">
        <Button
          size="sm"
          disabled={loading}
          className="h-8 gap-1.5 rounded-lg bg-amber-500 px-2.5 text-xs font-semibold text-black hover:bg-amber-400"
          title="Renovar cliente"
          aria-label="Renovar cliente"
          onClick={() => {
            setOpen(true);
            void openRenew();
          }}
        >
          <RefreshCw className="size-3.5" />
          Renovar
        </Button>

        <Button
          size="icon"
          variant="outline"
          disabled={loading}
          className="size-8 rounded-lg"
          title="Editar cliente"
          aria-label="Editar cliente"
          onClick={() => {
            openEdit();
            setOpen(true);
          }}
        >
          <Pencil className="size-3.5" />
        </Button>

        <Button
          size="icon"
          variant="outline"
          disabled={loading}
          className="size-8 rounded-lg"
          title="Detalhes do cliente"
          aria-label="Detalhes do cliente"
          onClick={() => {
            setError("");
            setMode("detail");
            setOpen(true);
          }}
        >
          <Eye className="size-3.5" />
        </Button>

        <Button
          size="icon"
          variant="outline"
          disabled={loading || renewalBusy}
          className="size-8 rounded-lg text-emerald-500"
          title="Compartilhar pelo WhatsApp"
          aria-label="Compartilhar pelo WhatsApp"
          onClick={() => openShare("whatsapp")}
        >
          <MessageCircle className="size-3.5" />
        </Button>

        <Button
          size="icon"
          variant="outline"
          disabled={loading || renewalBusy}
          className="size-8 rounded-lg text-sky-400"
          title="Compartilhar pelo Telegram"
          aria-label="Compartilhar pelo Telegram"
          onClick={() => openShare("telegram")}
        >
          <Send className="size-3.5" />
        </Button>

        <Button
          size="icon"
          variant="outline"
          disabled
          className="size-8 rounded-lg"
          title="Atualização de cadastro indisponível"
          aria-label="Atualização de cadastro indisponível"
        >
          <RefreshCw className="size-3.5" />
        </Button>

        <Button
          size="icon"
          variant="outline"
          disabled={loading}
          className="size-8 rounded-lg"
          title="Mais ações"
          aria-label={`Mais ações de ${client.username}`}
          onClick={() => {
            setError("");
            setMode("menu");
            setOpen(true);
          }}
        >
          <MoreVertical className="size-4" />
        </Button>
      </div>

      <Dialog
        open={open}
        onOpenChange={(value) => {
          if (!loading && !renewalBusy) {
            setOpen(value);
          }
        }}
      >
        <DialogContent className="max-w-lg !top-[5dvh] !translate-y-0 max-h-[90dvh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>
              {
                {
                  menu: "Ações do cliente",
                  renew: "Renovar cliente",
                  edit: "Editar cliente",
                  detail: "Detalhes do cliente",
                  success: "Renovação concluída",
                  whatsapp: "Compartilhar acesso",
                  telegram: "Compartilhar acesso",
                }[mode]
              }
            </DialogTitle>

            <DialogDescription>Cliente #{client.remoteLineId}</DialogDescription>
          </DialogHeader>

          {error && (
            <div
              role="alert"
              className="rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-400"
            >
              {error}
            </div>
          )}

          {mode === "menu" && (
            <div className="space-y-2">
              <Button
                className="w-full justify-start gap-3 rounded-xl bg-amber-500 text-black hover:bg-amber-400"
                onClick={openRenew}
              >
                <RefreshCw className="size-4" />
                Renovar
              </Button>

              <Button
                variant="outline"
                className="w-full justify-start gap-3 rounded-xl"
                onClick={openEdit}
              >
                <Pencil className="size-4" />
                Editar
              </Button>

              <Button
                variant="outline"
                className="w-full justify-start gap-3 rounded-xl"
                onClick={() => setMode("detail")}
              >
                <Eye className="size-4" />
                Detalhes
              </Button>

              <Button
                variant="outline"
                className="w-full justify-start gap-3 rounded-xl"
                onClick={openEdit}
              >
                <Bell className="size-4" />
                Notificações
              </Button>

              <Button
                variant="outline"
                className="w-full justify-start gap-3 rounded-xl"
                onClick={() => openShare("whatsapp")}
              >
                <MessageCircle className="size-4 text-emerald-500" />
                WhatsApp
              </Button>

              <Button
                variant="outline"
                className="w-full justify-start gap-3 rounded-xl"
                onClick={() => openShare("telegram")}
              >
                <Send className="size-4 text-sky-400" />
                Telegram
              </Button>

              {pending.map((action) => (
                <Button
                  key={action.label}
                  variant="outline"
                  disabled
                  className="w-full justify-start gap-3 rounded-xl"
                >
                  <action.icon className="size-4" />
                  {action.label}
                  <span className="ml-auto text-xs">Em breve</span>
                </Button>
              ))}
            </div>
          )}

          {mode === "renew" && (
            <div className="space-y-4">
              <div className="rounded-xl border p-3 space-y-1">
                <p className="text-xs text-muted-foreground">Usuário que será renovado</p>
                <p className="font-mono font-semibold break-all">{client.username}</p>
                <p className="text-xs text-muted-foreground">
                  Código do cliente: {client.remoteLineId}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-4 rounded-xl bg-muted/40 p-4 text-sm">
                {[
                  [
                    "Tipo atual",
                    client.isTrial ? "Teste" : client.status === "ACTIVE" ? "Ativo" : "Inativo",
                  ],
                  ["Vencimento registrado", formatXuiClientExpiry(client.expiresAt)],
                  ["Conexões", String(client.connections)],
                ].map(([label, value]) => (
                  <div key={label}>
                    <p className="text-xs text-muted-foreground">{label}</p>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>

              <Label>Plano de renovação</Label>

              {loading ? (
                <div className="flex items-center gap-2 text-sm">
                  <Loader2 className="size-4 animate-spin" />
                  Consultando planos...
                </div>
              ) : options.length ? (
                <Select value={planId} onValueChange={setPlanId} disabled={renewalBusy}>
                  <SelectTrigger>
                    <SelectValue placeholder="Selecione o plano" />
                  </SelectTrigger>
                  <SelectContent>
                    {options.map((plan) => (
                      <SelectItem key={plan.id} value={plan.id}>
                        {plan.name} — {formatXuiClientMoney(plan.price)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              ) : (
                <p className="text-sm text-muted-foreground">Nenhum plano compatível disponível.</p>
              )}

              {selected && (
                <div className="rounded-xl border p-4 space-y-3">
                  <div className="flex justify-between text-sm">
                    <span>Duração</span>
                    <strong>
                      {formatXuiDuration(selected.durationValue, selected.durationUnit)}
                    </strong>
                  </div>

                  <div className="flex justify-between text-sm">
                    <span>Créditos configurados</span>
                    <strong>{selected.configuredCredits}</strong>
                  </div>

                  <div className="flex justify-between">
                    <span>Valor do plano</span>
                    <strong className="text-xl text-lime-400">
                      {formatXuiClientMoney(selected.price)}
                    </strong>
                  </div>
                </div>
              )}

              <label className="flex items-center gap-2 text-sm opacity-50">
                <input type="checkbox" disabled />
                Enviar confirmação pelo WhatsApp
              </label>

              <label className="flex items-center gap-2 text-sm opacity-50">
                <input type="checkbox" disabled />
                Registrar pagamento
              </label>

              <DialogFooter className="!flex-col gap-3">
                <Button
                  variant="outline"
                  disabled={loading || renewalBusy}
                  onClick={() => setMode("menu")}
                >
                  Voltar
                </Button>
                <XuiRenewalExecute
                  key={`${client.panelId}:${client.id}`}
                  client={client}
                  selected={selected}
                  disabled={loading}
                  onBusy={setRenewalBusy}
                  onUpdated={(updated) => {
                    setRenewedClient(updated);
                    onUpdated(updated);
                    setMode("success");
                  }}
                />
              </DialogFooter>
            </div>
          )}

          {mode === "success" && renewedClient && (
            <CommercialRenewalSuccess
              client={renewedClient}
              onClose={() => {
                setOpen(false);
                setMode("menu");
                setRenewedClient(null);
              }}
            />
          )}

          {open && (mode === "whatsapp" || mode === "telegram") && (
            <CommercialClientShare
              key={`${client.panelId}:${client.id}:${mode}`}
              client={client}
              channel={mode}
            />
          )}

          {mode === "edit" && (
            <form onSubmit={saveContact} className="space-y-4">
              <p className="text-sm text-muted-foreground">
                A edição salva apenas os dados de contato. Alterações de usuário, senha e vencimento
                estão indisponíveis neste fluxo.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {(
                  [
                    ["name", "Nome"],
                    ["whatsapp", "WhatsApp com DDI"],
                    ["telegram", "Telegram"],
                    ["email", "E-mail"],
                  ] as const
                ).map(([key, label]) => (
                  <div key={key} className="space-y-2">
                    <Label htmlFor={fieldId + key}>{label}</Label>
                    <Input
                      id={fieldId + key}
                      disabled={loading}
                      value={form[key]}
                      onChange={(event) =>
                        setForm((previous) => ({
                          ...previous,
                          [key]: event.target.value,
                        }))
                      }
                    />
                  </div>
                ))}
              </div>

              <Label htmlFor={fieldId + "notes"}>Observações</Label>

              <textarea
                id={fieldId + "notes"}
                className="w-full rounded-xl border bg-background p-3 text-sm"
                rows={3}
                maxLength={10000}
                disabled={loading}
                value={form.notes}
                onChange={(event) =>
                  setForm((previous) => ({
                    ...previous,
                    notes: event.target.value,
                  }))
                }
              />

              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-amber-500"
                  disabled={loading}
                  checked={form.notifyExpiry}
                  onChange={(event) =>
                    setForm((previous) => ({
                      ...previous,
                      notifyExpiry: event.target.checked,
                    }))
                  }
                />
                Ativar avisos de vencimento
              </label>

              <p className="text-xs text-muted-foreground">
                Preferência cadastrada. Envio automático ainda indisponível.
              </p>

              <DialogFooter>
                <Button
                  type="button"
                  variant="outline"
                  disabled={loading || renewalBusy}
                  onClick={() => setMode("menu")}
                >
                  Voltar
                </Button>
                <Button
                  type="submit"
                  disabled={loading}
                  className="bg-amber-500 text-black hover:bg-amber-400"
                >
                  {loading ? "Salvando..." : "Salvar alterações"}
                </Button>
              </DialogFooter>
            </form>
          )}

          {mode === "detail" && (
            <div className="space-y-4">
              {open && (
                <CommercialClientAccess key={`${client.panelId}:${client.id}`} client={client} />
              )}

              <div className="grid grid-cols-2 gap-4 rounded-xl bg-muted/40 p-4">
                {[
                  ["Nome", client.name || "Não informado"],

                  ["Plano", client.planName || "Sem plano vinculado"],
                  ["ID remoto", client.remoteLineId],
                  ["WhatsApp", client.whatsapp || "Não cadastrado"],
                  [
                    "Tipo",
                    client.isTrial ? "Teste" : client.status === "ACTIVE" ? "Ativo" : "Inativo",
                  ],
                  ["Conexões", String(client.connections)],
                  ["Vencimento", formatXuiClientExpiry(client.expiresAt)],
                  [
                    "Sincronização",
                    client.syncStatus === "verified" ? "Verificada" : "Pendente ou divergente",
                  ],
                ].map(([label, value]) => (
                  <div key={label}>
                    <p className="text-xs text-muted-foreground">{label}</p>
                    <p className="text-sm font-medium break-words">{value}</p>
                  </div>
                ))}
              </div>

              <DialogFooter>
                <Button variant="outline" onClick={() => setMode("menu")}>
                  Voltar
                </Button>
              </DialogFooter>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
