import pb from '@/lib/pocketbase/client'

export type XuiApiType = 'admin' | 'reseller'

export interface XuiPanel {
  id: string
  name: string
  baseUrl: string
  apiType: XuiApiType
  masterUsername: string
  hasCredentials: boolean
  version: string
  build: string
  status: string
  enabled: boolean
  autoSyncEnabled: boolean
  lastVerifiedAt: string
}

export interface CreateXuiPanel {
  name: string
  baseUrl: string
  apiType: XuiApiType
  masterUsername: string
  apiKey: string
  accessCode: string
}

export interface ConnectionResult {
  success: boolean
  code: string
  verified?: boolean
}

export async function listXuiPanels(): Promise<XuiPanel[]> {

  const response = await pb.send<{
    success: boolean
    data: XuiPanel[]
  }>('/backend/v1/xui/panels', {
    method: 'GET',
    requestKey: null
  })

  if (!response.success || !Array.isArray(response.data)) {
    throw new Error('PANEL_LIST_FAILED')
  }

  return response.data
}

export async function createXuiPanel(
  payload: CreateXuiPanel
) {

  const response = await pb.send<{
    success: boolean
    data: { id: string }
  }>('/backend/v1/xui/panels/create', {
    method: 'POST',
    body: payload,
    requestKey: null
  })

  if (!response.success) {
    throw new Error('PANEL_CREATE_FAILED')
  }

  return response.data
}

const knownErrors = new Set([
  'AUTHENTICATION_REQUIRED',
  'ACCESS_DENIED',
  'INVALID_PANEL_ID',
  'PANEL_NOT_FOUND',
  'PANEL_NOT_AUTHORIZED',
  'DESTINATION_AUTHORIZATION_PENDING',
  'CREDENTIALS_NOT_CONFIGURED',
  'INVALID_CREDENTIAL_REFERENCE',
  'TLS_CERTIFICATE_INVALID',
  'CONNECTION_TIMEOUT',
  'CONNECTION_FAILED',
  'EXECUTION_TIMEOUT',
  'RATE_LIMITED',
  'REDIRECT_BLOCKED',
  'PANEL_ORIGIN_MISMATCH',
  'UNRECOGNIZED_XUI_RESPONSE',
  'INVALID_JSON_RESPONSE',
  'UPSTREAM_HTTP_ERROR',
  'XUI_CONNECTION_REJECTED',
  'XUI_EXECUTION_ERROR'
])

export async function testXuiConnection(
  panelId: string
): Promise<ConnectionResult> {

  try {

    return await pb.send<ConnectionResult>(
      '/backend/v1/xui/panels/test-connection',
      {
        method: 'POST',
        body: { panelId },
        requestKey: null
      }
    )

  } catch (error: unknown) {

    const err = error as {
      status?: number
      response?: { code?: unknown }
      data?: { code?: unknown }
    }

    const code =
      err.response?.code ?? err.data?.code

    if (
      typeof code === 'string' &&
      knownErrors.has(code)
    ) {

      return {
        success: false,
        verified: false,
        code
      }

    }

    return {
      success: false,
      verified: false,
      code: err.status === 401
        ? 'AUTHENTICATION_REQUIRED'
        : 'CONNECTION_FAILED'
    }

  }

}

export interface XuiPreflightResult {
  success: boolean
  code: string
  connectionVerified: boolean
  protocol?: 'http' | 'https'
  encryptedTransport?: boolean
  groupsCount?: number
  groups?: Array<{
    id: string
    name: string
  }>
}

export async function preflightXuiConnection(
  endpoint: string,
  apiKey: string,
  allowHttp: boolean
): Promise<XuiPreflightResult> {

  try {

    return await pb.send<XuiPreflightResult>(
      '/backend/v1/xui/panels/preflight',
      {
        method: 'POST',
        body: {
          endpoint,
          apiKey,
          allowHttp
        },
        requestKey: null
      }
    )

  } catch (error: unknown) {

    const err = error as {
      status?: number
    }

    return {
      success: false,
      connectionVerified: false,
      code: err.status === 401
        ? 'AUTHENTICATION_REQUIRED'
        : err.status === 403
          ? 'ACCESS_DENIED'
          : 'CONNECTION_FAILED'
    }

  }

}


export interface XuiServerConfiguration {
  accessType: 'admin' | 'reseller'
  apiVersion: '1' | '2'
  useProxy: boolean
  displayOrder: number
  visibility: 'active' | 'inactive' | 'hidden'
  timezone: string
  primaryDns: string
  randomDns: string
  defaultPassword: string
  trialTemplate: string
  templateLanguage: string
  billMembershipClients: boolean
  connectionsToDiscount: number
  singleReseller: boolean
  singleResellerId: string
  allowRestreamer: boolean
  allowBulkMigration: boolean
  allowMultiServer: boolean
  maxClientConnections: number
  maxServerClients: number
}

export interface CompleteXuiRegistration
  extends XuiServerConfiguration {
  name: string
  endpoint: string
  apiKey: string
  groupId: string
}

export async function registerCompleteXuiPanel(
  payload: CompleteXuiRegistration
) {
  try {
    const response = await pb.send<{
      success: boolean
      data: { id: string; name: string }
    }>('/backend/v1/xui/panels/create', {
      method: 'POST',
      body: payload,
      requestKey: null
    })

    if (!response.success || !response.data?.id) {
      throw new Error('PANEL_CREATE_FAILED')
    }

    return response.data

  } catch (error: unknown) {

    const err = error as {
      response?: { code?: unknown }
      data?: { code?: unknown }
    }

    const code = err.response?.code ?? err.data?.code

    const allowed = [
      'INVALID_CONFIGURATION',
      'INVALID_ENDPOINT',
      'INVALID_DNS',
      'INVALID_GROUP',
      'GROUP_NOT_CONFIRMED',
      'CONNECTION_NOT_VERIFIED',
      'PROXY_NOT_IMPLEMENTED',
      'DUPLICATE_PANEL'
    ]

    throw new Error(
      typeof code === 'string' && allowed.includes(code)
        ? code
        : 'PANEL_CREATE_FAILED'
    )
  }
}
