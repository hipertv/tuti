# Cálculos e transferências de homologação

O portal atual utiliza estas funções em um módulo persistente distinto. Consulte [Etapa 212](../../docs/212-Comercial.md) para reproduzir a comparação atualizada. As instruções abaixo também permitem reproduzir o ensaio anterior.

Este módulo integra o código de desenvolvimento do Gestor. Os cálculos recebem entradas explícitas. Para ofertas, usar apenas dados conferidos no servidor. O razão em memória permite testar transações sem tocar em saldos persistentes. Não há integração de cobrança, autorização HTTP, sincronização ou persistência comercial nesse módulo.

## Testes locais

A partir de `backend`, com Python 3.11 ou superior, execute o comando abaixo para testar cálculos, escopo, bloqueio e transações isoladas.

```sh
python -m unittest discover -s comercial -t . -v
```

A comparação adicional precisa da dependência Python `cryptography` do Superadmin, Node 24, os três arquivos de referência nas revisões conferidas e um diretório temporário para as dependências PHP. O exemplo é exclusivo para o ambiente de desenvolvimento. Substitua os dois caminhos pelos diretórios locais. O primeiro deve conter `includes/monthly.php` e `includes/ws_upgrade.php`. O segundo deve conter `frontend/src/lib/xuiResellerBusiness.ts`.

```sh
TEMP_PHP="$(mktemp -d)"
npm install --prefix "$TEMP_PHP" --ignore-scripts --no-audit --no-fund @php-wasm/node@3.1.67 @php-wasm/universal@3.1.67
python -m comercial.comparar /caminho/webstream /caminho/gestor "$TEMP_PHP"
```

O comparador confere o SHA-256 antes de carregar os trechos. Uma revisão divergente exige conferir novamente as fórmulas e suas dependências. O teste de SQL usa a consulta de soma, com parâmetros de empresa, raiz e horário fornecidos pelo teste. A comparação de descontos passa também pela consulta do catálogo administrativo em memória. A saída é JSON com o resultado, as versões e os totais. Os 592 vetores registrados em `Comparacao-comercial.json` são distintos dos 15 testes unitários. Consulte `Comercial.md` para limitações e divergências.

## Unidades e decisões restritivas

- Valores em centavos inteiros. Saldos e transferências em centésimos de crédito. A quantidade configurada de recarga mensal é inteira em créditos. Valores fora da precisão admitida exigem revisão.
- O cálculo exige uso completo, plano ativo do titular para a modalidade por plano e limites válidos. A recorrência aceita de 1 a 3.650 dias. O primeiro vencimento por indicação exige dia de 0 a 28 e relógio com fuso explícito.
- A árvore recebe apenas uma empresa por instância. O chamador deve determinar o contexto com identidade autenticada. A soma exige uma política de contagem explícita. As datas precisam estar normalizadas em segundos de época ao usar o critério de validade.
- Um destino bloqueado ou ilimitado não recebe transferência nesta implementação. O mínimo é obrigatório na configuração da instância. Toda concessão de servidor de uma filha deve existir no superior. Essas decisões conservadoras precisam de homologação contra a revisão atual.
- O razão mantém um retrato fixo da árvore e um registro interno por operação na memória do processo. É inadequado para produção até integrar persistência durável, sessão, licença, revalidação de acesso, reconciliação externa e auditoria persistente.
