// Camada de acesso a dados do Gestor XUI (PocketBase).
// Nenhum dado fictício: tudo vem das coleções reais via pb.
import pb from '@/lib/pocketbase/client'
import type { RecordModel } from 'pocketbase'
import type {
  AdminSummary,
  AdminTenantView,
  AuditEntry,
  Client,
  CreditPackage,
  Invoice,
  NewClient,
  NewCreditPackage,
  NewInvoice,
  NewPlan,
  NewServer,
  NewTenant,
  NewTenantWithAdmin,
  NewUser,
  Plan,
  Renewal,
  Role,
  RoleModuleMap,
  Server,
  Tenant,
  User,
} from './types'

export async function getMySummary(): Promise<AdminSummary> {
  const res = (await pb.send('/backend/v1/dashboard/summary', {})) as {
    data?: AdminSummary & { role?: string }
  }
  if (res && typeof res === 'object' && 'data' in res && res.data) {
    // O hook devolve também o papel (role é campo hidden em users);
    // sincroniza o authStore para badges/sidebar mostrarem o papel real.
    const role = res.data.role
    if (role) {
      const rec = pb.authStore.record as unknown as RecordModel & { role?: string }
      if (rec && rec.id && rec.role !== role) {
        pb.authStore.save(pb.authStore.token, { ...rec, role } as RecordModel)
      }
    }
    return res.data
  }
  return res as unknown as AdminSummary
}

/** Papel/tenant reais do usuário logado (hook /backend/v1/me — role é hidden em users). */
export async function getMe(): Promise<{
  id: string
  name: string
  email: string
  role: string
  tenant_id: string
  credits: number
}> {
  const res = (await pb.send('/backend/v1/me', { method: 'GET' })) as {
    success?: boolean
    data?: {
      id: string
      name: string
      email: string
      role: string
      tenant_id: string
      credits: number
    }
  }
  if (res && res.data) return res.data
  throw new Error('Resposta inesperada do servidor ao carregar o papel do usuário')
}

export async function listTenants(): Promise<Tenant[]> {
  return await pb.collection('tenants').getFullList({ sort: 'name' })
}

export async function createTenant(data: NewTenant): Promise<Tenant> {
  return await pb.collection('tenants').create(data)
}

export async function listUsers(): Promise<User[]> {
  return await pb.collection('users').getFullList({ sort: '-created' })
}

export async function createUser(data: NewUser): Promise<User> {
  return await pb.collection('users').create(data)
}

export async function updateUser(id: string, data: Partial<NewUser>): Promise<User> {
  return await pb.collection('users').update(id, data)
}

export async function listClients(): Promise<Client[]> {
  return await pb
    .collection('clients')
    .getFullList({ sort: '-created', expand: 'plan_id,server_id,reseller_id' })
}

export async function createClient(data: NewClient): Promise<Client> {
  return await pb.collection('clients').create(data)
}

export async function updateClient(id: string, data: Partial<NewClient>): Promise<Client> {
  return await pb.collection('clients').update(id, data)
}

export async function deleteClient(id: string): Promise<void> {
  await pb.collection('clients').delete(id)
}

export async function listServers(): Promise<Server[]> {
  return await pb.collection('xui_servers').getFullList({ sort: 'display_order,name' })
}

export async function createServer(data: NewServer): Promise<Server> {
  return await pb.collection('xui_servers').create(data)
}

export async function updateServer(id: string, data: Partial<NewServer>): Promise<Server> {
  return await pb.collection('xui_servers').update(id, data)
}

export async function deleteServer(id: string): Promise<void> {
  await pb.collection('xui_servers').delete(id)
}

export async function testServerConnection(
  id: string,
): Promise<{ success: boolean; status?: string; message: string; code?: string }> {
  return (await pb.send('/backend/v1/xui/servers/' + id + '/test', { method: 'POST' })) as {
    success: boolean
    status?: string
    message: string
    code?: string
  }
}

// ─── Sincronização e importações reais do painel XUI ─────────────────────────

export interface SyncResult {
  success: boolean
  message: string
  code?: string
  data?: { status?: string; inbounds?: number; totalClients?: number }
}

export async function syncServer(id: string): Promise<SyncResult> {
  return (await pb.send('/backend/v1/xui/servers/' + id + '/sync', {
    method: 'POST',
  })) as SyncResult
}

export interface ImportClientsBatch {
  success: boolean
  message: string
  code?: string
  data?: {
    total: number
    offset: number
    nextOffset: number
    hasMore: boolean
    processedThisBatch: number
    created: number
    updated: number
    errors: string[]
  }
}

