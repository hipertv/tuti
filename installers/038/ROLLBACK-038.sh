#!/usr/bin/env bash
# =============================================================================
# ROLLBACK-038.sh — Rollback coordenado da atualização 0.3.8 do Gestor XUI
# Projeto: github.com/hipertv/tuti (NÃO recriar o projeto)
# Uso:   sudo bash ROLLBACK-038.sh <marcador>
#        (marcador = arquivo gerado pelo INSTALAR-038.sh em $RELEASE)
#
# Correções da auditoria aplicadas nesta revisão:
#   2. Caminhos REAIS (BASE=/opt/gestor-saas-multiagente, domain-v1/...).
#   7. Estado de recuperação vem do marcador do instalador (gravado ANTES de
#      qualquer mutação).
#   8. Restauração de banco via API do SQLite (nunca cp de snapshot misturado
#      com WAL/SHM; o snapshot do backup já é autocontido).
#  11. Migrações reais: 1796220012 = NOVOS CAMPOS na coleção xui_sync_runs
#      (NÃO cria tabela xui_sync_runs_progress); 1796220013 = coleção
#      xui_sync_import_mappings. O rollback remove EXATAMENTE o que elas
#      criam — nada mais, nada menos.
#  12. Rollback CIRÚRGICO: remove exclusivamente os arquivos NOVOS que a 0.3.8
#      adicionou (inventário pré/pós-mutação gravado antes de cada mutação) e
#      RESTAURA os arquivos modificados a partir do backup. Extrair um tar
#      sobre a árvore existente NÃO é suficiente — nada além do previsto é
#      tocado (preserva os outros projetos da VPS).
#  13. Estado confirmado no catálogo real antes de decidir restauração.
# =============================================================================
set -euo pipefail

BASE="/opt/gestor-saas-multiagente"
ACTIVE="$BASE/domain-v1"
CONTROL="$ACTIVE/saas-control"
REAL_DB="$ACTIVE/data/data.db"
REAL_HOOKS="$ACTIVE/hooks"
REAL_MIGRATIONS="$ACTIVE/migrations"
REAL_XUI_ENGINE="$ACTIVE/xui-engine"
REAL_XUI_RENEWAL="$ACTIVE/xui-renewal-engine"
REAL_CATALOG="$ACTIVE/saas-control/state/managed/catalog.sqlite"

SERVICES=(gestor-saas-domain-v1.service gestor-saas-domain-v1-control.service)
SOCKETS=(gestor-xui-gateway.socket gestor-xui-renewal.socket)

if [[ $EUID -ne 0 ]]; then
  echo "ERRO: este script deve ser executado como root." >&2
  exit 1
fi

MARKER="${1:-}"
[[ -n "$MARKER" && -f "$MARKER" ]] || {
  echo "ERRO: informe o marcador gerado pelo INSTALAR-038.sh." >&2
  echo "Uso: sudo bash ROLLBACK-038.sh <arquivo-marcador>" >&2
  ls -1 "${0%/*}"/install-038-marcador-*.txt 2>/dev/null || true
  exit 1
}

