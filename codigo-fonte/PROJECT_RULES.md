# GESTOR - RECONSTRUCAO WEBSTREAM

1. WebStream e a referencia funcional principal.
2. Preservar todos os menus e submenus autorizados.
3. Preservar as regras de hierarquia e permissoes.
4. Preservar todos os campos originais relevantes.
5. Melhorar interfaces sem eliminar funcionalidades.
6. Integrar os modulos de IA existentes no Gestor.
7. Gerar usuarios manualmente ou automaticamente.
8. Permitir letras, numeros ou ambos.
9. Gerar senhas fortes com aleatoriedade segura.
10. Usar interruptores e campos numericos manuais.
11. Utilizar dados reais nas metricas.
12. Eliminar quadros duplicados da dashboard.
13. Administrar licencas pelo Superadmin.
14. Administrar configuracoes pela interface web.
15. Priorizar upgrades versionados e assinados.
16. Realizar backup antes de cada publicacao.
17. Validar compatibilidade e restauracao.
18. Nao executar comandos arbitrarios pelo painel.
19. Nao compartilhar o banco ativo do WebStream.
20. Nao modificar outros projetos da VPS.
21. Nao publicar botoes ou rotas simulando sucesso.
22. Validar as operacoes remotas antes de confirma-las.
23. Nao repetir operacoes financeiras inconclusivas.
24. Manter isolamento entre empresas SaaS.
25. Preservar o codigo original e os backups.

26. Em toda versão, disponibilizar cinco arquivos reais com links individuais. Usar os nomes GESTOR-XUI-COMPLETO-VERSAO.zip, GESTOR-XUI-UPGRADE-VERSAO.zip, RELATORIO-VERSAO.pdf, assinatura-CODIGO.pem e historico-CODIGO.json. Substituir VERSAO pela versão completa e CODIGO pela versão sem pontos. Publicar os cinco hashes SHA-256 e identificar a base compatível.
27. O ZIP completo é cumulativo. Incluir fontes, builds, dependências declaradas, migrações, documentação, instruções de instalação, testes, evidências, referências históricas e manifesto SHA256SUMS. Incluir os quatro arquivos da mesma entrega, byte a byte, nas pastas docs e releases.
28. Conferir o manifesto da versão anterior e preservar o histórico. Justificar remoções. Verificar o conteúdo compilado, os módulos de controle admitidos, a assinatura atual e a assinatura de cada pacote histórico. Ensaiar instalação, recuperação, compatibilidade e retorno em ambiente isolado. Documentar pendências e pré-requisitos de transição. Uma entrega incompleta ou incompatível deve ser identificada e corrigida antes da liberação.
29. Excluir credenciais, chaves privadas e bancos de produção. Preservar diretórios, domínio, serviços e dados existentes. A entrega de arquivos não autoriza publicação na VPS.
30. O PEM distribuído contém somente a chave pública de verificação da versão. O JSON histórico vincula cada ZIP oficial anterior, pelo SHA-256 completo, à sua chave pública. Preservar autorizações particulares separadamente. Uma referência histórica não autoriza a importação de novos pacotes.
31. Reproduzir a montagem e conferir os cinco arquivos com tools/distribute.py. Atualizar a base de continuidade a cada versão e manter as instruções do procedimento em docs/030-Entrega.md ou no guia sucessor.
32. Quando houver preparação inicial especial, entregar também o ZIP de transição, com manifesto de integridade, instruções de aplicação e reversão e indicação de compatibilidade. Incluí-lo no cumulativo e disponibilizá-lo separadamente. A transição não é importável pelo formulário de upgrade.
33. Para domain-v1, preservar o PocketBase, a raiz pública, a unidade e o domínio existentes. Mudanças de proxy ou firewall dependem de autorização específica. Diferenciar a conferência local, o ensaio de homologação e a validação efetiva da instalação.