/** Uma chamada = um lote real processado no painel; o frontend repete até hasMore=false. */
export async function importClientsBatch(
  id: string,
  offset: number,
  limit: number,
  resellerId: string,
): Promise<ImportClientsBatch> {
  return (await pb.send('/backend/v1/xui/servers/' + id + '/import-clients', {
    method: 'POST',
    body: { offset: offset, limit: limit, resellerId: resellerId },
  })) as ImportClientsBatch
}

export interface ImportResellersResult {
  success: boolean
  message: string
  data?: { created: number; skipped: number; passwords: Record<string, string> }
}

export async function importResellers(id: string): Promise<ImportResellersResult> {
  return (await pb.send('/backend/v1/xui/servers/' + id + '/import-resellers', {
    method: 'POST',
  })) as ImportResellersResult
}

export async function importPlans(id: string): Promise<{ success: boolean; message: string }> {
  return (await pb.send('/backend/v1/xui/servers/' + id + '/import-plans', {
    method: 'POST',
  })) as { success: boolean; message: string }
}

export async function generateTrial(
  id: string,
): Promise<{ success: boolean; message: string; data?: { trialUser: string } }> {
  return (await pb.send('/backend/v1/xui/servers/' + id + '/generate-trial', {
    method: 'POST',
  })) as { success: boolean; message: string; data?: { trialUser: string } }
}

export async function renewRemote(
  id: string,
  remoteId: string,
  days: number,
): Promise<{ success: boolean; message: string }> {
  return (await pb.send('/backend/v1/xui/servers/' + id + '/renew-remote', {
    method: 'POST',
    body: { remoteId, days },
  })) as { success: boolean; message: string }
}

export async function listPlans(): Promise<Plan[]> {
  return await pb
    .collection('plans')
    .getFullList({ sort: 'display_order,name', expand: 'server_id' })
}

export async function createPlan(data: NewPlan): Promise<Plan> {
  return await pb.collection('plans').create(data)
}

export async function updatePlan(id: string, data: Partial<NewPlan>): Promise<Plan> {
  return await pb.collection('plans').update(id, data)
}

export async function deletePlan(id: string): Promise<void> {
  await pb.collection('plans').delete(id)
}

export async function listPackages(): Promise<CreditPackage[]> {
  return await pb.collection('credit_packages').getFullList({ sort: 'display_order,name' })
}

export async function createPackage(data: NewCreditPackage): Promise<CreditPackage> {
  return await pb.collection('credit_packages').create(data)
}

export async function updatePackage(
  id: string,
  data: Partial<NewCreditPackage>,
): Promise<CreditPackage> {
  return await pb.collection('credit_packages').update(id, data)
}

export async function deletePackage(id: string): Promise<void> {
  await pb.collection('credit_packages').delete(id)
}

export async function applyRenewal(
  clientId: string,
  planId: string,
): Promise<{
  success: boolean
  data?: { validUntil: string; daysAdded: number; creditsSpent: number }
  message?: string
}> {
  return (await pb.send('/backend/v1/renewals/apply', {
    method: 'POST',
    body: { clientId, planId },
  })) as {
    success: boolean
    data?: { validUntil: string; daysAdded: number; creditsSpent: number }
    message?: string
  }
}

export async function listRenewals(): Promise<Renewal[]> {
  return await pb
    .collection('renewals')
    .getFullList({ sort: '-created', expand: 'client_id,plan_id,performed_by' })
}

export async function listAudit(): Promise<AuditEntry[]> {
  return await pb.collection('audit_log').getFullList({ sort: '-created', expand: 'actor_id' })
}

export async function listNotices(): Promise<RecordModel[]> {
  return await pb.collection('notices').getFullList({ sort: '-created' })
}

export async function createNotice(data: {
  tenant_id: string
  title: string
  body?: string
  kind?: string
}): Promise<RecordModel> {
  return await pb.collection('notices').create(data)
}

// ─── Financeiro (coleção invoices, migração 0003) ────────────────────────────

export async function listInvoices(): Promise<Invoice[]> {
  return await pb
    .collection('invoices')
    .getFullList({ sort: '-created', expand: 'client_id,created_by' })
}

