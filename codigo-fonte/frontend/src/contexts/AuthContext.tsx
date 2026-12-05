import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import pb from '@/lib/pocketbase/client'

interface AuthContextType {
  user: any | null
  token: string | null
  isAuthenticated: boolean
  login: (email: string, pass: string) => Promise<{ success: boolean; error?: string }>
  logout: () => void
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<any | null>(pb.authStore.record)
  const [token, setToken] = useState<string | null>(pb.authStore.token)

  useEffect(() => {
    return pb.authStore.onChange((tok, model) => {
      setToken(tok)
      setUser(model)
    })
  }, [])

  async function login(email: string, pass: string) {
    try {
      const authData = await pb.collection('users').authWithPassword(email, pass)
      setUser(authData.record)
      setToken(authData.token)
      return { success: true }
    } catch (err: any) {
      return {
        success: false,
        error: err?.message || 'E-mail ou senha incorretos.',
      }
    }
  }

  function logout() {
    pb.authStore.clear()
    setUser(null)
    setToken(null)
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!token && !!user,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth deve ser usado dentro de um AuthProvider')
  }
  return context
}
