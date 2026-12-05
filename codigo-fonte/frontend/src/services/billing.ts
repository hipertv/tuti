import pb from '@/lib/pocketbase/client'
import type { Invoice, Payment, Expense } from '@/types/iptv'

export interface CreateInvoicePayload {
  target_type: 'client' | 'reseller'
  target_id: string
  amount: number
  due_date: string
  plan_id?: string
  plan_name?: string
}

export async function createInvoice(payload: CreateInvoicePayload) {
  return await pb.send<{
    success: boolean
    message: string
    invoice: Invoice
  }>('/backend/v1/billing/create-invoice', {
    method: 'POST',
    body: payload,
  })
}

export async function confirmAndRenewInvoice(invoiceId: string) {
  return await pb.send<{
    success: boolean
    message: string
    already_renewed?: boolean
    invoice: Invoice
  }>('/backend/v1/billing/confirm-and-renew', {
    method: 'POST',
    body: { invoice_id: invoiceId },
  })
}

export async function getInvoices(filter = '', sort = '-created'): Promise<Invoice[]> {
  const result = await pb.collection('invoices').getFullList<Invoice>({
    filter,
    sort,
  })
  return result
}

export async function getPayments(filter = '', sort = '-confirmed_at'): Promise<Payment[]> {
  const result = await pb.collection('payments').getFullList<Payment>({
    filter,
    sort,
  })
  return result
}

export async function getExpenses(filter = '', sort = '-due_date'): Promise<Expense[]> {
  const result = await pb.collection('expenses').getFullList<Expense>({
    filter,
    sort,
  })
  return result
}

export async function createExpense(data: Partial<Expense>): Promise<Expense> {
  return await pb.collection('expenses').create<Expense>(data)
}

export async function updateExpense(id: string, data: Partial<Expense>): Promise<Expense> {
  return await pb.collection('expenses').update<Expense>(id, data)
}

export async function deleteExpense(id: string): Promise<boolean> {
  return await pb.collection('expenses').delete(id)
}
