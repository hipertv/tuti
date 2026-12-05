export interface Settings {
  id: string
  sigma_api_url: string
  sigma_api_key: string
  sigma_panel_token: string
  sigma_domain: string
  sigma_master_user: string
  sigma_password?: string
  sigma_auth_mode: 'token' | 'credentials'
  mp_access_token: string
  mp_public_key: string
  last_sync_at: string
  sync_status: string
  sync_last_error?: string
  auto_sync_enabled?: boolean
  auto_sync_interval_minutes?: number
  created: string
  updated: string
}

export interface Client {
  id: string
  sigma_id: string
  username: string
  password?: string
  name: string
  email: string
  whatsapp: string
  telegram: string
  notes: string
  plan_id: string
  plan_name: string
  server_id: string
  server_name: string
  reseller_username: string
  is_direct: boolean
  status: 'ACTIVE' | 'EXPIRED' | 'BLOCKED' | 'TRIAL' | 'INACTIVE'
  expires_at: string
  connections: number
  is_trial: boolean
  plan_price: number
  last_sync_at: string
  sigma_removed?: boolean
  created: string
  updated: string
}

export interface Reseller {
  id: string
  sigma_id: string
  username: string
  name: string
  parent_username: string
  role: string
  status: 'ACTIVE' | 'BLOCKED' | 'INACTIVE'
  credits: number
  is_direct: boolean
  is_membership: boolean
  membership_type: 'FIXED' | 'PER_ACTIVE_CUSTOMER' | 'NONE'
  membership_cost: number
  membership_recurrence: string
  membership_due_day: number
  contact_email: string
  contact_whatsapp: string
  notes: string
  sigma_removed?: boolean
  created: string
  updated: string
}

export interface Plan {
  id: string
  sigma_id: string
  name: string
  server_id: string
  server_name: string
  duration_days: number
  connections: number
  price: number
  plan_price_raw: string
  credits: number
  is_active: boolean
  sigma_removed?: boolean
  created: string
  updated: string
}

export interface Server {
  id: string
  sigma_id: string
  name: string
  type: string
  is_online: boolean
  online_connections: number
  notes: string
  sigma_removed?: boolean
  created: string
  updated: string
}

export interface Invoice {
  id: string
  invoice_number: string
  target_type: 'client' | 'reseller'
  client_id?: string
  client_username?: string
  client_name?: string
  reseller_id?: string
  reseller_username?: string
  plan_id?: string
  plan_name?: string
  amount: number
  due_date: string
  status: 'PENDING' | 'PAID' | 'OVERDUE' | 'CANCELED'
  pix_qr_code?: string
  pix_copy_paste?: string
  mp_payment_id?: string
  paid_at?: string
  renewed_at?: string
  renewal_status?: string
  renewal_notes?: string
  created: string
  updated: string
}

export interface Payment {
  id: string
  invoice_id: string
  amount: number
  fee: number
  net_amount: number
  payment_method: string
  gateway_id?: string
  confirmed_at: string
  payer_name?: string
  payer_document?: string
  created: string
  updated: string
}

export interface Expense {
  id: string
  supplier: string
  category: string
  amount: number
  due_date: string
  status: 'PENDING' | 'PAID'
  paid_at?: string
  recurrence: 'NONE' | 'MONTHLY' | 'ANNUAL'
  notes?: string
  created: string
  updated: string
}

export interface AuditLog {
  id: string
  author: string
  action: string
  target: string
  before_data?: string
  after_data?: string
  result: 'SUCCESS' | 'FAILED' | 'WARNING'
  ip_address?: string
  details?: string
  created: string
  updated: string
}
