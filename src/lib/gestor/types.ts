// Tipos de domínio do Gestor XUI — espelham os nomes de campo das coleções
// PocketBase criadas na migração 0002 (snake_case, como chegam do banco).

export type Role = 'superadmin' | 'admin' | 'reseller' | 'support' | ''

/** Registro autenticado da coleção users. */
export interface UserProfile {
  id: string
  email: string
  name: string
  role: Role
  tenant_id: string
  credits: number
  credit_limit: number
  whatsapp: string
  telegram: string
}

export type User = UserProfile

export interface Tenant {
  id: string
  tenant_id: string
  name: string
  owner_name: string
  owner_email: string
  active: boolean
  subdomain: string
  custom_domain: string
  primary_color: string
  logo_url: string
}

export type NewTenant = Partial<Omit<Tenant, 'id'>>

export interface XuiServer {
  id: string
  tenant_id: string
  name: string
  api_url: string
  api_type: string
  master_username: string
  status: 'online' | 'offline' | 'checking' | 'unknown'
  commercial_status: 'active' | 'inactive' | 'hidden'
  enabled: boolean
  auto_sync_enabled: boolean
  api_key_set?: boolean
  master_password_set?: boolean
  display_order: number
  timezone: string
  group_name: string
  primary_dns: string
  random_dns: string
  trial_template: string
  template_language: string
  last_sync_at: string
  last_check_at: string
  remote_id?: string
}

export type Server = XuiServer

export type NewServer = Partial<Omit<XuiServer, 'id'>> & {
  api_key?: string
  master_password?: string
}

export interface Plan {
  id: string
  tenant_id: string
  name: string
  description: string
  duration_days: number
  price: number
  reseller_price: number
  kind: 'default' | 'trial' | 'monthly'
  connections: string
  active: boolean
  display_order: number
  server_id: string
  expand?: { server_id?: XuiServer }
}

/** Payload de criação/edição de plano: campo connections é select ('1'..'5') e server_id anulável. */
export type NewPlan = Partial<Omit<Plan, 'id' | 'expand' | 'server_id' | 'connections'>> & {
  server_id?: string | null
  connections?: string
}

/** Payload de criação/edição de usuário (coleção users). */
export type NewUser = {
  name?: string
  email?: string
  password?: string
  passwordConfirm?: string
  role?: Role
  credits?: number
  credit_limit?: number
  whatsapp?: string
  telegram?: string
  tenant_id?: string
}

export interface CreditPackage {
  id: string
  tenant_id: string
  name: string
  credits: number
  price: number
  active: boolean
  display_order: number
}

export type NewCreditPackage = Partial<Omit<CreditPackage, 'id'>>

export interface Client {
  id: string
  tenant_id: string
  name: string
  username: string
  whatsapp: string
  email: string
  telegram: string
  price: number
  expires_at: string
  status: 'active' | 'expired' | 'suspended' | 'trial'
  is_trial: boolean
  max_connections: number
  notes: string
  owner_id: string
  reseller_id: string
  server_id: string
  plan_id: string
  remote_id: string
  expand?: { plan_id?: Plan; server_id?: XuiServer; reseller_id?: UserProfile }
}

/** Payload de criação/edição de cliente: campos parciais, relações e datas anuláveis. */
export type NewClient = Partial<
  Omit<Client, 'id' | 'expand' | 'server_id' | 'plan_id' | 'expires_at'>
> & {
  password?: string
  server_id?: string | null
  plan_id?: string | null
  expires_at?: string | null
}

export interface Renewal {
  id: string
  tenant_id: string
  client_id: string
  plan_id: string
  performed_by: string
  credits_spent: number
  days_added: number
  valid_until: string
  status: 'applied' | 'failed'
  notes: string
  created: string
  expand?: { client_id?: Client; plan_id?: Plan; performed_by?: UserProfile }
}

export interface Invoice {
  id: string
  tenant_id: string
  description: string
  amount: number
  status: 'pending' | 'paid' | 'overdue' | 'canceled'
  due_date: string
  paid_at: string
  notes: string
  client_id: string
  renewal_id: string
  created_by: string
  created: string
  updated: string
  expand?: { client_id?: Client; created_by?: UserProfile }
}

export type NewInvoice = {
  description: string
  amount: number
  due_date?: string
  notes?: string
  client_id?: string
}

export interface FinanceTotals {
  pending: { count: number; amount: number }
  paid: { count: number; amount: number }
  overdue: { count: number; amount: number }
  canceled: { count: number; amount: number }
}

/** Mapa módulo → liberado, salvo em role_permissions.permissions. */
export type RoleModuleMap = Record<string, boolean>

export const ROLE_MODULES = [
  'dashboard',
  'clients',
  'resellers',
  'servers',
  'plans',
  'finance',
  'integrations',
  'audit',
  'settings',
] as const

export interface AuditEntry {
  id: string
  tenant_id: string
  actor_id: string
  action: string
  entity: string
  entity_id: string
  details: Record<string, unknown>
  ip: string
  created: string
  expand?: { actor_id?: UserProfile }
}

/** Resumo do dashboard — formato exato devolvido pelo hook /backend/v1/dashboard/summary. */
export interface DashboardSummary {
  clients: number
  resellers: number
  servers: number
  plans: number
  packages: number
  renewals: number
  creditsInTenant: number
  revenue: number
  expired: number
  expiringSoon: number
}

export type AdminSummary = DashboardSummary

/** Permissões granulares de um papel — coleção role_permissions. */
export interface RolePermissions {
  id: string
  tenant_id: string
  role: Role
  permissions: RoleModuleMap
  updated: string
}

/** Linha devolvida por GET /backend/v1/admin/tenants (hook gestor_financeiro). */
export interface AdminTenantView {
  id: string
  tenant_id: string
  name: string
  owner_name: string
  owner_email: string
  active: boolean
  subdomain: string
  primary_color: string
  logo_url: string
  users: number
  clients: number
  invoicesPending: number
  created: string
}

/** Payload do cadastro automático de empresa (superadmin): bind camelCase do hook. */
export interface NewTenantWithAdmin {
  name: string
  owner_name: string
  owner_email: string
  /** Mín. 8 caracteres — exigido pelo hook; se ausente, o frontend gera uma. */
  owner_password?: string
  subdomain?: string
  primary_color?: string
}
