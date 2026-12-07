// 0011 — Garantia dos campos de usuário da aplicação na coleção `users`.
//
// A rodada 0.0.15 identificou que a migração `updated_users.js` (criada
// diretamente na instância, fora do repositório) adicionou à coleção `users`
// os campos que a aplicação e as regras de API dependem: `role`, `tenant_id`,
// `credits`, `credit_limit` e `parent_id`. Sem eles, uma base nova (pacote
// exportável) não consegue reproduzir o login nem o isolamento multiempresa.
//
// Esta migração é IDEMPOTENTE e NÃO DESTRUTIVA: cada campo só é criado se
// ainda não existir (guard com col.fields.getByName). Em uma base nova os
// cinco campos são criados; na instância atual nada muda. Nenhuma migração
// aplicada (0001–0010 e updated_users.js) é editada ou recriada, nenhum
// registro é apagado.
migrate(
  (app) => {
    const col = app.findCollectionByNameOrId('users')

    const faltantes = []

    if (!col.fields.getByName('role')) {
      faltantes.push('role')
      // Papel do usuário na hierarquia da empresa (regras de API dependem dele).
      col.fields.add(
        new SelectField({
          name: 'role',
          values: ['admin', 'reseller', 'support', 'superadmin'],
          maxSelect: 1,
        }),
      )
    }

    if (!col.fields.getByName('tenant_id')) {
      faltantes.push('tenant_id')
      // Chave de NEGÓCIO da empresa (slug, ex.: 'gestorxui') — usada nas regras
      // de API e nos hooks como filtro de isolamento. Texto, não relation:
      // relações aqui guardariam o ID interno, não o slug.
      col.fields.add(new TextField({ name: 'tenant_id' }))
    }

    if (!col.fields.getByName('credits')) {
      faltantes.push('credits')
      // Saldo de créditos do revendedor.
      col.fields.add(new NumberField({ name: 'credits', onlyInt: false }))
    }

    if (!col.fields.getByName('credit_limit')) {
      faltantes.push('credit_limit')
      // Limite de crédito concedido ao revendedor.
      col.fields.add(new NumberField({ name: 'credit_limit', onlyInt: false }))
    }

    if (!col.fields.getByName('parent_id')) {
      faltantes.push('parent_id')
      // Texto livre: guarda o identificador do usuário superior (revendedor
      // pai), sem vínculo de relation para não complicar exclusões.
      col.fields.add(new TextField({ name: 'parent_id' }))
    }

    if (faltantes.length === 0) {
      console.log('Migração 0011: todos os campos já existem em `users` — nada alterado.')
      return
    }

    app.save(col)
    console.log('Migração 0011: campos criados em `users`: ' + faltantes.join(', '))
  },
  (app) => {
    // Rollback: remove APENAS os campos que esta migração pode ter criado,
    // sem tocar em registros.
    try {
      const col = app.findCollectionByNameOrId('users')
      let removeu = false
      ;['parent_id', 'credit_limit', 'credits', 'tenant_id', 'role'].forEach((name) => {
        const f = col.fields.getByName(name)
        if (f) {
          col.fields.removeByName(name)
          removeu = true
        }
      })
      if (removeu) app.save(col)
    } catch (_) {}
  },
)