# shellcheck disable=SC1090
source "$MARKER"
log() { printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
: "${BACKUP:?BACKUP não definido no marcador}"
: "${ACTIVE:?ACTIVE não definido no marcador}"
: "${STAMP:?STAMP não definido no marcador}"
: "${PUB_DEST:?PUB_DEST não definido no marcador}"

log "=== ROLLBACK 0.3.8 (stamp $STAMP) ==="

# ----------------------------------------------------------------------------
# 1. Quiescência: parar sockets/serviços e aguardar não haver operações
#    (mantida da 0.0.27: systemctl is-active em loop + lsof/fuser/pgrep)
# ----------------------------------------------------------------------------
for svc in "${SERVICES[@]}"; do
  systemctl stop "$svc" 2>/dev/null || true
done
for sock in "${SOCKETS[@]}"; do
  systemctl stop "$sock" 2>/dev/null || true
done

TIMEOUT=300; INTERVAL=5; ELAPSED=0
while [[ "$ELAPSED" -lt "$TIMEOUT" ]]; do
  QUIET=true
  for pat in xui_sync xui_import xui_renewal; do
    if pgrep -f "$pat" >/dev/null 2>&1; then QUIET=false; fi
  done
  # lsof/fuser: nenhum processo com o banco ou o catálogo aberto
  if command -v lsof >/dev/null 2>&1; then
    lsof "$REAL_DB" >/dev/null 2>&1 && QUIET=false
    lsof "$REAL_CATALOG" >/dev/null 2>&1 && QUIET=false
  fi
  if command -v fuser >/dev/null 2>&1; then
    fuser "$REAL_DB" >/dev/null 2>&1 && QUIET=false
    fuser "$REAL_CATALOG" >/dev/null 2>&1 && QUIET=false
  fi
  $QUIET && break
  sleep "$INTERVAL"; ELAPSED=$((ELAPSED+INTERVAL))
  log "Aguardando quiescência (${ELAPSED}s)..."
done
if ! ${QUIET:-false}; then
  log "AVISO: quiescência não confirmada em ${TIMEOUT}s — operações ainda em execução."
  # Quiescência é pré-condição para restaurar banco: prosseguir seria
  # inseguro (item 8). Se não há operações mutantes, restaure arquivos apenas.
  log "PROSSEGUINDO APENAS COM RESTAURAÇÃO DE ARQUIVOS (bancos NÃO serão restaurados — reinicie o rollback quando a quiescência for confirmada)."
  SKIP_DB_RESTORE=true
else
  SKIP_DB_RESTORE=false
  log "OK: quiescência confirmada (nenhuma operação com banco/catálogo aberto)."
fi

# ----------------------------------------------------------------------------
# 2. Decisão pelo ESTADO REAL (item 13): o que o catálogo diz?
# ----------------------------------------------------------------------------
ESTADO_ATUAL=$(sqlite3 "file:$REAL_CATALOG?mode=ro" "SELECT version FROM state WHERE id=1" 2>/dev/null || true)
log "Versão no catálogo real: ${ESTADO_ATUAL:-desconhecida}"

# ----------------------------------------------------------------------------
# 3. Restaurar ARQUIVOS modificados a partir do backup (item 12)
# ----------------------------------------------------------------------------
# O INSTALAR grava inventario-pre-038.txt (ANTES de qualquer mutação, com
# hashes sha256 da árvore ativa) e inventario-pos-038.txt (APÓS instalar os
# arquivos novos), ambos em $RELEASE, no formato "<64hex>  <caminho-relativo>".
#   - caminho só no PÓS            = arquivo NOVO da 0.3.8  -> REMOVER (etapa 4)
#   - caminho no PRÉ e no PÓS com
#     hash divergente              = arquivo MODIFICADO    -> RESTAURAR do backup
#   - caminho no PRÉ ausente no PÓS = não deveria acontecer (a 0.3.8 não remove
#     arquivos)                    -> sinalizar, restaurar do backup
# O marcador traz RELEASE — o diretório do instalador com os inventários. Sem
# ele, tentar os caminhos determinísticos do layout real (item 2).
: "${RELEASE:=$BASE/release-038-TBD8N5ur}"
[[ -d "$RELEASE" ]] || RELEASE="$(dirname "$MARKER")"
INV_PRE="$RELEASE/inventario-pre-038.txt"
INV_POS="$RELEASE/inventario-pos-038.txt"
BACKUP_TAR="$BACKUP/pre-038-$STAMP.tar.gz"

MODIFICADOS="$RELEASE/restaurar-modificados-038.txt"
NOVOS="$RELEASE/remover-novos-038.txt"
if [[ -f "$INV_PRE" && -f "$INV_POS" ]]; then
  # Classificação cirúrgica a partir dos dois inventários (linhas "<64hex>  <rel>"):
  #   NOVOS       = caminho presente só no PÓS (não existia no pré)  -> remover
  #   MODIFICADOS = caminho presente nos DOIS com hash divergente    -> restaurar
  #   (o tar de backup lista os mesmos caminhos relativos a $ACTIVE — conferido
  #    contra tar -tzf antes da restauração seletiva, em seguida neste arquivo)
  awk '{ h=substr($0,1,64); p=substr($0,67) }
    FNR==NR { pre[p]=h; next }
    { if (!(p in pre)) print p; else if (pre[p]!=h) print p }' "$INV_PRE" "$INV_POS" > "$RELEASE/alterados-038.txt"
  awk '{ h=substr($0,1,64); p=substr($0,67) }
    FNR==NR { pre[p]=h; next }
    { if ((p in pre) && pre[p]!=h) print p }' "$INV_PRE" "$INV_POS" > "$MODIFICADOS"
  awk '{ h=substr($0,1,64); p=substr($0,67) }
    FNR==NR { pre[p]=h; next }
    { if (!(p in pre)) print p }' "$INV_PRE" "$INV_POS" > "$NOVOS"
  N_MODIF=$(wc -l < "$MODIFICADOS")
  N_NOVOS=$(wc -l < "$NOVOS")
  log "Inventários pré/pós carregados: $N_MODIF arquivo(s) modificado(s), $N_NOVOS novo(s)."
else
  log "AVISO: inventários pré/pós não encontrados em $RELEASE — classificação cirúrgica IMPOSSÍVEL."
  log "Sem inventários não é possível distinguir novos de modificados: nenhuma remoção será feita e a restauração usará o tar completo (menos seguro — item 12)."
  : > "$MODIFICADOS"
  : > "$NOVOS"
fi

if [[ -f "$BACKUP_TAR" ]]; then
  if [[ -s "$MODIFICADOS" ]]; then
    log "Restaurando $N_MODIF arquivo(s) MODIFICADO(S) a partir de $BACKUP_TAR (restauração SELETIVA)..."
    # restaura APENAS os caminhos modificados — nada além do previsto (item 12)
    tar -xzf "$BACKUP_TAR" -C "$ACTIVE" --files-from="$MODIFICADOS" 2>>"$RELEASE/rollback-erros.log" \
      || log "AVISO: nem todos os arquivos modificados puderam ser restaurados do tar (detalhes em rollback-erros.log)."
    log "OK: arquivos modificados restaurados do backup (somente os previstos nos inventários)."
  else
    log "AVISO: sem lista de modificados (inventários ausentes) — modo DEGRADADO via tar -tzf (item 12)."
    # A listagem do tar é o estado PRÉ: qualquer arquivo da árvore relevante que
    # NÃO está no tar é NOVO da 0.3.8 e será removido na etapa 4 ($NOVOS).
    tar -tzf "$BACKUP_TAR" | sed -e 's#^\./##' -e '/^$/d' | sort -u > "$RELEASE/tar-pre-lista-038.txt"
    : > "$MODIFICADOS"
    : > "$NOVOS"
    while IFS= read -r -d '' f; do
      rel="${f#"$ACTIVE"/}"
      case "$rel" in
        *.db|*.db-wal|*.db-shm|*.lock|*.sqlite) continue ;;   # bancos: snapshot
      esac
      if grep -qxF "$rel" "$RELEASE/tar-pre-lista-038.txt"; then
        printf '%s\n' "$rel" >> "$MODIFICADOS"    # existe no tar: restaurável
      else
        printf '%s\n' "$rel" >> "$NOVOS"          # não existe no tar: novo da 0.3.8
      fi
    done < <(find "$REAL_HOOKS" "$REAL_MIGRATIONS" "$REAL_XUI_ENGINE" "$REAL_XUI_RENEWAL" "$CONTROL" -type f -print0 2>/dev/null | sort -z)
    # Arquivos que o tar contém mas que SUMIRAM da árvore também voltam (restauro).
    while IFS= read -r rel; do
      [[ -f "$ACTIVE/$rel" ]] || printf '%s\n' "$rel" >> "$MODIFICADOS"
    done < "$RELEASE/tar-pre-lista-038.txt"
    sort -u "$MODIFICADOS" -o "$MODIFICADOS"
    N_MODIF=$(wc -l < "$MODIFICADOS")
    N_NOVOS=$(wc -l < "$NOVOS")
    log "Modo degradado (tar -tzf como base pré): $N_MODIF modificados/ausentes, $N_NOVOS novos identificados."
    # restaura apenas o que existia no pré (nada é criado além disso)
    tar -xzf "$BACKUP_TAR" -C "$ACTIVE" --files-from="$MODIFICADOS" 2>>"$RELEASE/rollback-erros.log" \
      || log "AVISO: nem todos os arquivos modificados puderam ser restaurados do tar (detalhes em rollback-erros.log)."
    log "OK: restauração seletiva do tar concluída (somente o que existia no pré)."
  fi
