import { useState, useEffect } from 'react'
import type { FormEvent } from 'react'

import pb from '@/lib/pocketbase/client'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  CardFooter
} from '@/components/ui/card'

import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger
} from '@/components/ui/tabs'

import {
  Alert,
  AlertDescription,
  AlertTitle
} from '@/components/ui/alert'

import {
  Server,
  CreditCard,
  RefreshCw,
  Loader2
} from 'lucide-react'

import { toast } from 'sonner'
import { PageHeader } from '@/components/PageHeader'
import XuiPanels from '@/components/XuiPanels'

import {
  BillingTemplatesEditor
} from '@/components/billing/BillingTemplatesEditor'

export default function Configuracoes() {

  const [settingsId, setSettingsId] = useState('')
  const [mpAccessToken, setMpAccessToken] = useState('')
  const [mpPublicKey, setMpPublicKey] = useState('')
  const [saving, setSaving] = useState(false)
  const [loading, setLoading] = useState(true)

  useEffect(() => {

    document.title = 'Configurações | Gestor XUI'

    async function loadSettings() {

      try {

        const response = await pb.collection(
          'settings'
        ).getList(1, 1, {
          fields: 'id,mp_public_key'
        })

        const record = response.items[0]

        if (record) {

          setSettingsId(record.id)
          setMpPublicKey(record.mp_public_key || '')

        }

      } catch {

        toast.error(
          'Não foi possível carregar as configurações financeiras.'
        )

      } finally {

        setLoading(false)

      }

    }

    void loadSettings()

  }, [])

  async function handleSaveSettings(e: FormEvent) {

    e.preventDefault()

    if (!settingsId || saving) return

    setSaving(true)

    try {

      const payload: Record<string, string> = {
        mp_public_key: mpPublicKey.trim()
      }

      if (mpAccessToken.trim()) {

        payload.mp_access_token =
          mpAccessToken.trim()

      }

      await pb.collection('settings').update(
        settingsId,
        payload,
        { fields: 'id' }
      )

      setMpAccessToken('')

      toast.success('Configurações financeiras salvas.')

    } catch {

      toast.error('Não foi possível salvar os dados.')

    } finally {

      setSaving(false)

    }
  }

  return (

    <div className="space-y-6 w-full min-w-0">

      <PageHeader
        eyebrow="Sistema"
        title="Configurações"
        description="Gerencie seus painéis XUI.ONE e integrações financeiras."
      />

      <Tabs defaultValue="xui" className="space-y-4">

        <TabsList className="grid w-full grid-cols-3 max-w-md">

          <TabsTrigger value="xui" className="gap-2">

            <Server className="size-4" />

            Painéis XUI

          </TabsTrigger>

          <TabsTrigger value="mercadopago" className="gap-2">

            <CreditCard className="size-4" />

            Mercado Pago

          </TabsTrigger>

          <TabsTrigger value="sync" className="gap-2">

            <RefreshCw className="size-4" />

            Sincronização

          </TabsTrigger>

        </TabsList>

        <TabsContent value="xui" className="space-y-4">

          <XuiPanels />

        </TabsContent>

        <TabsContent value="mercadopago" className="space-y-4">

          <Card className="stagger-in">

            <CardHeader>

              <CardTitle className="text-lg flex items-center gap-2">

                <CreditCard className="size-5 text-lime-400" />

                Credenciais Mercado Pago

              </CardTitle>

              <CardDescription>

                Configurações para a futura integração
                de faturamento Pix.

              </CardDescription>

            </CardHeader>

            <form onSubmit={handleSaveSettings}>

              <CardContent className="space-y-4">

                <Alert>

                  <AlertTitle>

                    Integração financeira em preparação

                  </AlertTitle>

                  <AlertDescription className="text-xs">

                    O faturamento independente será habilitado
                    após a validação do novo motor.
                    Deixe o Access Token vazio para preservar
                    a credencial anteriormente cadastrada.

                  </AlertDescription>

                </Alert>

                <div className="space-y-2">

                  <Label htmlFor="mp_access_token">

                    Access Token

                  </Label>

                  <Input
                    id="mp_access_token"
                    type="password"
                    autoComplete="new-password"
                    value={mpAccessToken}
                    onChange={e =>
                      setMpAccessToken(e.target.value)
                    }
                    placeholder="Informe para substituir a credencial"
                  />

                </div>

                <div className="space-y-2">

                  <Label htmlFor="mp_public_key">

                    Public Key

                  </Label>

                  <Input
                    id="mp_public_key"
                    value={mpPublicKey}
                    onChange={e =>
                      setMpPublicKey(e.target.value)
                    }
                  />

                </div>

              </CardContent>

              <CardFooter className="flex justify-end border-t pt-4">

                <Button
                  type="submit"
                  disabled={
                    saving ||
                    loading ||
                    !settingsId
                  }
                  className="btn-bold rounded-xl gap-2"
                >

                  {saving && (
                    <Loader2 className="size-4 animate-spin" />
                  )}

                  Salvar credenciais

                </Button>

              </CardFooter>

            </form>

          </Card>

        </TabsContent>

        <TabsContent value="sync" className="space-y-4">

          <Card className="stagger-in">

            <CardHeader>

              <CardTitle className="text-lg flex items-center gap-2">

                <RefreshCw className="size-5 text-cyan-400" />

                Sincronização Nativa XUI

              </CardTitle>

              <CardDescription>

                Clientes, revendedores, pacotes,
                bouquets e servidores.

              </CardDescription>

            </CardHeader>

            <CardContent className="space-y-4">

              <Alert>

                <AlertTitle>

                  Sincronização em preparação

                </AlertTitle>

                <AlertDescription className="text-xs">

                  Disponível após a validação da API
                  e das permissões do painel.

                </AlertDescription>

              </Alert>

              <BillingTemplatesEditor />

            </CardContent>

            <CardFooter className="border-t pt-4">

              <Button disabled className="btn-bold rounded-xl gap-2">

                <RefreshCw className="size-4" />

                Sincronizar agora

              </Button>

            </CardFooter>

          </Card>

        </TabsContent>

      </Tabs>

    </div>

  )

}
