import pb from '@/lib/pocketbase/client'

export type XuiDurationUnit =
  | 'minutes'
  | 'hours'
  | 'days'
  | 'months'
  | 'years'

export type XuiPlanStatus =
  | 'active'
  | 'inactive'

export interface XuiRemotePackage {

  id: string

  name: string

  isTrial: boolean | null

  officialCredits: number | string | null

  officialDuration: number | string | null

  officialDurationUnit: string | null

  trialCredits: number | string | null

  trialDuration: number | string | null

  trialDurationUnit: string | null

  maxConnections: number | null

  bouquetIds: string[] | null

}

export interface XuiRemoteBouquet {

  id: string

  name: string

}

export interface XuiCatalogue {

  panelId: string

  packages: XuiRemotePackage[]

  bouquets: XuiRemoteBouquet[]

  loadedAt: number

  bouquetsAvailable: boolean

}

export interface XuiPlanInput {

  planId: string

  panelId: string

  name: string

  remotePackageId: string

  status: XuiPlanStatus

  sortOrder: number

  isTest: boolean

  showQuickTest: boolean

  adultContent: boolean

  price: number

  hasCustomPrice: boolean

  myPrice: number

  credits: number

  connections: number

  durationValue: number

  durationUnit: XuiDurationUnit

  templateText: string

}

export interface XuiCommercialPlan
  extends Omit<XuiPlanInput, 'planId'> {

  id: string

  remotePackageName: string

  executionStatus:
    | 'pending'
    | 'verified'
    | 'blocked'

  catalogueVerifiedAt: string

  created: string

  updated: string

}

interface CatalogueResponse<T> {

  success: boolean

  code: string

  operation: string

  count: number

  records: T[]

}

interface PlanResponse {

  success: boolean

  code: string

  plan: XuiCommercialPlan

}

interface PlanListResponse {

  success: boolean

  code: string

  records: XuiCommercialPlan[]

  count: number

}

const messages: Record<string, string> = {

  AUTHENTICATION_REQUIRED:
    'Sua sessao expirou. Entre novamente.',

  ACCESS_DENIED:
    'Voce nao possui permissao para esta operacao.',

  INVALID_PANEL_ID:
    'Selecione um servidor valido.',

  INVALID_PACKAGE_ID:
    'Selecione um package original do XUI.',

  PACKAGE_NOT_FOUND:
    'O package selecionado nao existe mais no XUI.',

  PLAN_PANEL_IMMUTABLE:
    'O servidor do plano nao pode ser alterado.',

  PACKAGE_ADULT_LABEL_CONFLICT:
    'Este package ja possui outra classificacao de conteudo adulto.',

  PACKAGE_CONNECTION_LIMIT:
    'Quantidade de conexoes superior ao limite do package.',

  QUICK_TEST_REQUIRES_TRIAL:
    'Somente planos de teste podem aparecer no Teste Rapido.',

  XUI_CATALOGUE_UNAVAILABLE:
    'Nao foi possivel consultar o servidor XUI.',

  INCOMPLETE_REMOTE_BOUQUETS:
    'O XUI nao retornou todos os bouquets associados.',

  PANEL_INACTIVE:
    'O servidor selecionado esta inativo.',

  PANEL_CHANGED_DURING_VALIDATION:
    'O servidor foi alterado. Atualize os dados.',

  INVALID_PRICE:
    'Informe um valor valido.',

  INVALID_PRICE_PRECISION:
    'O valor deve possuir no maximo duas casas decimais.',

  INVALID_INTEGER:
    'Verifique os campos numericos.',

  INVALID_TEXT:
    'Verifique os campos de texto.',

  INVALID_DURATION_UNIT:
    'Selecione uma unidade de duracao valida.',

  PLAN_NOT_FOUND:
    'Plano nao encontrado.',

  INVALID_PLAN_STATUS:
    'Situacao do plano invalida.'

}

