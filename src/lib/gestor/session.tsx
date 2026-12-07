// Sessão e contexto de empresa (tenant) do Gestor XUI.
import { useEffect, useState, createContext, useContext } from 'react'
import pb from '@/lib/pocketbase/client'
import type { AuthRecord } from 'pocketbase'
import type { Role, RoleModuleMap, Tenant } from './types'
import { resolvePermissions } from './permissions'

export interface SessionUser extends AuthRecord {
  role: string
  tenant_id: string
  credits: number
  name: string
  email: string
}

interface SessionContextValue {
  user: SessionUser | null
  loading: boolean
  /** Permissões do papel do usuário (padrões mesclados com role_permissions salvas). */
  permissions: RoleModuleMap
  /** Dados do tenant logado (personalização: nome, logo, cor). */
  tenant: Tenant | null
  refresh: () => Promise<void>
  refreshTenant: () => Promise<void>
  logout: () => Promise<void>
}

const SessionContext = createContext<SessionContextValue>({
  user: null,
  loading: true,
  permissions: {},
  tenant: null,
  refresh: async () => {},
  refreshTenant: async () => {},
  logout: async () => {},
})

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<SessionUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [permissions, setPermissions] = useState<RoleModuleMap>({})
  const [tenant, setTenant] = useState<Tenant | null>(null)

  const refresh = async () => {
    // Token ausente/inválido vai IMEDIATAMENTE para o login (sem esperar rede):
    // era a causa da rota "/" presa em "Carregando painel…" (PrivateRoute).
    if (!pb.authStore.isValid || !pb.authStore.token) {
      pb.authStore.clear()
      setUser(null)
      setLoading(false)
      return
    }
    try {
      // Token sintaticamente válido: revalida contra o banco. Um token real
      // mas revogado/expirado responde rápido (401) — desloga na hora.
      // Rede que não responde NUNCA prende a tela: timeout de segurança.
      const record = await Promise.race([
        pb.collection('users').authRefresh(),
        new Promise<never>((_, reject) =>
          setTimeout(() => reject(new Error('auth-refresh-timeout')), 8000),
        ),
      ])
      const base = record.record as unknown as SessionUser
      // role/tenant_id são campos HIDDEN na coleção users (0002): nunca chegam
      // no authRefresh. Fonte segura do papel = hook /backend/v1/me (servidor).
      let role = ''
      let tenantId = ''
      let credits = 0
      try {
        const me = (await pb.send('/backend/v1/me', { method: 'GET' })) as {
          success?: boolean
          data?: { role?: string; tenant_id?: string; credits?: number }
        }
        role = String(me?.data?.role || '')
        tenantId = String(me?.data?.tenant_id || '')
        credits = Number(me?.data?.credits || 0)
      } catch {
        /* intentionally ignored */
      }
      setUser({
        ...base,
        role: (role || base.role || '') as SessionUser['role'],
        tenant_id: tenantId || base.tenant_id || '',
        credits: credits || Number(base.credits || 0),
      })
    } catch (_) {
      pb.authStore.clear()
      setUser(null)
    } finally {
      setLoading(false)
    }
  }

  // Permissões do papel + personalização do tenant: lidas direto das coleções
  // reais (listRule de ambas permite leitura a autenticados do mesmo tenant).
  const loadTenantData = async (role: string, tenantId: string) => {
    try {
      const rows = await pb.collection('role_permissions').getFullList({
        filter: "role='" + (role || '') + "'",
      })
      const saved = rows.length > 0 ? (rows[0].permissions as RoleModuleMap) : null
      setPermissions(resolvePermissions(role as Role, saved))
    } catch (_) {
      setPermissions(resolvePermissions(role as Role, null))
    }
    try {
      // tenant_id do usuário é o SLUG (ex.: 'gestorxui'), não o id do registro —
      // getOne(slug) dava 404 e a personalização nunca carregava.
      const t = await pb.collection('tenants').getFirstListItem('tenant_id="' + tenantId + '"')
      setTenant(t as unknown as Tenant)
    } catch (_) {
      setTenant(null)
    }
  }

  useEffect(() => {
    refresh()
    const unsub = pb.authStore.onChange((token) => {
      const valid = Boolean(token)
      setUser(valid ? (pb.authStore.record as unknown as SessionUser) : null)
      setLoading(false)
    })
    return unsub
  }, [])

  // Quando o usuário (papel/tenant) muda, recarrega permissões e tenant.
  // Erros de runtime aqui derrubavam a árvore inteira (tela em branco):
  // qualquer falha inesperada é isolada em estado neutro.
  useEffect(() => {
    let cancelled = false
    if (user && user.tenant_id) {
      loadTenantData(user.role, user.tenant_id).catch(() => {
        if (!cancelled) {
          setPermissions({})
          setTenant(null)
        }
      })
    } else {
      setPermissions({})
      setTenant(null)
    }
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id, user?.role])

  const logout = async () => {
    try {
      pb.authStore.clear()
    } finally {
      setUser(null)
      setPermissions({})
      setTenant(null)
    }
  }

  return (
    <SessionContext.Provider
      value={{
        user,
        loading,
        permissions,
        tenant,
        refresh,
        refreshTenant: () => loadTenantData(user?.role || '', user?.tenant_id || ''),
        logout,
      }}
    >
      {children}
    </SessionContext.Provider>
  )
}

export function useSession() {
  return useContext(SessionContext)
}

export async function login(email: string, password: string) {
  return await pb.collection('users').authWithPassword(email, password)
}

export async function register(
  name: string,
  email: string,
  password: string,
  passwordConfirm: string,
) {
  // Cadastro público: role/tenant indefinidos (admin define papel depois).
  return await pb.collection('users').create({
    name,
    email,
    password,
    passwordConfirm,
    role: '',
    tenant_id: '',
  })
}
