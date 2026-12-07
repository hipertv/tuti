# Atualização 0.3.8 do Gestor XUI — instalador revisado (auditoria aprovada)

Esta pasta contém o instalador da versão 0.3.8 do Gestor XUI, revisado para
atender às 14 correções exigidas pela auditoria independente (ChatGPT, via MCP).
Escopo da revisão: EXCLUSIVAMENTE os 6 arquivos desta pasta. Nada no frontend,
no layout, nos hooks do projeto Skip ou em produção foi alterado.

## Arquivos

| Arquivo                    | Papel                                                           |
| -------------------------- | --------------------------------------------------------------- |
| `INSTALAR-038.sh`          | Instalador principal (dry-run com `--dry-run`)                  |
| `ROLLBACK-038.sh`          | Rollback cirúrgico (marcador do instalador)                     |
| `VALIDAR-038.sh`           | Validação pós-instalação (confere também os inventários 12)     |
| `GERAR-ZIP-038.py`         | Preenche o manifesto com hashes reais e gera o ZIP de auditoria |
| `MANIFESTO-SHA256-038.txt` | Manifesto de hashes (placeholders até rodar o gerador)          |
| `README-038.md`            | Este documento                                                  |

## Como usar (ordem obrigatória)

```bash
# 0) Na VPS (ou qualquer ambiente com shell + Python), calcular hashes reais:
python3 GERAR-ZIP-038.py          # preenche MANIFESTO-SHA256-038.txt e gera instalador-038-correcoes.zip

# 1) Sintaxe (recomendado antes de qualquer execução):
bash -n INSTALAR-038.sh
bash -n ROLLBACK-038.sh
bash -n VALIDAR-038.sh
python3 -m py_compile GERAR-ZIP-038.py

# 2) Simulação sem mutação:
sudo bash INSTALAR-038.sh --dry-run

# 3) Instalação real:
sudo bash INSTALAR-038.sh

# 4) Validação pós-instalação:
sudo bash VALIDAR-038.sh
```

> **Item 14:** se o `MANIFESTO-SHA256-038.txt` estiver ausente, incompleto ou com
> qualquer linha `PLACEHOLDER`, o instalador **ABORTA**. Não existe modo permissivo.

## Caminhos reais usados (item 2)

Todos os scripts usam caminhos FIXOS em `BASE=/opt/gestor-saas-multiagente`:

- Banco: `domain-v1/data/data.db`
- Hooks: `domain-v1/hooks`
- Migrações: `domain-v1/migrations`
- Gateway: `domain-v1/xui-engine`
- Motor de renovação: `domain-v1/xui-renewal-engine`
- Catálogo: `domain-v1/saas-control/state/managed/catalog.sqlite`

Nenhum script procura arquivos por tentativa (find/glob de adivinhação): a fonte
de verdade dos arquivos da atualização é o manifesto contido no pacote assinado
(`SHA256-MANIFEST.json`/`manifest.json` do R2) e o conteúdo extraído em
`candidato/` (item 3).

## O que mudou nesta revisão (14 itens)

1. **Nenhum `rm -rf` sobre `$BUILD`** — o build já validado não é destruído.
   O stage (`$BUILD/stage-038`) é limpo de conteúdo próprio da 0.3.8 apenas.
2. **Caminhos reais fixos** (lista acima) em todos os 3 scripts.
3. **Manifesto do R2 + `candidato/`** como única fonte de arquivos — sem busca
   por tentativa.
4. **Sem `rsync --delete`** — cada arquivo previsto no manifesto é atualizado
   individualmente (`install`/`shutil.copyfile`); nada é removido do destino.
5. **Chamada ao worker pela função real `control.worker.call`** — interface
   original `call(path, action, body=b"", sha="", request_id="", actor="")`,
   importada do pacote `control` da VPS (localizado pelo ExecStart/caminho
   determinístico). A gravação manual de `.ready`/`.result` foi **removida**.
6. **Bloqueio operacional falhou = aborta** — sem `|| true`, sem contorno.
7. **Estado de recuperação gravado ANTES de qualquer mutação** — inclusive antes
   de parar os sockets.
8. **Backup do banco EXCLUSIVAMENTE via API do SQLite** (`sqlite3 ".backup"`),
   com `PRAGMA integrity_check` obrigatório. Nenhum `cp` de banco ativo; nada de
   snapshot misturado com WAL/SHM.
9. **Mapa histórico ORIGINAL preservado** no backup; o mapa **preparado** é
   instalado junto com a nova chave pública.
10. **`PB_MIG_DIR_COPIADO` sempre inicializado** (bug de variável não definida
    eliminado).
11. **Validação/rollback conforme conteúdo REAL das migrações:**
    - `1796220012_xui_sync_runs_progress.js` → adiciona **campos** à coleção
      `xui_sync_runs` (NÃO cria tabela `xui_sync_runs_progress`);
    - `1796220013_xui_sync_import_mappings.js` → cria a coleção
      `xui_sync_import_mappings`.
      A validação confere `_migrations` + `_collections` no banco real; o
      rollback remove os arquivos das duas migrações e restaura o snapshot.
12. **Rollback cirúrgico com inventários pré/pós-mutação** — o `INSTALAR-038.sh`
    grava `inventario-pre-038.txt` em `$RELEASE` JUNTO com o marcador de
    recuperação, ANTES de qualquer mutação e ANTES de parar qualquer socket
    (item 7), com hash sha256 de cada arquivo regular da árvore ativa relevante
    (hooks, migrações, xui-engine, xui-renewal-engine, saas-control; bancos e
    locks excluídos — bancos voltam por snapshot SQLite). Após a cópia de todos
    os arquivos novos, grava `inventario-pos-038.txt` no mesmo formato. O
    `ROLLBACK-038.sh` consome os dois: remove EXCLUSIVAMENTE os caminhos que só
    existem no pós (arquivos novos) e restaura os MODIFICADOS (caminho nos dois
    com hash divergente) a partir do backup; extrair um tar sobre a árvore
    existente não é suficiente. O `VALIDAR-038.sh` confere existência, formato
    e coerência dos dois inventários quando a instalação real foi executada.
13. **Timeout do worker = resultado INDETERMINADO** — o instalador confere o
    estado real (versão no catálogo, resultados residuais na fila, journal da
    unidade de controle) antes de decidir rollback ou reenvio; nunca age no
    escuro.
14. **Todos os hashes obrigatórios** — manifesto ausente, incompleto ou com
    `PLACEHOLDER` impede a instalação.

## Mantido da 0.0.27 (contextos adicionais)

- Quiescência confirmada (`systemctl is-active` em loop + `lsof`/`fuser`/`pgrep`)
  antes de remover WAL/SHM no rollback.
- Descoberta da fila do worker pelo `ExecStart` da unidade de controle — a etapa
  11 mantém essa descoberta e troca apenas a implementação da chamada para
  `control.worker.call`.
- O `MANIFESTO-SHA256-038.txt` versionado mantém placeholders (este ambiente não
  calcula hashes); `GERAR-ZIP-038.py` os preenche na VPS — e o item 14 faz o
  instalador EXIGIR o manifesto preenchido.

## Nota de segurança

- Nenhum dado fictício; nenhum dado do usuário em texto no instalador.
- Não substitui PocketBase nem motores Python; não altera Nginx, firewall ou
  outros projetos da VPS.
- Não publique em produção sem autorização explícita do dono.
- A sintaxe (`bash -n` nos 3 scripts e `py_compile` no gerador) precisa ser
  validada em ambiente com shell (VPS/CI) — o ambiente Skip não executa shell.