function errorMessage(error: unknown): string {

  const err = error as {

    status?: number

    response?: { code?: string }

    data?: { code?: string }

    message?: string

  }

  const code =
    err?.response?.code ??
    err?.data?.code ??
    err?.message ??
    ''

  if (messages[code]) {

    return messages[code]

  }

  if (err?.status === 401) {

    return messages.AUTHENTICATION_REQUIRED

  }

  if (err?.status === 403) {

    return messages.ACCESS_DENIED

  }

  return 'Nao foi possivel concluir a operacao.'

}

async function readCatalogue<T>(

  panelId: string,

  operation: 'packages' | 'bouquets' | 'package',

  packageId?: string

): Promise<T[]> {

  const body: Record<string, string> = {

    panelId,

    operation

  }

  if (packageId !== undefined) {

    body.packageId = packageId

  }

  const response =
    await pb.send<CatalogueResponse<T>>(

      '/backend/v1/xui/catalogue',

      {

        method: 'POST',

        body,

        requestKey: null

      }

    )

  if (

    !response.success ||

    response.code !== 'XUI_CATALOGUE_OK' ||

    response.operation !== operation ||

    !Array.isArray(response.records) ||

    response.count !== response.records.length

  ) {

    throw new Error(

      response.code || 'XUI_CATALOGUE_UNAVAILABLE'

    )

  }

  return response.records

}

/*
 * Cache temporario em memoria.
 * Separado por sessao autenticada e servidor.
 * Nenhuma credencial XUI armazenada no navegador.
 */

const cache = new Map<string, XuiCatalogue>()

const CACHE_TTL = 60000

let currentIdentity = ''

function authenticatedScope(panelId: string): string {

  if (!pb.authStore.isValid || !pb.authStore.record?.id) {

    cache.clear()

    currentIdentity = ''

    throw new Error('AUTHENTICATION_REQUIRED')

  }

  const identity = pb.authStore.record.id

  if (identity !== currentIdentity) {

    cache.clear()

    currentIdentity = identity

  }

  return identity + ':' + panelId

}

pb.authStore.onChange(() => {

  cache.clear()

  currentIdentity = ''

})

export function clearXuiCatalogueCache(): void {

  cache.clear()

}

export async function getXuiCatalogue(

  panelId: string,

  force = false

): Promise<XuiCatalogue> {

  try {

    const scope = authenticatedScope(panelId)

    const stored = cache.get(scope)

    if (

      !force &&

      stored &&

      Date.now() - stored.loadedAt < CACHE_TTL

    ) {

      return stored

    }

    const [packages, bouquets] =
      await Promise.allSettled([

        readCatalogue<XuiRemotePackage>(

          panelId,

          'packages'

        ),

        readCatalogue<XuiRemoteBouquet>(

          panelId,

          'bouquets'

        )

      ])

    if (packages.status !== 'fulfilled') {

      throw packages.reason

    }

    if (scope !== authenticatedScope(panelId)) {

      throw new Error('AUTHENTICATION_REQUIRED')

    }

    const result: XuiCatalogue = {

      panelId,

      packages: packages.value,

      bouquets: bouquets.status === 'fulfilled'
        ? bouquets.value
        : [],

      bouquetsAvailable:
        bouquets.status === 'fulfilled',

      loadedAt: Date.now()

    }

    if (result.bouquetsAvailable) {

      if (cache.size >= 100) {

        cache.clear()

      }

      cache.set(scope, result)

    }

    return result

  } catch (error) {

    throw new Error(errorMessage(error))

  }

}

export async function getXuiPackageDetails(

  panelId: string,

  packageId: string

): Promise<XuiRemotePackage> {

  try {

    const records =
      await readCatalogue<XuiRemotePackage>(

        panelId,

        'package',

        packageId

      )

    if (

      records.length !== 1 ||

      records[0].id !== packageId

    ) {

      throw new Error('PACKAGE_NOT_FOUND')

    }

    return records[0]

  } catch (error) {

    throw new Error(errorMessage(error))

  }

}

