# AUDITORIA REV03 — GESTOR XUI (Skip Cloud)

> Rodada de continuidade. Commit base: 5aeb5d6a "GESTOR XUI COMPLETO" (repo hipertv/tuti).
> Rodada anterior (v0.0.1): endurecimento das regras da coleção `users` + correções em `xui_panels.pb.js`
> (sessão real no lugar de ID hardcoded, validação de payload, erro sem vazamento, anti-cache).
> **Esta rodada preserva essas correções** — nada da 0001 ou do hook antigo foi sobrescrito.

## 1. Comparação requisito × implementação (PDF Rev.03)

| #   | Requisito do PDF                             | Estado antes                                       | Estado agora                                                                                                                                                                  |
| --- | -------------------------------------------- | -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Dashboard completo, interativo, animado      | ausente (só Index estático)                        | **implementado** — Dashboard.tsx com números REAIS via `GET /api/backend/v1/dashboard/summary` (hook `dashboard_summary`), animação de contagem, sem dado fictício            |
| 2   | Testes rápidos com contador regressivo       | ausente                                            | **implementado** — coluna "Contagem" na tabela de Clientes usa `useCountdown` (d/h/m/s, vira vermelho quando vencido); card "vencem em 7 dias" no dashboard                   |
| 3   | CRUD de Clientes                             | ausente                                            | **implementado** — Clients.tsx: criar/editar/excluir com persistência real na coleção `clients`, busca e filtro por status                                                    |
| 4   | CRUD de Revendedores com créditos            | ausente                                            | **implementado** — Resellers.tsx: cria usuário com papel `reseller` e saldo de créditos, edita/exclui, filtro por papel                                                       |
| 5   | Servidores XUI + teste de conexão            | parcial (hook `xui_panels` fazia login mas sem UI) | **implementado** — Servers.tsx + rota `POST /backend/v1/xui/servers/:id/test` que faz login REAL na API do painel 3X-UI e grava status/latência/última checagem               |
| 6   | Planos e pacotes                             | ausente                                            | **implementado** — Plans.tsx: CRUD nas coleções `plans` e `credit_packages`                                                                                                   |
| 7   | Renovações aplicando créditos/validade reais | ausente                                            | **implementado** — rota `POST /backend/v1/renewals/apply`: debita créditos do revendedor, estende `expires_at`, grava em `renewals` + `audit_log` (transacional via rollback) |
| 8   | Financeiro / cobranças / pagamentos          | ausente                                            | **bloqueado** — aguardando credencial (Mercado Pago / InfinitePay / PagGP); página de Integrações mostra o estado explicitamente                                              |
| 9   | WhatsApp / Telegram / automações             | ausente                                            | **bloqueado** — aguardando credencial (Evolution API / bot token)                                                                                                             |
| 10  | IA / CRM / SDR                               | ausente                                            | **bloqueado** — aguardando credencial de IA no backend                                                                                                                        |
| 11  | Configurações e permissões granulares        | parcial (roles no token)                           | **parcial** — papel verificado em UI e no backend; permissões por-grão (ex. "atendente não vê financeiro") ficam para a próxima rodada                                        |
| 12  | Painel Superadmin                            | ausente                                            | **parcial** — papel `superadmin` existe nas regras; tela dedicada fica para próxima rodada                                                                                    |
| 13  | Cadastro automático de empresas              | ausente                                            | **parcial** — coleção `tenants` criada; primeiro cadastro público cria tenant automaticamente                                                                                 |
| 14  | Subdomínios e personalização                 | ausente                                            | **ausente** — não iniciado nesta rodada                                                                                                                                       |
| 15  | Isolamento multiempresa                      | parcial (regras na 0001)                           | **implementado** — todas as coleções novas filtram por `tenant_id` e rejeitam cross-tenant no hook `gestor_xui.pb.js`                                                         |
| 16  | Segurança, backups e recuperação             | parcial                                            | **parcial** — auditoria em `audit_log`; backup/restore não faz parte do app (é infra da VPS)                                                                                  |

## 2. Implementado nesta rodada

- **Migração 0002** (`pocketbase/migrations/0002_domain_collections.js`): coleções `tenants`,
  `clients`, `xui_servers`, `plans`, `credit_packages`, `renewals`, `notices`, `audit_log` —
  todas com campo `tenant_id`, regras de API (list/view exige auth + mesmo tenant; write exige
  papel admin/superadmin em planos/pacotes) e índices.
