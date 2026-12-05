import pb from '@/lib/pocketbase/client'
import type { Client, Reseller, Plan, Server, AuditLog } from '@/types/iptv'

export async function getClients(filter = '', sort = '-created'): Promise<Client[]> {
  return await pb.collection('clients').getFullList<Client>({
    filter,
    sort,
  })
}

export async function getClientById(id: string): Promise<Client> {
  return await pb.collection('clients').getOne<Client>(id)
}

export async function getResellers(filter = '', sort = 'username'): Promise<Reseller[]> {
  return await pb.collection('resellers').getFullList<Reseller>({
    filter,
    sort,
  })
}

export async function getPlans(filter = '', sort = 'name'): Promise<Plan[]> {
  return await pb.collection('plans').getFullList<Plan>({
    filter,
    sort,
  })
}

export async function getServers(filter = '', sort = 'name'): Promise<Server[]> {
  return await pb.collection('servers').getFullList<Server>({
    filter,
    sort,
  })
}

export async function getAuditLogs(
  filter = '',
  sort = '-created',
  limit = 50,
): Promise<AuditLog[]> {
  const res = await pb.collection('audit_logs').getList<AuditLog>(1, limit, {
    filter,
    sort,
  })
  return res.items
}

export async function createAuditLog(
  action: string,
  target: string,
  details: string,
  result: 'SUCCESS' | 'FAILED' | 'WARNING' = 'SUCCESS',
) {
  const user = pb.authStore.record
  const author = user ? user.name || user.email || 'Admin' : 'Admin'
  return await pb.collection('audit_logs').create({
    author,
    action,
    target,
    details,
    result,
  })
}
