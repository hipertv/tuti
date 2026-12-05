import { useEffect, useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import pb from '@/lib/pocketbase/client'
import { PageHeader } from '@/components/PageHeader'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export default function Perfil() {
  const { user } = useAuth()
  const id = user?.id
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => { setName(typeof user?.name === 'string' ? user.name : ''); setMessage('') }, [id, user?.name])
  if (!id) return null
  return <div className="space-y-6">
    <PageHeader eyebrow="Cloud" title="Perfil" description="Consulte e atualize os dados da sua conta no Gestor." />
    <Card><CardHeader><CardTitle>Dados da conta</CardTitle><CardDescription>As alterações são limitadas ao nome da conta autenticada.</CardDescription></CardHeader>
      <CardContent><form className="space-y-4" onSubmit={async (event) => {
        event.preventDefault()
        if (busy || pb.authStore.record?.id !== id) return
        const value = name.trim()
        if (!value || value.length > 120) { setMessage('Informe um nome de 1 a 120 caracteres.'); return }
        setBusy(true); setMessage('')
        try {
          await pb.collection('users').update(id, { name: value })
          if (pb.authStore.record?.id !== id) return
          setMessage('Nome salvo.')
        } catch { setMessage('Não foi possível salvar o nome. Confira sua sessão e tente novamente.') }
        finally { setBusy(false) }
      }}>
        <div className="space-y-2"><Label htmlFor="profile-name">Nome</Label><Input id="profile-name" value={name} onChange={e => setName(e.target.value)} maxLength={120} required disabled={busy}/></div>
        <div className="space-y-2"><Label htmlFor="profile-email">E-mail</Label><Input id="profile-email" value={typeof user.email === 'string' ? user.email : ''} readOnly/></div>
        <p className="text-sm text-muted-foreground">E-mail: {user.verified === true ? 'verificado' : 'não verificado'}. Alteração de e-mail e preferências de contato ainda não disponíveis nesta página.</p>
        <Button type="submit" disabled={busy || !name.trim() || name.trim() === user.name}>{busy ? 'Salvando...' : 'Salvar nome'}</Button>
        <p role="status" className="text-sm text-muted-foreground">{message}</p>
      </form></CardContent>
    </Card>
  </div>
}