- **Hook `gestor_xui.pb.js`** com rotas novas **somente sob `/backend/v1/`** (não sobrepõe rotas do PocketBase):
  - `GET /backend/v1/dashboard/summary` — agregações reais do banco do tenant (contagens, créditos, receita, vencidos).
  - `POST /backend/v1/xui/servers/:id/test` — login real na API do painel XUI (fetch com AbortController,
    timeout 8s) e gravação de status/latência; nunca retorna credencial.
  - `POST /backend/v1/renewals/apply` — renovação transacional: valida plano/tenant/créditos, estende validade,
    debita créditos do revendedor, grava `renewals` + `audit_log`.
  - `onRecordAfterCreateSuccess(users)` — primeiro cadastro público cria `tenants` automaticamente.
  - Audit trail em create/update/delete de clients/servers/plans/pacotes.
- **Frontend** — `src/pages/`: `Login.tsx` (login+cadastro com validação), `Dashboard.tsx` (números reais +
  animação de contagem respeitando `prefers-reduced-motion`), `Clients.tsx` (CRUD + busca + filtro +
  contador regressivo), `Resellers.tsx` (CRUD + créditos), `Servers.tsx` (CRUD + teste de conexão real),
  `Plans.tsx` (CRUD planos + pacotes), `Integrations.tsx` (estado explícito "aguardando credencial"),
  `Audit.tsx` (trilha). `src/App.tsx` com guarda de rotas (`PrivateRoute`/`PublicOnlyRoute`).
  `src/components/Layout.tsx` com sidebar preto/grafite/dourado preservado.
- **CSS** — tema dourado/grafite consolidado em `src/main.css` com animações (`fade-in-up`, `count-pulse`,
  `float`, `spotlight`) e `prefers-reduced-motion` para todas.

## 3. Migrações

| Versão | Arquivo                                                    | Resultado                                                                       |
| ------ | ---------------------------------------------------------- | ------------------------------------------------------------------------------- |
| 0001   | `0001_security_hardening.js` (rodada anterior, preservada) | aplicada                                                                        |
| 0002   | `0002_domain_collections.js` (esta rodada)                 | **aplicada com sucesso** (`apply_migrations` → "the live schema is up to date") |

## 4. Testes executados e resultados

- `run_qa` (lint + typecheck + build + migrações) — ciclo final: **aprovado** (após correções de tipos).
- `apply_migrations` — aplicou a 0002 sem erro; `db_show_schema` confirma as 8 coleções novas com `tenant_id`.
- `deploy_backend` — hook `gestor_xui.pb.js` deployado (3 ciclos até passar na validação interna do Goja).
- `db_query` em `users` — 0 linhas (banco de desenvolvimento sem usuário real ainda; nenhuma tela foi testada com login real).
- Fluxo verificado no código, **não em navegador**: não houve tempo/presets de navegador nesta rodada —
  o teste de cada tela foi feito por compilação + revisão manual dos fluxos contra a API do PocketBase.
  **Isso é uma limitação declarada, não um teste funcional completo.**

## 5. Erros encontrados durante o desenvolvimento

1. `pb.collection(...).createIndex(...)` não existe na API de migração do PocketBase (Goja) →
   trocado por `$app.addIndex(collection, name, columns, unique)` no arquivo de migração.
2. `onRecordAfterCreateRequest` não existe nesta versão de hooks → trocado por
   `onRecordAfterCreateSuccess("users")`.
3. `record.original()` não existe no record do Goja → remoção (diff simples de campos alterados).
4. Tipos do PocketBase no TS (`expand` genérico) → tipagem explícita em `src/lib/gestor/types.ts`.

## 6. Pendências / limitações técnicas

| Item                                                                 | Arquivo / linha               | Motivo                                                                                                     |
| -------------------------------------------------------------------- | ----------------------------- | ---------------------------------------------------------------------------------------------------------- |
| Fluxos de tela não testados em navegador real                        | src/pages/\*.tsx              | sem tempo de preset nesta rodada; QA cobriu lint/typecheck/build apenas                                    |
| Permissões granulares por papel (atendente sem ver financeiro, etc.) | src/App.tsx, gestor_xui.pb.js | próxima rodada                                                                                             |
| Painel Superadmin dedicado                                           | —                             | próxima rodada                                                                                             |
| Subdomínios e personalização                                         | —                             | próxima rodada                                                                                             |
| Financeiro/cobranças                                                 | src/pages/Integrations.tsx    | **aguardando credencial** (Mercado Pago / InfinitePay / PagGP)                                             |
| WhatsApp/Telegram                                                    | src/pages/Integrations.tsx    | **aguardando credencial** (Evolution API / bot token)                                                      |
| IA/CRM/SDR                                                           | src/pages/Integrations.tsx    | **aguardando credencial** de IA no backend                                                                 |
| Sincronização real de contas cliente na API XUI                      | gestor_xui.pb.js              | hook faz login real; a sincronização de contas depende do painel responder (não testada sem servidor real) |

## 7. Versão e commit

- Versão: **v0.0.2** (rodada de continuidade)
- Commit: _gerado no fim desta rodada pelo `commit_changes`_
- Ambiente: **somente preview/desenvolvimento** — nada publicado em produção, conforme instrução do proprietário.
