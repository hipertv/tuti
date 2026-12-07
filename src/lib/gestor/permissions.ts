// Permissões granulares por papel — espelham a coleção role_permissions (0003).
// O hook PocketBase checa as mesmas permissões server-side; aqui são usadas
// para filtrar a navegação e as telas no frontend.
import { ROLE_MODULES, type Role, type RoleModuleMap } from './types'

/** Papéis que aparecem no mapa de permissões (o hook /backend/v1/permissions devolve estes 4). */
export const PERMISSION_ROLES = ['superadmin', 'admin', 'reseller', 'support'] as const

/** Padrões quando um papel ainda não tem linha em role_permissions. */
export const DEFAULT_ROLE_PERMISSIONS: Record<(typeof PERMISSION_ROLES)[number], RoleModuleMap> = {
  superadmin: Object.fromEntries(ROLE_MODULES.map((m) => [m, true])),
  admin: Object.fromEntries(
    ROLE_MODULES.filter((m) => m !== 'settings').map((m) => [m, true]),
  ) as RoleModuleMap,
  reseller: Object.fromEntries(
    ['dashboard', 'clients', 'plans', 'finance'].map((m) => [m, true]),
  ) as RoleModuleMap,
  support: Object.fromEntries(['dashboard', 'clients'].map((m) => [m, true])) as RoleModuleMap,
}

/** Rótulos legíveis dos módulos (navegação + tela de configurações). */
export const MODULE_LABELS: Record<string, string> = {
  dashboard: 'Dashboard',
  clients: 'Clientes',
  resellers: 'Revendedores',
  servers: 'Servidores XUI',
  plans: 'Planos e pacotes',
  finance: 'Financeiro',
  integrations: 'Integrações',
  audit: 'Auditoria',
  settings: 'Configurações',
}

/** Papéis editáveis na tela de permissões (superadmin tem acesso total fixo). */
export const EDITABLE_ROLES: Role[] = ['admin', 'reseller', 'support']

export function roleLabel(role?: Role | string): string {
  switch (role) {
    case 'superadmin':
      return 'Superadmin'
    case 'admin':
      return 'Administrador'
    case 'reseller':
      return 'Revendedor'
    case 'support':
      return 'Atendente'
    default:
      return '—'
  }
}

/** Mescla as permissões salvas com os padrões (módulos novos ficam liberados p/ superadmin). */
export function resolvePermissions(
  role: Role | undefined,
  saved: RoleModuleMap | null | undefined,
): RoleModuleMap {
  const base =
    (role && role in DEFAULT_ROLE_PERMISSIONS
      ? DEFAULT_ROLE_PERMISSIONS[role as (typeof PERMISSION_ROLES)[number]]
      : undefined) ?? {}
  if (!saved || typeof saved !== 'object') return base
  return { ...base, ...saved }
}

export function canModule(
  role: Role | undefined,
  module: string,
  saved: RoleModuleMap | null | undefined,
): boolean {
  if (role === 'superadmin') return true
  return Boolean(resolvePermissions(role, saved)[module])
}
