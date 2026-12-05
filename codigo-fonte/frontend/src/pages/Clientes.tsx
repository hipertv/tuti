import { useState, useEffect, useMemo, useRef } from "react";
import { useSearchParams } from "react-router-dom";

import { formatXuiClientExpiry, type XuiNativeClient } from "@/services/xuiClients";

import {
  loadDashboardXuiClients,
  initialFilters,
  matchesClient,
  nativeState,
} from "@/lib/xuiDashboardMetrics";
import CredentialSuggestions from "@/components/CredentialSuggestions";
import XuiClientActions from "@/components/XuiClientActions";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableCaption,
} from "@/components/ui/table";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

import { Search, Users, Calendar, RefreshCw, Loader2 } from "lucide-react";

import { toast } from "sonner";

export default function Clientes() {
  const [clients, setClients] = useState<XuiNativeClient[]>([]);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");

  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [serverFilter, setServerFilter] = useState("ALL");

  const [searchParams, setSearchParams] = useSearchParams();
  const quickParam = searchParams.get("filtro");

  const generation = useRef(0);

  useEffect(() => {
    document.title = "Clientes | Gestor SaaS IPTV";

    void loadClients();

    const refresh = () => {
      void loadClients();
    };

    window.addEventListener("iptv:sync_completed", refresh);

    return () => {
      generation.current++;
      window.removeEventListener("iptv:sync_completed", refresh);
    };
  }, []);

  async function loadClients() {
    const request = ++generation.current;

    setLoading(true);
    setListError("");

    try {
      const records = await loadDashboardXuiClients();
      if (generation.current === request) {
        setClients(records);
      }
    } catch (error) {
      if (generation.current !== request) return;

      const message = error instanceof Error ? error.message : "Falha ao consultar clientes.";

      setClients([]);
      setListError(message);
      toast.error(message);
    } finally {
      if (generation.current === request) {
        setLoading(false);
      }
    }
  }

  function handleNativeUpdated(client: XuiNativeClient) {
    setClients((previous) => previous.map((row) => (row.id === client.id ? client : row)));
  }

  const uniqueServers = useMemo(() => {
    const servers = new Map<string, string>();

    for (const client of clients) {
      servers.set(client.panelId, client.serverName);
    }

    return Array.from(servers, ([id, name]) => ({
      id,
      name,
    }));
  }, [clients]);

  const [filters, setFilters] = useState(initialFilters);
  const [page, setPage] = useState(1);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    setPage(1);
  }, [filters, searchTerm, statusFilter, serverFilter, quickParam]);
  const plans = useMemo(
    () =>
      Array.from(
        new Map(clients.filter((c) => c.planId).map((c) => [c.planId, c.planName])).entries(),
      ),
    [clients],
  );
  const control = "mt-1 block h-10 w-full rounded-lg border bg-background px-2 text-sm";
  const syncLabels: Record<string, string> = {
    pending: "Pendente",
    verified: "Verificada",
    divergent: "Divergente",
    remote_missing: "Ausente no servidor",
  };
  const quickNames: Record<string, string> = {
    "vence-7d": "A vencer em sete dias",
    "vencidos-7d": "Vencidos nos últimos sete dias",
    "vence-hoje": "Vencem hoje",
    "vence-5d": "Vencem em até cinco dias",
  };
  function reset() {
    setFilters(initialFilters);
    setSearchTerm("");
    setStatusFilter("ALL");
    setServerFilter("ALL");
    setSearchParams({});
    setPage(1);
  }
  const dates = [
    ["createdFrom", "Cadastro a partir de"],
    ["createdTo", "Cadastro até"],
    ["expiresFrom", "Vencimento a partir de"],
    ["expiresTo", "Vencimento até"],
  ] as const;
  const invalidDates =
    (filters.createdTo && filters.createdFrom > filters.createdTo) ||
    (filters.expiresTo && filters.expiresFrom > filters.expiresTo);
  const filteredClients = useMemo(() => {
    const query = searchTerm.trim().toLowerCase();

    return clients.filter((client) => {
      const matchSearch = [
        client.username,
        client.remoteLineId,
        client.name,
        client.whatsapp,
        client.serverName,
      ]
        .join(" ")
        .toLowerCase()
        .includes(query);

      const matchServer = serverFilter === "ALL" || client.panelId === serverFilter;

      const matchStatus =
        statusFilter === "ALL" || nativeState(client, now) === statusFilter.toLowerCase();
      return (
        matchSearch && matchServer && matchStatus && matchesClient(client, filters, quickParam, now)
      );
    });
  }, [clients, searchTerm, statusFilter, serverFilter, quickParam, filters, now]);
  const pages = Math.max(1, Math.ceil(filteredClients.length / 25)),
    current = Math.min(page, pages);
  const visible = filteredClients.slice((current - 1) * 25, current * 25);
  function getStatusBadge(state: string) {
    if (state === "unknown") return <Badge variant="outline">Não confirmado</Badge>;
    const isTrial = state === "trial",
      status = state === "inactive" ? "INACTIVE" : "ACTIVE";
    if (status !== "ACTIVE") {
      return (
        <Badge variant="outline" className="border-red-500/40 bg-red-500/10 text-red-400">
          Inativo
        </Badge>
      );
    }

    if (isTrial) {
      return (
        <Badge variant="outline" className="border-amber-500/40 bg-amber-500/10 text-amber-400">
          Teste
        </Badge>
      );
    }

    return (
      <Badge variant="outline" className="border-emerald-500/40 bg-emerald-500/10 text-emerald-400">
        Ativo
      </Badge>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="gradient-text text-2xl font-bold tracking-tight text-foreground">
            Clientes
          </h1>
          <p className="text-sm text-muted-foreground">
            Clientes registrados na integração nativa XUI.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            disabled={loading}
            onClick={loadClients}
            variant="outline"
            size="sm"
            className="gap-2 rounded-xl font-semibold transition-all hover:border-orange-500/50 hover:text-orange-300"
          >
            <RefreshCw className={`size-4 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Atualizar Lista
          </Button>
          <CredentialSuggestions />
        </div>
      </div>

      {quickParam === "conexoes" && (
        <p className="rounded-xl border p-3 text-sm text-muted-foreground">
          Dados de usuários conectados em tempo real ainda indisponíveis.
          <Button variant="ghost" size="sm" onClick={() => setSearchParams({})}>
            Limpar filtro
          </Button>
        </p>
      )}
      {/* Barra de Filtros e Busca */}
      <Card className="stagger-in">
        <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="space-y-1">
            <Label htmlFor="search-input" className="text-xs">
              Buscar por Usuário / ID / Nome / WhatsApp
            </Label>
            <div className="relative">
              <Search
                className="absolute left-3 top-2.5 size-4 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                id="search-input"
                placeholder="Usuário, ID remoto ou nome"
                className="pl-9 text-sm"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-1">
            <Label className="text-xs">Situação do Cliente</Label>
            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger aria-label="Situação do cliente">
                <SelectValue placeholder="Todos os status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">Todos os status</SelectItem>
                <SelectItem value="ACTIVE">Ativos</SelectItem>
                <SelectItem value="TRIAL">Testes</SelectItem>
                <SelectItem value="INACTIVE">Inativos</SelectItem>
                <SelectItem value="UNKNOWN">Não confirmados</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label className="text-xs">Servidor</Label>
            <Select value={serverFilter} onValueChange={setServerFilter}>
              <SelectTrigger aria-label="Servidor">
                <SelectValue placeholder="Todos os servidores" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">Todos os servidores</SelectItem>
                {uniqueServers.map((srv) => (
                  <SelectItem key={srv.id} value={srv.id}>
                    {srv.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <label className="text-xs">
            Plano
            <select
              className={control}
              value={filters.plan}
              onChange={(e) => setFilters({ ...filters, plan: e.target.value })}
            >
              <option value="">Todos</option>
              {plans.map(([id, name]) => (
                <option key={id} value={id}>
                  {name || id}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs">
            Modalidade
            <select
              className={control}
              value={filters.test}
              onChange={(e) => setFilters({ ...filters, test: e.target.value })}
            >
              <option value="">Todas</option>
              <option value="yes">Teste</option>
              <option value="no">Regular</option>
            </select>
          </label>
          <label className="text-xs">
            Sincronização
            <select
              className={control}
              value={filters.sync}
              onChange={(e) => setFilters({ ...filters, sync: e.target.value })}
            >
              <option value="">Todas</option>
              {Object.entries(syncLabels).map(([key, value]) => (
                <option key={key} value={key}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          {dates.map(([key, label]) => (
            <label key={key} className="text-xs">
              {label}
              <input
                type="date"
                className={control}
                value={filters[key]}
                onChange={(e) => setFilters({ ...filters, [key]: e.target.value })}
              />
            </label>
          ))}
          <label className="text-xs">
            Conexões contratadas
            <input
              type="number"
              min={0}
              step={1}
              className={control}
              value={filters.connections}
              onChange={(e) => setFilters({ ...filters, connections: e.target.value })}
            />
          </label>
          <Button variant="outline" className="self-end" onClick={reset}>
            Limpar filtros
          </Button>
          <p className="text-xs text-muted-foreground sm:col-span-3">
            Datas no horário de Brasília. {quickParam && quickNames[quickParam]} O vínculo da
            revenda ainda não está disponível na consulta nativa.
          </p>
          {invalidDates && (
            <p role="alert">A data inicial deve ser anterior ou igual à data final.</p>
          )}
        </CardContent>
      </Card>

      {/* Tabela de Clientes */}
      <Card className="card-hover stagger-in" style={{ animationDelay: "80ms" }}>
        <CardHeader className="px-6 py-4 border-b">
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-base font-semibold">Lista de Clientes</CardTitle>
              <CardDescription className="text-xs">
                {listError
                  ? "Consulta indisponível."
                  : loading
                    ? "Consultando…"
                    : visible.length +
                      " nesta página · " +
                      filteredClients.length +
                      " filtrados · " +
                      clients.length +
                      " na base."}
              </CardDescription>
            </div>
          </div>
        </CardHeader>

        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <Table>
              <TableCaption className="py-2 text-xs">
                Lista de clientes da integração XUI.
              </TableCaption>
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">Usuário / Nome</TableHead>
                  <TableHead scope="col">Plano / Servidor</TableHead>
                  <TableHead scope="col">Vencimento</TableHead>
                  <TableHead scope="col">Conexões</TableHead>
                  <TableHead scope="col">Situação</TableHead>
                  <TableHead scope="col">Sincronização</TableHead>
                  <TableHead scope="col" className="text-right">
                    Ações
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {loading ? (
                  <TableRow>
                    <TableCell colSpan={7} className="text-center py-12 text-muted-foreground">
                      <Loader2
                        className="size-6 animate-spin mx-auto mb-2 text-lime-400"
                        aria-hidden="true"
                      />
                      Carregando clientes…
                    </TableCell>
                  </TableRow>
                ) : filteredClients.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="text-center py-12 text-muted-foreground">
                      <Users className="size-8 mx-auto mb-2 opacity-40" aria-hidden="true" />
                      <p className="font-medium text-foreground">
                        {listError ? "Consulta indisponível" : "Nenhum cliente encontrado"}
                      </p>
                      <p className="text-xs mt-1">
                        {listError || "Nenhum cliente disponível para este filtro."}
                      </p>
                    </TableCell>
                  </TableRow>
                ) : (
                  visible.map((client) => (
                    <TableRow key={client.id} className="transition-colors hover:bg-muted/50">
                      <TableCell className="font-medium">
                        <div className="flex flex-col">
                          <span className="font-mono text-sm">{client.username}</span>
                          <span className="text-xs text-muted-foreground">
                            {client.name || "Sem nome"} · ID {client.remoteLineId}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="flex flex-col text-xs">
                          <span className="font-semibold text-foreground">
                            {client.planName || "Sem plano vinculado"}
                          </span>
                          <span className="text-muted-foreground">
                            {client.serverName || "Servidor"}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-xs whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          <Calendar className="size-3 text-muted-foreground" aria-hidden="true" />
                          <span>{formatXuiClientExpiry(client.expiresAt)}</span>
                        </div>
                      </TableCell>
                      <TableCell className="text-xs">
                        <span className="font-semibold">{client.connections}</span> tela(s)
                      </TableCell>
                      <TableCell>{getStatusBadge(nativeState(client, now))}</TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {syncLabels[client.syncStatus] || "Indisponível"}
                      </TableCell>

                      <TableCell className="text-right">
                        <XuiClientActions
                          key={`${client.panelId}:${client.id}`}
                          client={client}
                          onUpdated={handleNativeUpdated}
                        />
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
          {pages > 1 && (
            <nav
              aria-label="Páginas de clientes"
              className="flex flex-wrap items-center justify-end gap-3 p-4"
            >
              <Button
                variant="outline"
                disabled={current <= 1}
                onClick={() => setPage(current - 1)}
              >
                Anterior
              </Button>
              <span>
                {current} de {pages}
              </span>
              <Button
                variant="outline"
                disabled={current >= pages}
                onClick={() => setPage(current + 1)}
              >
                Próxima
              </Button>
            </nav>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