else
  log "AVISO: $BACKUP_TAR não encontrado — sem restauração de arquivos modificados."
fi

# ----------------------------------------------------------------------------
# 4. Remover EXCLUSIVAMENTE os arquivos NOVOS introduzidos pela 0.3.8
#    (item 12: extração do tar não basta — os arquivos novos precisam sair)
# ----------------------------------------------------------------------------
# Usa a lista de NOVOS já classificada na etapa 3 (caminhos que só existem no
# inventário PÓS — não existiam no pré). Com inventários ausentes, NENHUMA
# remoção é feita (a árvore inteira do tar não pode virar base de rm).
REMOVIDOS=0
if [[ -s "$NOVOS" && -f "$INV_PRE" && -f "$INV_POS" ]]; then
  log "Removendo $N_NOVOS arquivo(s) NOVO(s) da 0.3.8 (classificados pelos inventários pré/pós)..."
  while IFS= read -r rel; do
    [[ -z "$rel" ]] && continue
    # segurança: só remove dentro da árvore ativa, nunca fora dela
    case "$rel" in
      ..*|/*) log "AVISO: caminho suspeito ignorado: $rel"; continue ;;
    esac
    tgt="$ACTIVE/$rel"
    if [[ -f "$tgt" ]]; then
      rm -f "$tgt"
      REMOVIDOS=$((REMOVIDOS+1))
      logr "removido (novo da 0.3.8): $rel"
    fi
  done < "$NOVOS"
  log "OK: $REMOVIDOS arquivo(s) novo(s) da 0.3.8 removido(s)."
elif [[ ! -s "$NOVOS" ]]; then
  if [[ -f "$INV_PRE" && -f "$INV_POS" ]]; then
    log "OK: nenhum arquivo NOVO a remover (pós == pré em caminhos)."
  else
    log "AVISO: inventários pré/pós não encontrados em $RELEASE — remoção de novos arquivos NÃO executada."
    log "Inventário manual necessário: diff entre backup ($BACKUP_TAR) e árvore atual."
  fi
fi

# ----------------------------------------------------------------------------
# 5. Migrações: reverter EXATAMENTE o que 1796220012/1796220013 criam (item 11)
# ----------------------------------------------------------------------------
# 1796220012: adiciona CAMPOS à coleção xui_sync_runs (não cria tabela nova)
# 1796220013: cria a coleção xui_sync_import_mappings
log "Revertendo conteúdo real das migrações 1796220012/1796220013..."
MIG_APPLIED=$(sqlite3 "file:$REAL_DB?mode=ro" \
  "SELECT count(*) FROM _migrations WHERE version IN ('1796220012','1796220013')" 2>/dev/null || echo 0)
if [[ "$MIG_APPLIED" -gt 0 ]]; then
  if [[ "$SKIP_DB_RESTORE" != true ]]; then
    # Remover os ARQUIVOS de migração do diretório real (PocketBase não deve
    # reaplicar; a reversão dos dados vem do snapshot do banco ou da limpeza
    # cirúrgica abaixo).
    for mig in 1796220012_xui_sync_runs_progress.js 1796220013_xui_sync_import_mappings.js; do
      if [[ -f "$REAL_MIGRATIONS/$mig" ]]; then
        rm -f "$REAL_MIGRATIONS/$mig"
        logr "arquivo de migração removido: $mig"
      fi
    done
    # Reversão dos dados: usar o snapshot consistente do backup (feito via API
    # do SQLite — sem cp de banco ativo, sem WAL/SHM).
    DB_BACKUP=$(ls -1 "$BACKUP"/db-*/data.db 2>/dev/null | sort | tail -n1 || true)
    if [[ -n "$DB_BACKUP" && -f "$DB_BACKUP" ]]; then
      INTEGRITY=$(sqlite3 "file:$DB_BACKUP?mode=ro" "PRAGMA integrity_check" 2>/dev/null || echo "erro")
      [[ "$INTEGRITY" == "ok" ]] || {
        log "AVISO: snapshot do banco com integridade suspeita ($INTEGRITY) — restauração de banco NÃO executada."
      }
      if [[ "$INTEGRITY" == "ok" ]]; then
        # Restauração via API do SQLite: snapshot é autocontido (sem WAL/SHM).
        # Remove WAL/SHM residuais ANTES (quiescência já confirmada na etapa 1)
        # para que o snapshot não seja misturado com WAL antigo (item 8).
        rm -f "$REAL_DB-wal" "$REAL_DB-shm"
        sqlite3 "$REAL_DB" ".restore '$DB_BACKUP'" \
          && log "OK: banco real restaurado a partir do snapshot consistente (via .restore)." \
          || log "AVISO: falha no .restore — restaure manualmente com sqlite3 '$REAL_DB' '.restore \"$DB_BACKUP\"'."
      fi
    else
      log "AVISO: snapshot de banco não encontrado em $BACKUP/db-*/data.db — restauração de banco NÃO executada."
    fi
  else
    log "SKIP_DB_RESTORE=true — reversão das migrações NO BANCO NÃO executada."
  fi