/*
 * Bouquets somente informativos.
 * Nunca recebe uma selecao manual do usuario.
 */

export function getAssociatedBouquets(

  remotePackage: XuiRemotePackage,

  catalogue: XuiCatalogue

): Array<{ id: string; name: string | null }> {

  if (!Array.isArray(remotePackage.bouquetIds)) {

    return []

  }

  const names = new Map(

    catalogue.bouquets.map(

      row => [row.id, row.name]

    )

  )

  return remotePackage.bouquetIds.map(

    id => ({

      id,

      name: names.get(id) ?? null

    })

  )

}

export async function listXuiCommercialPlans(

  limit = 100,

  offset = 0

): Promise<XuiCommercialPlan[]> {

  try {

    const response =
      await pb.send<PlanListResponse>(

        '/backend/v1/xui/plans',

        {

          method: 'POST',

          body: {

            action: 'list',

            limit,

            offset

          },

          requestKey: null

        }

      )

    if (

      !response.success ||

      response.code !== 'XUI_PLANS_OK' ||

      !Array.isArray(response.records) ||

      response.count !== response.records.length

    ) {

      throw new Error(

        response.code || 'PLAN_LIST_FAILED'

      )

    }

    return response.records

  } catch (error) {

    throw new Error(errorMessage(error))

  }

}

export async function saveXuiCommercialPlan(

  input: XuiPlanInput

): Promise<XuiCommercialPlan> {

  try {

    /*
     * Lista explicita dos campos autorizados.
     * Nao envia bouquets, credenciais ou owner.
     */

    const body = {

      action: 'save',

      planId: input.planId,

      panelId: input.panelId,

      name: input.name,

      remotePackageId: input.remotePackageId,

      status: input.status,

      sortOrder: input.sortOrder,

      isTest: input.isTest,

      showQuickTest:
        input.isTest && input.showQuickTest,

      adultContent: input.adultContent,

      price: input.price,

      hasCustomPrice: input.hasCustomPrice,

      myPrice:
        input.hasCustomPrice ? input.myPrice : 0,

      credits: input.credits,

      connections: input.connections,

      durationValue: input.durationValue,

      durationUnit: input.durationUnit,

      templateText: input.templateText

    }

    const response =
      await pb.send<PlanResponse>(

        '/backend/v1/xui/plans',

        {

          method: 'POST',

          body,

          requestKey: null

        }

      )

    if (

      !response.success ||

      response.code !== 'XUI_PLAN_SAVED' ||

      !response.plan?.id

    ) {

      throw new Error(

        response.code || 'PLAN_SAVE_FAILED'

      )

    }

    clearXuiCatalogueCache()

    return response.plan

  } catch (error) {

    throw new Error(errorMessage(error))

  }

}

export async function deactivateXuiCommercialPlan(

  planId: string

): Promise<XuiCommercialPlan> {

  try {

    const response =
      await pb.send<PlanResponse>(

        '/backend/v1/xui/plans',

        {

          method: 'POST',

          body: {

            action: 'deactivate',

            planId

          },

          requestKey: null

        }

      )

    if (

      !response.success ||

      response.code !== 'XUI_PLAN_DEACTIVATED' ||

      response.plan?.id !== planId

    ) {

      throw new Error(

        response.code || 'PLAN_DEACTIVATE_FAILED'

      )

    }

    return response.plan

  } catch (error) {

    throw new Error(errorMessage(error))

  }

}

export function formatXuiDuration(

  value: number,

  unit: XuiDurationUnit

): string {

  const labels: Record<
    XuiDurationUnit,
    [string, string]
  > = {

    minutes: ['minuto', 'minutos'],

    hours: ['hora', 'horas'],

    days: ['dia', 'dias'],

    months: ['mes', 'meses'],

    years: ['ano', 'anos']

  }

  return `${value} ${labels[unit][value === 1 ? 0 : 1]}`

}
