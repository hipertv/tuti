import { lazy, Suspense } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Toaster } from "@/components/ui/sonner";
import { ThemeProvider } from "@/components/ThemeProvider";
import { AuthProvider } from "@/contexts/AuthContext";
import Layout from "@/components/Layout";

const Login = lazy(() => import("@/pages/Login"));
const Perfil = lazy(() => import("@/pages/Perfil"));
const Dashboard = lazy(() => import("@/pages/Dashboard"));
const Clientes = lazy(() => import("@/pages/Clientes"));
const Revendedores = lazy(() => import("@/pages/Revendedores"));
const PlanosServidores = lazy(() => import("@/pages/PlanosServidores"));
const Cobrancas = lazy(() => import("@/pages/Cobrancas"));
const Financeiro = lazy(() => import("@/pages/Financeiro"));
const RelatorioVendas = lazy(() => import("@/pages/RelatorioVendas"));
const Auditoria = lazy(() => import("@/pages/Auditoria"));
const Configuracoes = lazy(() => import("@/pages/Configuracoes"));
const Crm = lazy(() => import("@/pages/Crm"));
const Sdr = lazy(() => import("@/pages/Sdr"));
const Atendimento = lazy(() => import("@/pages/Atendimento"));
const AtendimentoAudio = lazy(() => import("@/pages/AtendimentoAudio"));
const MotoresIA = lazy(() => import("@/pages/MotoresIA"));
const Checkout = lazy(() => import("@/pages/Checkout"));
const Creditos = lazy(() => import("@/pages/Creditos"));
const SolicitacoesConteudo = lazy(() => import("@/pages/SolicitacoesConteudo"));
const DnsRevendas = lazy(() => import("@/pages/DnsRevendas"));
const ContatosBanidos = lazy(() => import("@/pages/ContatosBanidos"));
const NotFound = lazy(() => import("@/pages/NotFound"));
const Servidores = lazy(() => import("@/components/XuiPanels"));

export default function App() {
  return (
    <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <Suspense
            fallback={
              <p role="status" className="p-6">
                Carregando página…
              </p>
            }
          >
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route element={<Layout />}>
                <Route path="/" element={<Dashboard />} />
                <Route path="/dashboard" element={<Navigate to="/" replace />} />
                <Route path="/perfil" element={<Perfil />} />
                <Route path="/clientes" element={<Clientes />} />
                <Route path="/revendedores" element={<Revendedores />} />
                <Route path="/creditos" element={<Creditos />} />
                <Route path="/solicitacoes-conteudo" element={<SolicitacoesConteudo />} />
                <Route path="/dns-revendas" element={<DnsRevendas />} />
                <Route path="/contatos-banidos" element={<ContatosBanidos />} />
                <Route path="/servidores" element={<Servidores />} />
                <Route path="/planos-servidores" element={<PlanosServidores />} />
                <Route path="/cobrancas" element={<Cobrancas />} />
                <Route path="/financeiro" element={<Financeiro />} />
                <Route path="/relatorio-vendas" element={<RelatorioVendas />} />
                <Route path="/auditoria" element={<Auditoria />} />
                <Route path="/configuracoes" element={<Configuracoes />} />
                <Route path="/crm" element={<Crm />} />
                <Route path="/sdr" element={<Sdr />} />
                <Route path="/atendimento" element={<Atendimento />} />
                <Route path="/atendimento-audio" element={<AtendimentoAudio />} />
                <Route path="/motores-ia" element={<MotoresIA />} />
                <Route path="/checkout" element={<Checkout />} />
              </Route>
              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
        </AuthProvider>
      </BrowserRouter>
      <Toaster richColors position="top-right" />
    </ThemeProvider>
  );
}