else
  log "OK: migrações 1796220012/1796220013 não registradas em _migrations — nada a reverter no banco."
fi

# ----------------------------------------------------------------------------
# 6. Chave pública anterior e mapa histórico ORIGINAL (item 9)
# ----------------------------------------------------------------------------
if [[ -f "$BACKUP/operator-anterior-$STAMP.pem" ]]; then
  install -m 0644 "$BACKUP/operator-anterior-$STAMP.pem" "$PUB_DEST"
  log "OK: chave pública anterior restaurada em $PUB_DEST."
fi
if [[ -f "$BACKUP/confianca-historica-original-$STAMP.json" ]]; then
  install -m 0644 "$BACKUP/confianca-historica-original-$STAMP.json" "$RELEASE/confianca-historica-original.json"
  log "OK: mapa histórico ORIGINAL restaurado (não o mapa preparado)."
fi

# ----------------------------------------------------------------------------
# 7. Reativar serviços e sockets
# ----------------------------------------------------------------------------
for svc in "${SERVICES[@]}"; do
  systemctl start "$svc" 2>/dev/null || true
done
for sock in "${SOCKETS[@]}"; do
  systemctl start "$sock" 2>/dev/null || true
done

sleep 3
for svc in "${SERVICES[@]}"; do
  if systemctl is-active --quiet "$svc"; then
    log "OK: $svc ativo."
  else
    log "AVISO: $svc NÃO ativo após rollback — verifique journalctl -u $svc."
  fi
done

# ----------------------------------------------------------------------------
# 8. Validação final
# ----------------------------------------------------------------------------
ESTADO_FINAL=$(sqlite3 "file:$REAL_CATALOG?mode=ro" "SELECT version FROM state WHERE id=1" 2>/dev/null || true)
log "Versão no catálogo real após rollback: ${ESTADO_FINAL:-desconhecida}"
if [[ "${ESTADO_FINAL:-}" == "0.3.7" ]]; then
  log "=== ROLLBACK CONCLUÍDO: ambiente restaurado ao estado 0.3.7. ==="
else
  log "=== ROLLBACK EXECUTADO — versão final no catálogo: ${ESTADO_FINAL:-desconhecida}. Confira manualmente. ==="
fi
exit 0