export async function createInvoice(data: NewInvoice): Promise<Invoice> {
  // Hook: POST /backend/v1/invoices — bind camelCase (dueDate/clientId) e responde
  // { success, data: { id, status } }; o registro gravado vem da coleção invoices.
  const res = (await pb.send('/backend/v1/invoices', {
    method: 'POST',
    body: {
      description: data.description,
      amount: data.amount,
      dueDate: data.due_date || '',
      clientId: data.client_id || '',
      notes: data.notes || '',
    },
  })) as { success?: boolean; data?: { id?: string; status?: string } }
  const newId = res?.data?.id
  if (!newId) throw new Error('Servidor não retornou o id da cobrança criada')
  return (await pb.collection('invoices').getOne(newId, {
    expand: 'client_id,created_by',
  })) as Invoice
}

/** Baixa de pagamento: status real via hook (audita a ação). */
export async function payInvoice(id: string): Promise<void> {
  await pb.send('/backend/v1/invoices/' + id + '/pay', { method: 'POST' })
}

export async function cancelInvoice(id: string): Promise<void> {
  await pb.send('/backend/v1/invoices/' + id + '/cancel', { method: 'POST' })
}

// ─── Permissões granulares (coleção role_permissions) ────────────────────────

/** Mapa papel → módulos liberados, como devolve GET /backend/v1/permissions. */
export type RolePermissionMap = Record<string, RoleModuleMap>

export async function listRolePermissions(): Promise<RolePermissionMap> {
  const res = (await pb.send('/backend/v1/permissions', { method: 'GET' })) as {
    success?: boolean
    data?: RolePermissionMap
  }
  return res?.data ?? {}
}

export async function saveRolePermissions(
  role: Role,
  permissions: RoleModuleMap,
): Promise<RoleModuleMap> {
  // Hook: POST /backend/v1/permissions — body { role, permissions } onde
  // permissions é STRING JSON (DynamicModel bind).
  const res = (await pb.send('/backend/v1/permissions', {
    method: 'POST',
    body: { role, permissions: JSON.stringify(permissions) },
  })) as { success?: boolean; data?: { role: string; permissions: RoleModuleMap } }
  return res?.data?.permissions ?? permissions
}

// ─── Superadmin: visão multiempresa + cadastro automático de empresa ─────────

/** Gera uma senha inicial forte para o admin da empresa (exibida uma única vez). */
function generateAdminPassword(): string {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
  let out = ''
  for (let i = 0; i < 12; i++) {
    out += alphabet[Math.floor(Math.random() * alphabet.length)]
  }
  return out
}

export async function listAllTenants(): Promise<AdminTenantView[]> {
  const res = (await pb.send('/backend/v1/admin/tenants', { method: 'GET' })) as {
    success?: boolean
    data?: AdminTenantView[]
  }
  if (res && typeof res === 'object' && Array.isArray(res.data)) return res.data
  return []
}

/** Resultado real do POST /backend/v1/admin/tenants (hook gestor_financeiro). */
export interface CreatedTenantWithAdmin {
  id: string
  tenant_id: string
  name: string
  owner_email: string
  password: string
}

export async function createTenantWithAdmin(
  data: NewTenantWithAdmin,
): Promise<CreatedTenantWithAdmin> {
  // Hook exige ownerPassword (mín. 8 chars) — gerada aqui e exibida uma única vez.
  const payload = {
    name: data.name,
    ownerName: data.owner_name,
    ownerEmail: data.owner_email,
    ownerPassword: data.owner_password || generateAdminPassword(),
    subdomain: data.subdomain || '',
    primaryColor: data.primary_color || '',
  }
  const res = (await pb.send('/backend/v1/admin/tenants', {
    method: 'POST',
    body: payload,
  })) as { success?: boolean; data?: CreatedTenantWithAdmin }
  if (res && res.data) {
    return { ...res.data, owner_email: payload.ownerEmail, password: payload.ownerPassword }
  }
  throw new Error('Resposta inesperada do servidor ao criar empresa')
}

// ─── Personalização do tenant (aplicada no layout) ───────────────────────────

export async function updateTenantBranding(data: {
  name?: string
  primary_color?: string
  logo_url?: string
  subdomain?: string
}): Promise<{ name: string; primary_color: string; logo_url: string; subdomain: string }> {
  // Hook: PATCH /backend/v1/tenant/branding — bind camelCase (primaryColor/logoUrl).
  const res = (await pb.send('/backend/v1/tenant/branding', {
    method: 'PATCH',
    body: {
      name: data.name || '',
      primaryColor: data.primary_color || '',
      logoUrl: data.logo_url || '',
      subdomain: data.subdomain || '',
    },
  })) as {
    success?: boolean
    data?: { name: string; primary_color: string; logo_url: string; subdomain: string }
  }
  if (res && res.data) return res.data
  throw new Error('Resposta inesperada do servidor ao salvar personalização')
}
