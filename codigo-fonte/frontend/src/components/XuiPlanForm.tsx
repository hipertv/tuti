import {
  useState,
  useEffect,
  useRef,
  type FormEvent
} from 'react'

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription
} from '@/components/ui/dialog'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'

import {
  Package,
  Server,
  Layers,
  Loader2,
  RefreshCw,
  Save,
  ShieldCheck,
  AlertCircle
} from 'lucide-react'

import { toast } from 'sonner'

import type { XuiPanel } from '@/services/xui'

import {
  getXuiCatalogue,
  getXuiPackageDetails,
  getAssociatedBouquets,
  saveXuiCommercialPlan,
  type XuiCatalogue,
  type XuiPlanInput,
  type XuiCommercialPlan,
  type XuiRemotePackage,
  type XuiDurationUnit
} from '@/services/xuiPlans'

interface Props {

  open: boolean

  onOpenChange: (open: boolean) => void

  panels: XuiPanel[]

  editing: XuiCommercialPlan | null

  onSaved: (plan: XuiCommercialPlan) => void

}

const selectClass =
  'flex h-10 w-full rounded-xl border border-input ' +
  'bg-background px-3 py-2 text-sm ' +
  'focus-visible:outline-none focus-visible:ring-2 ' +
  'focus-visible:ring-ring disabled:opacity-50'

const units: Array<{
  value: XuiDurationUnit
  label: string
}> = [

  { value: 'minutes', label: 'Minutos' },

  { value: 'hours', label: 'Horas' },

  { value: 'days', label: 'Dias' },

  { value: 'months', label: 'Meses' },

  { value: 'years', label: 'Anos' }

]

function initialPlan(
  editing: XuiCommercialPlan | null
): XuiPlanInput {

  if (editing) {

    return {

      planId: editing.id,

      panelId: editing.panelId,

      name: editing.name,

      remotePackageId:
        editing.remotePackageId,

      status: editing.status,

      sortOrder: editing.sortOrder,

      isTest: editing.isTest,

      showQuickTest:
        editing.showQuickTest,

      adultContent:
        editing.adultContent,

      price: editing.price,

      hasCustomPrice:
        editing.hasCustomPrice,

      myPrice: editing.myPrice,

      credits: editing.credits,

      connections: editing.connections,

      durationValue:
        editing.durationValue,

      durationUnit:
        editing.durationUnit,

      templateText:
        editing.templateText

    }

  }

  return {

    planId: '',

    panelId: '',

    name: '',

    remotePackageId: '',

    status: 'active',

    sortOrder: 0,

    isTest: false,

    showQuickTest: false,

    adultContent: false,

    price: 0,

    hasCustomPrice: false,

    myPrice: 0,

    credits: 1,

    connections: 1,

    durationValue: 1,

    durationUnit: 'months',

    templateText: ''

  }

}

function ToggleField({

  label,

  description,

  checked,

  disabled,

  onChange

}: {

  label: string

  description: string

  checked: boolean

  disabled?: boolean

  onChange: (value: boolean) => void

}) {

  return (

    <label className="flex items-center justify-between gap-4 rounded-xl border border-border/70 p-3">

      <span className="min-w-0 space-y-1">

        <span className="block text-sm font-medium">

          {label}

        </span>

        <span className="block text-xs text-muted-foreground">

          {description}

        </span>

      </span>

      <Switch

        checked={checked}

        disabled={disabled}

        onCheckedChange={onChange}

      />

    </label>

  )

}

