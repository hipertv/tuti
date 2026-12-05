# Gestor XUI 0.3.3

Atualização incremental para a central assinada que já atende a versão 0.3.2. O ZIP completo contém o código cumulativo. A Central de upgrades recebe o ZIP de upgrade aprovado pela chave da instalação.

- [Guia de atualização, aprovação e retorno](docs/033-Entrega.md)
- [Relatório técnico](docs/RELATORIO-0.3.3.pdf)
- [Testes desta versão e condições do ensaio](docs/Testes.md)
- [CAT para aprovar a cópia de upgrade](docs/CAT-APROVAR-0.3.3.txt)
- [Histórico da instalação da 0.3.2](docs/032-README.md)

## Autenticador do Superadmin

Em **Configurações → Segurança do Superadmin**, o proprietário pode ativar ou desativar o autenticador no login administrativo. A alteração exige sua senha e um código novo e encerra as sessões administrativas. O padrão da 0.3.2 continua ativo. As contas e chaves de inscrição são preservadas. Uma sessão aberta só com senha precisa de confirmação adicional para operações críticas.

## Onde estão os componentes

| Diretório | Conteúdo |
|---|---|
| `frontend/src` e `frontend/dist` | Painel original sanitizado em React, TypeScript, Tailwind e Vite, com o build correspondente. |
| `frontend/portal` | Site comercial, cadastro, confirmação e área do titular. |
| `frontend/superadmin` | Administração global independente em JavaScript, com licenças, configurações, suporte, relatórios, auditoria e atualizações. |
| `backend/control` | APIs Python, identidade, licenciamento, carteira, pagamentos, conteúdo, IA, atualização e laboratório. O banco administrativo usa SQLite. |
| `backend/hooks`, `backend/migrations` e `backend/addons/pocketbase` | Hooks e migrações da base, com extensão opcional para réplica privada. O bootstrap em `backend/bootstrap_pb` é exclusivo de banco vazio. |
| `backend/xui-engine` e `backend/xui-renewal-engine` | Motores preservados da exportação sanitizada. |
| `backend/comercial` | Cálculos e comparadores históricos. PHP só participa da comparação opcional da referência externa. |
| `tools`, `releases`, `evidencias` e `docs` | Empacotamento, distribuições assinadas, chaves públicas, evidências e documentação. Os pacotes anteriores são referências de recuperação. |

