migrate(
  (app) => {
    const users = app.findCollectionByNameOrId('_pb_users_auth_')

    // Aplicando princípio do menor privilégio (least privilege)
    // listRule: Usuários autenticados só podem listar seu próprio registro
    users.listRule = '@request.auth.id != "" && id = @request.auth.id'

    // viewRule: Usuários autenticados só podem visualizar seu próprio registro
    users.viewRule = '@request.auth.id != "" && id = @request.auth.id'

    // createRule: Criação pública permitida (cadastro / signup normal) ou desabilitada se estritamente admin
    // Mantemos aberto para permitir novos registros de usuários legítimos
    users.createRule = ''

    // updateRule: Cada usuário só pode alterar o próprio registro
    users.updateRule = '@request.auth.id != "" && id = @request.auth.id'

    // deleteRule: Apenas o próprio usuário pode excluir sua conta
    users.deleteRule = '@request.auth.id != "" && id = @request.auth.id'

    app.save(users)
  },
  (app) => {
    const users = app.findCollectionByNameOrId('_pb_users_auth_')
    // Reverte para o estado aberto anterior se necessário
    users.listRule = ''
    users.viewRule = ''
    users.createRule = ''
    users.updateRule = ''
    users.deleteRule = ''
    app.save(users)
  },
)