export default function XuiPlanForm({

  open,

  onOpenChange,

  panels,

  editing,

  onSaved

}: Props) {

  const [form, setForm] =
    useState<XuiPlanInput>(
      initialPlan(null)
    )

  const [catalogue, setCatalogue] =
    useState<XuiCatalogue | null>(null)

  const [details, setDetails] =
    useState<XuiRemotePackage | null>(null)

  const [loading, setLoading] =
    useState(false)

  const [loadingDetails, setLoadingDetails] =
    useState(false)

  const [saving, setSaving] =
    useState(false)

  const [error, setError] =
    useState('')

  const [detailError, setDetailError] =
    useState('')

  const [adultConfirmed, setAdultConfirmed] =
    useState(false)

  const [priceText, setPriceText] =
    useState('')

  const [myPriceText, setMyPriceText] =
    useState('')

  const catalogueSequence = useRef(0)
  const detailSequence = useRef(0)
  const saveLock = useRef(false)

  function patch<K extends keyof XuiPlanInput>(
    key: K,
    value: XuiPlanInput[K]
  ) {

    setForm(current => ({

      ...current,

      [key]: value

    }))

  }

  async function loadCatalogue(

    panelId: string,

    force = false

  ) {

    const sequence =
      ++catalogueSequence.current

    ++detailSequence.current

    setCatalogue(null)

    setDetails(null)

    setLoadingDetails(false)

    setDetailError('')

    setError('')

    if (!panelId) {

      setLoading(false)

      return

    }

    setLoading(true)

    try {

      const result =
        await getXuiCatalogue(
          panelId,
          force
        )

      if (
        sequence !==
        catalogueSequence.current
      ) return

      setCatalogue(result)

    } catch (err: unknown) {

      if (
        sequence !==
        catalogueSequence.current
      ) return

      setError(

        err instanceof Error
          ? err.message
          : 'Falha ao consultar o XUI.'

      )

    } finally {

      if (
        sequence ===
        catalogueSequence.current
      ) {

        setLoading(false)

      }

    }

  }

  useEffect(() => {

    if (!open) {

      ++catalogueSequence.current

      ++detailSequence.current

      return

    }

    const next = initialPlan(editing)

    setForm(next)

    setAdultConfirmed(Boolean(editing))

    setPriceText(
      editing ? String(editing.price) : ''
    )

    setMyPriceText(
      editing?.hasCustomPrice
        ? String(editing.myPrice)
        : ''
    )

    void loadCatalogue(next.panelId)

    return () => {

      ++catalogueSequence.current

      ++detailSequence.current

    }

  }, [open, editing])

  const selectedPackage =
    catalogue?.panelId === form.panelId
      ? catalogue.packages.find(

          item =>
            item.id === form.remotePackageId

        )
      : undefined

  useEffect(() => {

    const sequence =
      ++detailSequence.current

    setDetails(null)

    setDetailError('')

    setLoadingDetails(false)

    if (
      !open ||
      !selectedPackage ||
      selectedPackage.bouquetIds !== null
    ) return

    setLoadingDetails(true)

    void getXuiPackageDetails(

      form.panelId,

      selectedPackage.id

    ).then(result => {

      if (
        sequence === detailSequence.current
      ) {

        setDetails(result)

      }

    }).catch((err: unknown) => {

      if (
        sequence === detailSequence.current
      ) {

        setDetailError(

          err instanceof Error
            ? err.message
            : 'Detalhes indisponiveis.'

        )

      }

    }).finally(() => {

      if (
        sequence === detailSequence.current
      ) {

        setLoadingDetails(false)

      }

    })

    return () => {

      ++detailSequence.current

    }

  }, [open, selectedPackage, form.panelId])

  const remotePackage =
    details?.id === selectedPackage?.id
      ? details ?? selectedPackage
      : selectedPackage

  const bouquets =
    remotePackage && catalogue
      ? getAssociatedBouquets(
          remotePackage,
          catalogue
        )
      : []

  const catalogueComplete = Boolean(

    selectedPackage &&

    remotePackage &&

    catalogue?.bouquetsAvailable &&

    Array.isArray(
      remotePackage.bouquetIds
    ) &&

    bouquets.every(
      item => item.name !== null
    ) &&

    !loading &&

    !loadingDetails

  )

  function changePanel(panelId: string) {

    setForm(current => ({

      ...current,

      panelId,

      remotePackageId: ''

    }))

    setAdultConfirmed(false)

    void loadCatalogue(panelId)

  }

  function changePackage(packageId: string) {

    patch('remotePackageId', packageId)

    setAdultConfirmed(false)

  }

  function parseMoney(
    raw: string,
    required: boolean
  ): number {

    const normalized =
      raw.trim().replace(',', '.')

    if (!normalized && !required) {

      return 0

    }

    if (
      !/^\d+(?:\.\d{1,2})?$/.test(
        normalized
      )
    ) {

      throw new Error(
        'Informe um valor monetario valido.'
      )

    }

    const amount = Number(normalized)

    if (
      !Number.isFinite(amount) ||
      amount < 0 ||
      amount > 1000000
    ) {

      throw new Error(
        'Valor monetario fora do limite.'
      )

    }

    return amount

  }

  async function handleSave(
    event: FormEvent<HTMLFormElement>
  ) {

    event.preventDefault()

    if (
      saveLock.current ||
      !catalogueComplete ||
      !adultConfirmed
    ) return

    saveLock.current = true

    setSaving(true)

    setError('')

    try {

      if (!form.name.trim()) {

        throw new Error(
          'Informe o nome do plano.'
        )

      }

      if (
        remotePackage?.maxConnections &&
        form.connections >
          remotePackage.maxConnections
      ) {

        throw new Error(
          'Conexoes acima do limite do package.'
        )

      }

      const plan =
        await saveXuiCommercialPlan({

          ...form,

          price: parseMoney(
            priceText,
            !form.isTest
          ),

          hasCustomPrice:
            !form.isTest &&
            form.hasCustomPrice,

          myPrice:
            !form.isTest &&
            form.hasCustomPrice
              ? parseMoney(myPriceText, true)
              : 0,

          showQuickTest:
            form.isTest &&
            form.status === 'active' &&
            form.showQuickTest

        })

      toast.success(
        editing
          ? 'Plano atualizado com sucesso.'
          : 'Plano cadastrado com sucesso.'
      )

      onOpenChange(false)

      onSaved(plan)

    } catch (err: unknown) {

      setError(

        err instanceof Error
          ? err.message
          : 'Falha ao salvar o plano.'

      )

    } finally {

      saveLock.current = false

      setSaving(false)

    }

  }

  const busy =
    saving || loading || loadingDetails

  return (

    <Dialog

      open={open}

      onOpenChange={value => {

        if (!saveLock.current) {

          onOpenChange(value)

        }

      }}

    >

      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl">

        <DialogHeader>

          <DialogTitle className="flex items-center gap-2">

            <Package className="size-5 text-primary" />

            {editing
              ? 'Editar plano'
              : 'Adicionar plano'}

          </DialogTitle>

          <DialogDescription>

            Plano comercial vinculado ao package original do XUI.

          </DialogDescription>

        </DialogHeader>

        <form

          className="space-y-5"

          onSubmit={handleSave}

        >

          <fieldset

            disabled={saving}

            className="space-y-5"

          >

            <div className="space-y-2">

              <Label htmlFor="xui-plan-name">

                Nome do plano *

              </Label>

              <Input

                id="xui-plan-name"

                value={form.name}

                maxLength={150}

                required

                onChange={e =>

                  patch('name', e.target.value)

                }

                placeholder="Nome comercial do plano"

                className="rounded-xl"

              />

            </div>

            <div className="space-y-2">

              <Label

                htmlFor="xui-plan-server"

                className="flex items-center gap-2"

              >

                <Server className="size-4 text-cyan-400" />

                Servidor *

              </Label>

              <select

                id="xui-plan-server"

                className={selectClass}

                value={form.panelId}

                required

                disabled={Boolean(editing) || saving}

                onChange={e =>

                  changePanel(e.target.value)

                }

              >

                <option value="">

                  Selecione o servidor

                </option>

                {panels

                  .filter(panel => panel.hasCredentials)

                  .map(panel => (

                    <option

                      key={panel.id}

                      value={panel.id}

                    >

                      {panel.name}

                    </option>

                  ))}

              </select>

              <p className="text-xs text-muted-foreground">

                O servidor nao podera ser alterado depois de salvar.

              </p>

            </div>

            <div className="space-y-3 rounded-xl border p-4">

              <div className="flex items-center justify-between gap-3">

                <Label className="flex items-center gap-2">

                  <Package className="size-4 text-orange-400" />

                  ID do package original *

                </Label>

                <Button

                  type="button"

                  variant="outline"

                  size="sm"

                  disabled={!form.panelId || busy}

                  onClick={() =>

                    void loadCatalogue(
                      form.panelId,
                      true
                    )

                  }

                >

                  <RefreshCw

                    className={
                      `size-4 ${loading ? 'animate-spin' : ''}`
                    }

                  />

                </Button>

              </div>

              {loading && (

                <div className="flex items-center gap-2 text-sm text-muted-foreground">

                  <Loader2 className="size-4 animate-spin" />

                  Consultando packages reais...

                </div>

              )}

              {!loading && catalogue &&

                catalogue.packages.length === 0 && (

                  <p className="text-sm text-muted-foreground">

                    Nenhum package encontrado neste servidor.

                  </p>

              )}

              {!loading &&

                catalogue?.packages.map(pkg => (

                  <label

                    key={pkg.id}

                    className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border p-3 transition-colors hover:border-primary/50"

                  >

                    <span className="flex items-center gap-3">

                      <input

                        type="radio"

                        name="xui-package"

                        required

                        checked={

                          form.remotePackageId === pkg.id

                        }

                        onChange={() =>

                          changePackage(pkg.id)

                        }

                        className="accent-primary"

                      />

                      <span className="text-sm font-medium">

                        {pkg.name}

                      </span>

                    </span>

                    <Badge variant="outline">

                      ID {pkg.id}

                    </Badge>

                  </label>

                ))}

              {selectedPackage && (

                <div className="space-y-2 border-t pt-3">

                  <div className="flex items-center justify-between">

                    <Label className="flex items-center gap-2">

                      <Layers className="size-4 text-primary" />

                      Bouquets associados

                    </Label>

                    <Badge variant="secondary">

                      Somente leitura

                    </Badge>

                  </div>

                  {loadingDetails && (

                    <p className="text-xs text-muted-foreground">

                      Consultando detalhes...

                    </p>

                  )}

                  {detailError && (

                    <p className="text-xs text-destructive">

                      {detailError}

                    </p>

                  )}

                  {!catalogue?.bouquetsAvailable && (

                    <p className="text-xs text-destructive">

                      Catalogo de bouquets indisponivel. Atualize os dados.

                    </p>

                  )}

                  {bouquets.map(item => (

                    <div

                      key={item.id}

                      className="flex items-center justify-between gap-3 rounded-lg bg-muted/40 px-3 py-2"

                    >

                      <span className="text-xs">

                        {item.name ?? 'Nao identificado'}

                      </span>

                      <span className="font-mono text-xs text-muted-foreground">

                        ID {item.id}

                      </span>

                    </div>

                  ))}

                  {!loadingDetails &&

                    remotePackage?.bouquetIds === null && (

                      <p className="text-xs text-muted-foreground">

                        O XUI nao informou os vinculos.

                      </p>

                  )}

                  {remotePackage?.bouquetIds?.length === 0 && (

                    <p className="text-xs text-muted-foreground">

                      Nenhum bouquet associado.

                    </p>

                  )}

                </div>

              )}

            </div>

            <div className="space-y-2">

              <Label htmlFor="xui-adult-content">

                Conteudo adulto *

              </Label>

              <select

                id="xui-adult-content"

                className={selectClass}

                value={

                  adultConfirmed

                    ? String(form.adultContent)

                    : ''

                }

                required

                onChange={e => {

                  if (!e.target.value) {

                    setAdultConfirmed(false)

                    return

                  }

                  patch(

                    'adultContent',

                    e.target.value === 'true'

                  )

                  setAdultConfirmed(true)

                }}

              >

                <option value="">

                  Classifique o package selecionado

                </option>

                <option value="false">

                  Sem adulto

                </option>

                <option value="true">

                  Com adulto

                </option>

              </select>

              <p className="text-xs text-muted-foreground">

                A classificacao nao modifica os conteudos do package original.

              </p>

            </div>

            <ToggleField

              label="Plano ativo"

              description="Disponibilidade comercial do plano."

              checked={form.status === 'active'}

              onChange={value => {

                setForm(current => ({

                  ...current,

                  status: value

                    ? 'active'

                    : 'inactive',

                  showQuickTest:

                    value && current.showQuickTest

                }))

              }}

            />

            <ToggleField

              label="Plano de teste"

              description="Identifica o plano como teste."

              checked={form.isTest}

              onChange={value => {

                setForm(current => ({

                  ...current,

                  isTest: value,

                  showQuickTest:

                    value && current.showQuickTest

                }))

              }}

            />

            {form.isTest && (

              <ToggleField

                label="Mostrar no Teste Rapido"

                description="Exibir na Dashboard quando a geracao estiver validada."

                checked={form.showQuickTest}

                disabled={form.status !== 'active'}

                onChange={value =>

                  patch('showQuickTest', value)

                }

              />

            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">

              <div className="space-y-2">

                <Label htmlFor="xui-price">

                  Valor do plano {!form.isTest && '*'}

                </Label>

                <Input

                  id="xui-price"

                  inputMode="decimal"

                  placeholder="0,00"

                  value={priceText}

                  required={!form.isTest}

                  onChange={e =>

                    setPriceText(e.target.value)

                  }

                />

              </div>

              <div className="space-y-2">

                <Label htmlFor="xui-order">

                  Ordem de exibicao

                </Label>

                <Input

                  id="xui-order"

                  type="number"

                  step="1"

                  min={-1000000}

                  max={1000000}

                  required

                  value={form.sortOrder}

                  onChange={e =>

                    patch(
                      'sortOrder',
                      e.target.valueAsNumber
                    )

                  }

                />

              </div>

              <div className="space-y-2">

                <Label htmlFor="xui-credits">

                  Creditos *

                </Label>

                <Input

                  id="xui-credits"

                  type="number"

                  min={0}

                  max={1000000}

                  step="1"

                  required

                  value={form.credits}

                  onChange={e =>

                    patch(
                      'credits',
                      e.target.valueAsNumber
                    )

                  }

                />

              </div>

              <div className="space-y-2">

                <Label htmlFor="xui-connections">

                  Conexoes *

                </Label>

                <Input

                  id="xui-connections"

                  type="number"

                  min={1}

                  max={

                    remotePackage?.maxConnections

                      ? Math.min(
                          1000,
                          remotePackage.maxConnections
                        )

                      : 1000

                  }

                  step="1"

                  required

                  value={form.connections}

                  onChange={e =>

                    patch(
                      'connections',
                      e.target.valueAsNumber
                    )

                  }

                />

              </div>

              <div className="space-y-2">

                <Label htmlFor="xui-duration">

                  {form.isTest
                    ? 'Duracao maxima *'
                    : 'Duracao *'}

                </Label>

                <Input

                  id="xui-duration"

                  type="number"

                  min={1}

                  max={1000000}

                  step="1"

                  required

                  value={form.durationValue}

                  onChange={e =>

                    patch(
                      'durationValue',
                      e.target.valueAsNumber
                    )

                  }

                />

              </div>

              <div className="space-y-2">

                <Label htmlFor="xui-unit">

                  Unidade de duracao *

                </Label>

                <select

                  id="xui-unit"

                  className={selectClass}

                  value={form.durationUnit}

                  onChange={e =>

                    patch(

                      'durationUnit',

                      e.target.value as XuiDurationUnit

                    )

                  }

                >

                  {units.map(unit => (

                    <option

                      key={unit.value}

                      value={unit.value}

                    >

                      {unit.label}

                    </option>

                  ))}

                </select>

              </div>

            </div>

            {!form.isTest && (

              <>

                <ToggleField

                  label="Meu preco comercial"

                  description="Configurar valor comercial independente."

                  checked={form.hasCustomPrice}

                  onChange={value =>

                    patch('hasCustomPrice', value)

                  }

                />

                {form.hasCustomPrice && (

                  <div className="space-y-2">

                    <Label htmlFor="xui-my-price">

                      Meu preco *

                    </Label>

                    <Input

                      id="xui-my-price"

                      inputMode="decimal"

                      required

                      value={myPriceText}

                      placeholder="0,00"

                      onChange={e =>

                        setMyPriceText(e.target.value)

                      }

                    />

                  </div>

                )}

              </>

            )}

            <div className="space-y-2">

              <Label htmlFor="xui-template">

                Template personalizado (opcional)

              </Label>

              <Textarea

                id="xui-template"

                rows={6}

                maxLength={20000}

                value={form.templateText}

                onChange={e =>

                  patch(
                    'templateText',
                    e.target.value
                  )

                }

                placeholder="Deixe em branco para utilizar o template padrao do servidor."

              />

            </div>

          </fieldset>

          <div className="flex items-start gap-2 rounded-xl border border-primary/20 bg-primary/5 p-3">

            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" />

            <p className="text-xs text-muted-foreground">

              O salvamento cria somente um plano comercial local.

              Nenhum package ou bouquet sera modificado no XUI.

              A geracao de clientes depende de validacao operacional.

            </p>

          </div>

          {error && (

            <div

              role="alert"

              className="flex items-start gap-2 rounded-xl border border-destructive/40 p-3 text-sm text-destructive"

            >

              <AlertCircle className="size-4 shrink-0" />

              {error}

            </div>

          )}

          <div className="flex justify-end gap-3 border-t pt-4">

            <Button

              type="button"

              variant="outline"

              disabled={saving}

              onClick={() => onOpenChange(false)}

            >

              Cancelar

            </Button>

            <Button

              type="submit"

              className="gap-2 rounded-xl"

              disabled={

                busy ||

                !catalogueComplete ||

                !adultConfirmed ||

                !form.name.trim()

              }

            >

              {saving

                ? <Loader2 className="size-4 animate-spin" />

                : <Save className="size-4" />

              }

              {saving

                ? 'Salvando...'

                : 'Salvar plano'

              }

            </Button>

          </div>

        </form>

      </DialogContent>

    </Dialog>

  )

}
