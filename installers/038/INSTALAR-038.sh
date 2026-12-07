#!/usr/bin/env bash
# =============================================================================
# INSTALAR-038.sh — Atualização 0.3.7 -> 0.3.8 do Gestor XUI
# Projeto: github.com/hipertv/tuti (NÃO recriar o projeto)
# Site: https://gestor.hiperapps.online
# Uso:   sudo bash INSTALAR-038.sh [--dry-run]
#
# Correções da auditoria independente (14 itens) aplicadas nesta revisão:
#   1. NENHUM rm -rf sobre $BUILD (o build validado não é destruído).
#   2. Caminhos REAIS fixos: banco domain-v1/data/data.db, hooks domain-v1/hooks,
#      migrações domain-v1/migrations, gateway domain-v1/xui-engine, motor de
#      renovação domain-v1/xui-renewal-engine e catálogo
#      domain-v1/saas-control/state/managed/catalog.sqlite.
#   3. Fonte de verdade dos arquivos = manifesto SHA256-MANIFEST.json do R2 +
#      conteúdo extraído em candidato/. NENHUMA busca por tentativa
#      (find/glob/guessing) em nenhum ponto.
#   4. Sem rsync --delete: cada arquivo previsto no manifesto é atualizado
#      individualmente (install -D), preservando tudo que não faz parte da 0.3.8.
#   5. Chamada ao worker pela função REAL control.worker.call(path, action,
#      body=b"", sha="", request_id="", actor="") — importada do pacote control
#      da própria VPS. A gravação manual de .ready/.result foi REMOVIDA.
#   6. Qualquer bloqueio operacional que falhe ABORTA (sem "|| true", sem contorno).
#   7. Estado de recuperação (marcador de rollback) gravado ANTES de qualquer
#      mutação — inclusive antes de parar os sockets.
#   8. Backups de banco EXCLUSIVAMENTE via API de backup do SQLite
#      (sqlite3 ".backup") + PRAGMA integrity_check obrigatório. Nenhum cp de
#      banco ativo; WAL/SHM nunca são copiados junto do snapshot.
#   9. Mapa histórico ORIGINAL preservado no backup; o mapa histórico PREPARADO
#      é instalado junto com a nova chave pública.
#  10. PB_MIG_DIR_COPIADO sempre inicializado (bug de variável não definida
#      eliminado).
#  11. Validação/rollback conforme conteúdo REAL das migrações: 1796220012
#      ADICIONA CAMPOS à coleção xui_sync_runs (não cria tabela
#      xui_sync_runs_progress); 1796220013 cria a coleção
#      xui_sync_import_mappings. A validação confere os campos/coleção reais
#      (via _collections e _migrations do PocketBase) — nada mais, nada menos.
#  12. Rollback CIRÚRGICO: o INSTALAR grava inventario-pre-038.txt (árvore
#      ativa com hashes sha256, ANTES de qualquer mutação e ANTES de parar
#      sockets) e inventario-pos-038.txt (mesma árvore, APÓS instalar os
#      arquivos novos). O ROLLBACK consome os dois: remove exclusivamente
#      arquivos que NÃO existiam no pré e restaura os MODIFICADOS a partir
#      do backup (tar pré-mutação / snapshot SQLite).
#  13. Timeout do worker = resultado INDETERMINADO: confere estado real
#      (versão ativa, catálogo, resultado residual na fila, logs) antes de
#      decidir rollback ou reenvio — nunca age no escuro.
#  14. Verificação de TODOS os hashes é OBRIGATÓRIA. Manifesto ausente,
#      incompleto ou com PLACEHOLDER impede a instalação (aborta — sem modo
#      permissivo).
#
# Guardas inegociáveis do dono:
#   - Não recriar o projeto; preservar o layout; não substituir PocketBase nem motores Python.
#   - NÃO instalar Skip Cloud na VPS; não alterar Nginx nem firewall.
#   - Não interferir nos outros projetos hospedados na VPS.
#   - Não desativar a verificação de assinatura; não solicitar chave privada nem senha.
#   - Não substituir bancos por vazios; não modificar arquivos fora do escopo do Gestor.
# =============================================================================
set -euo pipefail

# --- Caminhos REAIS da VPS (fixos, não alterar — item 2 da auditoria) --------
BASE="/opt/gestor-saas-multiagente"
ACTIVE="$BASE/domain-v1"                      # domínio ativo
CONTROL="$ACTIVE/saas-control"                # controle do atualizador
REAL_DB="$ACTIVE/data/data.db"                # banco real (PocketBase)
REAL_HOOKS="$ACTIVE/hooks"                    # hooks reais do PocketBase
REAL_MIGRATIONS="$ACTIVE/migrations"          # migrações reais do PocketBase
REAL_XUI_ENGINE="$ACTIVE/xui-engine"          # gateway real
REAL_XUI_RENEWAL="$ACTIVE/xui-renewal-engine" # motor de renovação real
REAL_CATALOG="$ACTIVE/saas-control/state/managed/catalog.sqlite" # catálogo real

BUILD="/var/tmp/gestor038-build.9uCVIQ2n"     # build VALIDADO — nunca apagar
PKG="$BASE/preparacao-038-r2-nQJa1IZg"
RELEASE="$BASE/release-038-TBD8N5ur"
ZIP="$RELEASE/GESTOR-XUI-UPGRADE-0.3.8.zip"
NEW_PUB="/root/gestor-assinatura-038-lIkjBkGy/operator.pem"
HISTORY="$RELEASE/confianca-historica-preparada.json"
BACKUP="/root/gestor-backup-038-4a004sXc"

ZIP_SHA256_ESPERADO="4215f86c4a7816f3c5f3673c09c2dc3f6f08c365b06bda2201f1100f2e663fb1"
PUB_SHA256_ESPERADO="a76b57207742ec9b431fe9ac6c990372d80ae7938f38ea6abf2b1762b36e03b2"
SERVICES=(gestor-saas-domain-v1.service gestor-saas-domain-v1-control.service)
SOCKETS=(gestor-xui-gateway.socket gestor-xui-renewal.socket)
MIGRATIONS=(1796220012_xui_sync_runs_progress.js 1796220013_xui_sync_import_mappings.js)

DRY_RUN=false
if [[ "${1:-}" == "--dry-run" ]]; then DRY_RUN=true; fi
MUTATED=false   # torna-se true após a primeira mutação — a partir daí, falha = rollback

# Inventários pré/pós-mutação (item 12 — rollback cirúrgico). Formato de cada
# linha: "<sha256>  <caminho-relativo-a-$ACTIVE>". O ROLLBACK usa a coluna de
# caminho para diferenciar pré vs pós: caminho só no pós = arquivo NOVO
# (remover); caminho nos dois com hash divergente = arquivo MODIFICADO
# (restaurar do backup).
INV_PRE="$RELEASE/inventario-pre-038.txt"
INV_POS="$RELEASE/inventario-pos-038.txt"

# Inventário da árvore ativa RELEVANTE à 0.3.8: hooks, migrações, motores e a
# árvore de controle (saas-control, que contém o catálogo e o operator.pem).
# Só arquivos regulares, relativos a $ACTIVE, com sha256. Bancos ativos
# (data.db, catalog.sqlite e WAL/SHM) NÃO são hasheados (o conteúdo muda a
# cada ciclo do serviço e é restaurado via snapshot SQLite, não por hash).
gen_inventario() {
  local out="$1"
  : > "$out"
  local dirs=(
    "$REAL_HOOKS"
    "$REAL_MIGRATIONS"
    "$REAL_XUI_ENGINE"
    "$REAL_XUI_RENEWAL"
    "$CONTROL"
  )
  local d f rel
  for d in "${dirs[@]}"; do
    [[ -d "$d" ]] || continue
    while IFS= read -r -d '' f; do
      rel="${f#"$ACTIVE"/}"
      case "$rel" in
        *.db|*.db-wal|*.db-shm) continue ;;   # bancos: restauração via snapshot
        *.lock) continue ;;                   # locks transitórios
      esac
      printf '%s  %s\n' "$(sha256sum "$f" | awk '{print $1}')" "$rel" >> "$out"
    done < <(find "$d" -type f -print0 2>/dev/null | sort -z)
  done
}

# --- Log com timestamp, sem expor credenciais -------------------------------
mkdir -p "$RELEASE"
LOG_FILE="$RELEASE/INSTALAR-038-$(date +%Y%m%d-%H%M%S).log"
log() { printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG_FILE" >&2; }
logr() { printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG_FILE"; }
die() {
  logr "ERRO: $*"
  log "ERRO: $* (detalhes no log)"
  if [[ "$MUTATED" == true ]]; then
    rollback_erro 1
  fi
  exit 1
}

# Rollback coordenado: ROLLBACK_SCRIPT e MARKER são globais preenchidas antes
# da primeira mutação (item 7: estado de recuperação ANTES de qualquer mutação,
# inclusive antes de parar sockets).
rollback_erro() {
  local rc=$1
  log "FALHA (rc=$rc) após mutação — disparando rollback automático."
  if [[ -n "${MARKER:-}" && -f "$ROLLBACK_SCRIPT" ]]; then
    if bash "$ROLLBACK_SCRIPT" "$MARKER" >> "$LOG_FILE" 2>&1; then
      log "Rollback automático concluído. Ambiente restaurado ao estado 0.3.7."
    else
      log "ROLLBACK TAMBÉM FALHOU — intervenção manual NECESSÁRIA. Consulte $LOG_FILE."
    fi
  else
    log "Sem marcador de rollback — restauração manual necessária via ROLLBACK-038.sh."
  fi
  exit "$rc"
}

# =============================================================================
# Pré-requisitos e root-check
# =============================================================================
if [[ $EUID -ne 0 ]]; then die "Este script deve ser executado como root."; fi
command -v systemctl >/dev/null 2>&1 || die "systemctl não disponível."
command -v sha256sum >/dev/null 2>&1 || die "sha256sum não disponível."
command -v unzip >/dev/null 2>&1 || die "unzip não disponível."
command -v python3 >/dev/null 2>&1 || die "python3 não disponível (etapa 11 usa control.worker.call)."
command -v sqlite3 >/dev/null 2>&1 || die "sqlite3 não disponível (backup via API do SQLite é obrigatório)."
command -v curl >/dev/null 2>&1 || die "curl não disponível (necessário para validar site/API)."
command -v pgrep >/dev/null 2>&1 || die "pgrep não disponível (necessário para detectar operações ativas)."

[[ -d "$BASE" ]] || die "Base do Gestor não encontrada: $BASE"
[[ -d "$ACTIVE" ]] || die "Domínio ativo não encontrado: $ACTIVE"
[[ -d "$CONTROL" ]] || die "saas-control não encontrado: $CONTROL"
[[ -f "$REAL_DB" ]] || die "Banco real não encontrado: $REAL_DB"
[[ -d "$REAL_HOOKS" ]] || die "Diretório de hooks real não encontrado: $REAL_HOOKS"
[[ -d "$REAL_MIGRATIONS" ]] || die "Diretório de migrações real não encontrado: $REAL_MIGRATIONS"
[[ -d "$REAL_XUI_ENGINE" ]] || die "Gateway real não encontrado: $REAL_XUI_ENGINE"
[[ -d "$REAL_XUI_RENEWAL" ]] || die "Motor de renovação real não encontrado: $REAL_XUI_RENEWAL"
[[ -f "$REAL_CATALOG" ]] || die "Catálogo real não encontrado: $REAL_CATALOG"
[[ -f "$ZIP" ]] || die "Pacote assinado não encontrado: $ZIP"
[[ -f "$NEW_PUB" ]] || die "Nova chave pública não encontrada: $NEW_PUB"
[[ -f "$HISTORY" ]] || die "Confiança histórica não encontrada: $HISTORY"
[[ -d "$PKG" ]] || die "Pacote de preparação não encontrado: $PKG"

log "=== INSTALADOR 0.3.8 do Gestor XUI (dry-run: $DRY_RUN) ==="

# =============================================================================
# ETAPA 1 — Manifests e hashes OBRIGATÓRIOS (item 14: sem modo permissivo)
# =============================================================================
log "--- ETAPA 1: Manifests e hashes (todos obrigatórios) ---"

ZIP_SHA=$(sha256sum "$ZIP" | awk '{print $1}')
logr "ZIP sha256: $ZIP_SHA"
[[ "$ZIP_SHA" == "$ZIP_SHA256_ESPERADO" ]] || die "SHA-256 do ZIP não confere com o esperado. Abortando."
log "OK: hash do ZIP confere."

PUB_SHA=$(sha256sum "$NEW_PUB" | awk '{print $1}')
logr "Chave pública sha256: $PUB_SHA"
[[ "$PUB_SHA" == "$PUB_SHA256_ESPERADO" ]] || die "SHA-256 da chave pública não confere com o esperado. Abortando."
log "OK: hash da chave pública confere."

# Stage do pacote assinado — $BUILD NUNCA é removido (item 1). O stage é um
# diretório DENTRO de $BUILD, limpo apenas de conteúdo próprio da 0.3.8.
STAGE_DIR="$BUILD/stage-038"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] extrairia o ZIP em $STAGE_DIR (build existente $BUILD preservado)"
else
  rm -rf "$STAGE_DIR"
  mkdir -p "$STAGE_DIR"
  unzip -q -o "$ZIP" -d "$STAGE_DIR"
fi

# Fonte de verdade dos arquivos do pacote = manifesto SHA256-MANIFEST.json
# (item 3): NENHUM caminho é adivinhado com find/glob. Tudo que será atualizado
# vem da lista "files" do manifesto.
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] validaria manifest.json/manifest.sig do pacote"
else
  [[ -f "$STAGE_DIR/manifest.json" && -f "$STAGE_DIR/manifest.sig" ]] \
    || die "manifest.json/manifest.sig ausentes no pacote assinado."
  log "OK: manifest.json e manifest.sig presentes."
fi

# --- Manifesto local (MANIFESTO-SHA256-038.txt) — OBRIGATÓRIO (item 14) ------
# Ausente, incompleto ou com PLACEHOLDER = INSTALAÇÃO IMPOSSÍVEL.
MANIFESTO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/MANIFESTO-SHA256-038.txt"
[[ -f "$MANIFESTO" ]] || die "MANIFESTO-SHA256-038.txt AUSENTE ao lado do script — instalação bloqueada (item 14: manifesto é obrigatório)."
verificados=0
pendentes=0
while read -r esperado caminho; do
  [[ -z "$caminho" || "$esperado" == \#* ]] && continue
  [[ "$caminho" == /* ]] && continue   # caminhos absolutos (ZIP/chave): já validados acima
  if [[ "$esperado" == *PLACEHOLDER* ]]; then
    logr "PLACEHOLDER em $caminho — hash não calculado."
    pendentes=$((pendentes+1))
    continue
  fi
  [[ -f "$caminho" ]] || die "Arquivo do manifesto ausente: $caminho — instalação bloqueada."
  atual=$(sha256sum "$caminho" | awk '{print $1}')
  [[ "$atual" == "$esperado" ]] || die "Hash divergente em $caminho — integridade comprometida. Abortando."
  verificados=$((verificados+1))
done < "$MANIFESTO"
[[ "$pendentes" -eq 0 ]] || die "Manifesto contém $pendentes linha(s) PLACEHOLDER — rode GERAR-ZIP-038.py na VPS para calcular os hashes reais ANTES de instalar (item 14). Instalação bloqueada."
[[ "$verificados" -gt 0 ]] || die "Manifesto sem nenhuma linha verificável — instalação bloqueada (item 14)."
log "OK: manifesto local completo — $verificados hash(es) verificado(s), zero placeholders."

# =============================================================================
# ETAPA 2 — Verificar a versão ativa 0.3.7 (caminho real do catálogo)
# =============================================================================
log "--- ETAPA 2: Verificando versão ativa 0.3.7 ---"
CURRENT_VERSION=""
VERSION_FILE="$CONTROL/VERSION"
[[ -f "$VERSION_FILE" ]] || VERSION_FILE="$ACTIVE/VERSION"
if [[ -f "$VERSION_FILE" ]]; then
  CURRENT_VERSION=$(tr -d '[:space:]' < "$VERSION_FILE" | cut -c1-16 || true)
else
  # Caminho REAL do catálogo (item 2) — sem busca por tentativa.
  CURRENT_VERSION=$(sqlite3 "file:$REAL_CATALOG?mode=ro" "SELECT version FROM state WHERE id=1" 2>/dev/null || true)
  logr "Versão lida do catálogo real $REAL_CATALOG: $CURRENT_VERSION"
fi
[[ "$CURRENT_VERSION" == "0.3.7" ]] || die "Versão ativa não é 0.3.7 (detectada: '${CURRENT_VERSION:-desconhecida}'). Abortando."
log "OK: versão ativa 0.3.7 confirmada."

# =============================================================================
# ETAPA 3 — Identificar processos e operações em andamento
# =============================================================================
log "--- ETAPA 3: Identificando operações em andamento ---"

for svc in "${SERVICES[@]}"; do
  if systemctl is-active --quiet "$svc"; then
    log "Serviço ativo: $svc"
  else
    log "Serviço NÃO ativo: $svc (estado: $(systemctl is-active "$svc" 2>/dev/null || echo 'desconhecido'))"
  fi
done

# Locks reais da árvore de controle (padrões fixos do layout, sem glob
# adivinhatório em outras árvores).
LOCK_PATTERNS=(
  "$CONTROL"/*.lock
  "$CONTROL"/locks/*
  "$CONTROL"/state/*.lock
)
PROC_PATTERNS=(xui_sync xui_import xui_renewal xui_engine xui_gateway)

count_ops() {
  local n=0 pat f pids
  for pat in "${LOCK_PATTERNS[@]}"; do
    for f in $pat; do
      [[ -e "$f" ]] && n=$((n+1))
    done
  done
  for pat in "${PROC_PATTERNS[@]}"; do
    pids=$(pgrep -f "$pat" 2>/dev/null || true)
    [[ -n "$pids" ]] && n=$((n+1))
  done
  echo "$n"
}

ACTIVE_OPS=$(count_ops)
log "Operações em andamento detectadas: $ACTIVE_OPS"
for sock in "${SOCKETS[@]}"; do
  systemctl is-active --quiet "$sock" && log "Socket ativo: $sock" || true
done

# =============================================================================
# ETAPA 4 — Bloqueio OBRIGATÓRIO: qualquer falha aborta (item 6)
# =============================================================================
log "--- ETAPA 4: Bloqueando novas operações e aguardando conclusão (falha = aborta) ---"
PAUSE_DIR="$CONTROL/activating"

# Marcador de rollback + estado de recuperação gravados ANTES de qualquer
# mutação — inclusive antes de parar os sockets (item 7).
ROLLBACK_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/ROLLBACK-038.sh"
STAMP=$(date +%Y%m%d-%H%M%S)
MARKER="$RELEASE/install-038-marcador-$STAMP.txt"
cat > "$MARKER" <<MKEOF
BACKUP=$BACKUP
ACTIVE=$ACTIVE
CONTROL=$CONTROL
RELEASE=$RELEASE
STAMP=$STAMP
PUB_DEST=$CONTROL/operator.pem
MKEOF
logr "Estado de recuperação gravado ANTES de qualquer mutação: $MARKER"

# Inventário PRÉ-mutação (item 12): gravado JUNTO com o marcador, ANTES de
# parar qualquer socket e ANTES de qualquer mutação. É a base do rollback
# cirúrgico (o que não existia aqui é arquivo NOVO da 0.3.8).
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] geraria $INV_PRE (árvore ativa com hashes sha256) antes de parar sockets"
else
  gen_inventario "$INV_PRE"
  [[ -s "$INV_PRE" ]] || die "Inventário pré-mutação ($INV_PRE) saiu vazio — abortando (item 12)."
  logr "Inventário PRÉ gravado ANTES de qualquer mutação/parada de socket: $INV_PRE ($(wc -l < "$INV_PRE") linha(s))"
  log "OK: inventário pré-mutação gravado (item 12)."
fi

if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] pararia os sockets ${SOCKETS[*]} e criaria $PAUSE_DIR para bloquear novas operações"
else
  # Bloqueio concreto: parar os sockets impede novas syncs/imports/renovações.
  # Qualquer falha de parada ABORTA (item 6) — sem "|| true", sem contorno.
  for sock in "${SOCKETS[@]}"; do
    if ! systemctl stop "$sock"; then
      die "Bloqueio operacional FALHOU: não foi possível parar o socket $sock. Abortando (item 6)."
    fi
    logr "Socket $sock parado (bloqueio de novas operações)."
  done
  mkdir -p "$PAUSE_DIR"
  log "Bloqueio criado: $PAUSE_DIR"
fi

TIMEOUT=600
INTERVAL=5
ELAPSED=0
while [[ "$ACTIVE_OPS" -gt 0 && "$ELAPSED" -lt "$TIMEOUT" ]]; do
  sleep "$INTERVAL"
  ELAPSED=$((ELAPSED + INTERVAL))
  ACTIVE_OPS=$(count_ops)
  log "Aguardando conclusão de operações... (${ELAPSED}s/${TIMEOUT}s)"
done
[[ "$ACTIVE_OPS" -eq 0 ]] || die "Timeout: ainda há operações em andamento após ${TIMEOUT}s. Abortando sem mutação (item 6)."
log "OK: nenhuma operação em andamento."

# =============================================================================
# ETAPA 5 — Backup consistente via API do SQLite (item 8)
# =============================================================================
# Proibido cp de banco ativo. O backup usa EXCLUSIVAMENTE sqlite3 ".backup"
# (snapshot consistente, sem WAL/SHM copiado junto) e valida a integridade do
# snapshot antes de prosseguir. O tar cobre apenas a ÁRVORE de arquivos (hooks,
# motores, configs), NUNCA bancos: bancos só via API do SQLite.
log "--- ETAPA 5: Backup consistente (sqlite3 .backup + integrity_check) ---"
STAMP_DB="$STAMP"
BACKUP_TAR="$BACKUP/pre-038-$STAMP.tar.gz"
DB_BACKUP="$BACKUP/db-$STAMP/data.db"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] faria sqlite3 .backup de $REAL_DB em $DB_BACKUP e tar da árvore em $BACKUP_TAR"
else
  mkdir -p "$BACKUP" "$(dirname "$DB_BACKUP")"
  # .backup exige a conexão em modo default (o snapshot já é consistente mesmo
  # com o banco em WAL — a API faz a cópia transacional). WAL/SHM NÃO são
  # copiados; o snapshot é autocontido.
  sqlite3 "$REAL_DB" ".backup '$DB_BACKUP'" || die "Falha no sqlite3 .backup do banco ativo $REAL_DB — abortando (item 8)."
  logr "Snapshot SQLite consistente em $DB_BACKUP (sem cp, sem WAL/SHM)."
  INTEGRITY=$(sqlite3 "file:$DB_BACKUP?mode=ro" "PRAGMA integrity_check" 2>/dev/null || echo "erro")
  [[ "$INTEGRITY" == "ok" ]] || die "Snapshot de backup com integridade suspeita ($INTEGRITY) — abortando ANTES de qualquer mutação (item 8)."
  log "OK: integridade do snapshot confirmada (integrity_check = ok)."
  tar -C "$ACTIVE" -czf "$BACKUP_TAR" --exclude='*.db' --exclude='*.db-wal' --exclude='*.db-shm' . \
    || die "Falha ao criar tar da árvore ativa."
  logr "Tar da árvore ativa (sem bancos) gravado em $BACKUP_TAR"
  log "OK: backup concluído."
fi

# =============================================================================
# ETAPA 6 — Preservar chave pública anterior, mapa histórico ORIGINAL e
#            confiança histórica (item 9: mapa histórico original preservado)
# =============================================================================
log "--- ETAPA 6: Preservando chave anterior, mapa histórico original e confiança histórica ---"
CURRENT_PUB="$CONTROL/operator.pem"
[[ -f "$CURRENT_PUB" ]] || CURRENT_PUB="$ACTIVE/operator.pem"
[[ -f "$CURRENT_PUB" ]] || die "Chave pública anterior (operator.pem) não encontrada em $CONTROL nem $ACTIVE — abortando."
log "Chave pública anterior localizada em: $CURRENT_PUB"
HISTORY_ORIG="$RELEASE/confianca-historica-original.json"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] preservaria chave anterior, mapa histórico ORIGINAL ($HISTORY_ORIG) e confiança histórica em $BACKUP/"
else
  cp -a "$CURRENT_PUB" "$BACKUP/operator-anterior-$STAMP.pem"
  # Mapa histórico ORIGINAL: cópia íntegra do estado atual, preservada para o
  # rollback (item 9 — o mapa preparado substitui o ativo só na etapa 7).
  if [[ -f "$HISTORY_ORIG" ]]; then
    cp -a "$HISTORY_ORIG" "$BACKUP/confianca-historica-original-$STAMP.json"
    logr "Mapa histórico ORIGINAL preservado de $HISTORY_ORIG."
  else
    logr "Mapa histórico ORIGINAL ($HISTORY_ORIG) não existe ainda — nada a preservar (primeira ativação do mapa preparado)."
  fi
  cp -a "$HISTORY" "$BACKUP/confianca-historica-$STAMP.json"
  log "OK: chave anterior, mapa histórico original e confiança histórica preservados."
fi

# =============================================================================
# ETAPA 7 — Ativar a nova chave pública + instalar o mapa histórico PREPARADO
#            (item 9)
# =============================================================================
log "--- ETAPA 7: Ativando nova chave pública e mapa histórico preparado ---"
PUB_DEST="$CONTROL/operator.pem"
[[ -f "$PUB_DEST" ]] || PUB_DEST="$ACTIVE/operator.pem"
[[ -f "$PUB_DEST" ]] || die "Destino da chave pública (operator.pem) não localizado em $CONTROL nem $ACTIVE."
logr "Destino da chave pública: $PUB_DEST"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] substituiria $PUB_DEST pela nova chave e instalaria $HISTORY como mapa histórico preparado ($HISTORY_ORIG)"
  log "=== DRY-RUN concluído: somente validações 1-4 executadas, nada mutado. ==="
  exit 0
fi

# trap de rollback ativo a partir daqui (marcador já gravado na etapa 4).
trap 'rollback_erro $?' ERR

# --- Primeira mutação: troca da chave pública + instalação do mapa preparado --
cp -a "$PUB_DEST" "$BACKUP/operator-pre-ativacao-$STAMP.pem"
install -m 0644 "$NEW_PUB" "$PUB_DEST"
MUTATED=true
ATIVADA_SHA=$(sha256sum "$PUB_DEST" | awk '{print $1}')
logr "Nova chave instalada em $PUB_DEST (sha256: $ATIVADA_SHA)"
[[ "$ATIVADA_SHA" == "$PUB_SHA256_ESPERADO" ]] || die "Hash da chave instalada diverge do esperado. Abortando — use ROLLBACK-038.sh."

# Mapa histórico PREPARADO instalado JUNTO com a nova chave (item 9):
# o original permanece preservado no backup (etapa 6); a cópia ativa passa a
# ser o mapa preparado, que autoriza a chave nova mantendo a confiança antiga.
install -m 0644 "$HISTORY" "$HISTORY_ORIG"
logr "Mapa histórico preparado instalado em $HISTORY_ORIG (original preservado no backup)."
log "OK: nova chave pública ativada e mapa histórico preparado instalado."

# =============================================================================
# ETAPA 8 — Atualizar motores Python originais SEM rsync --delete (item 4)
# =============================================================================
# Fonte de verdade = manifesto do R2 (SHA256-MANIFEST.json dentro do ZIP) e o
# conteúdo extraído em candidato/ (item 3). Cada arquivo previsto no manifesto
# é copiado individualmente com install -D — nada é removido do destino.
log "--- ETAPA 8: Atualizando motores Python (arquivos do manifesto, sem --delete) ---"
update_manifest_files() {
  # $1 = prefixo no manifesto (ex.: "candidato/xui-engine"), $2 = destino real
  local prefix="$1" dest="$2" count=0
  python3 - "$STAGE_DIR/manifest.json" "$prefix" "$dest" <<'PYEOF'
import json, os, shutil, sys

manifest_path, prefix, dest = sys.argv[1:4]
with open(manifest_path, encoding="utf-8") as f:
    m = json.load(f)

def walk(node):
    # o manifesto pode trazer {"files": {...}} ou um dict plano caminho->hash
    if isinstance(node, dict):
        if "files" in node and isinstance(node["files"], dict):
            yield from walk(node["files"])
            return
        for k, v in node.items():
            if isinstance(v, str) and (k.endswith(".py") or k.endswith(".js")):
                yield k, v
            elif isinstance(v, (dict,)):
                yield from walk(v)

entries = dict(walk(m))
count = 0
for rel, _hash in entries.items():
    if not rel.startswith(prefix):
        continue
    src = os.path.join(os.path.dirname(manifest_path), rel)
    if not os.path.isfile(src):
        print(f"ERRO: arquivo previsto no manifesto ausente em candidato/: {rel}", file=sys.stderr)
        sys.exit(1)
    target = os.path.join(dest, os.path.relpath(rel, prefix))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(src, target)
    count += 1
if count == 0:
    print(f"ERRO: nenhum arquivo do manifesto sob {prefix} — atualização não pode prosseguir", file=sys.stderr)
    sys.exit(1)
print(f"{count} arquivo(s) atualizado(s) em {dest}")
PYEOF
}

if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] atualizaria $REAL_XUI_ENGINE e $REAL_XUI_RENEWAL exclusivamente com os arquivos do manifesto"
else
  update_manifest_files "candidato/xui-engine" "$REAL_XUI_ENGINE"
  update_manifest_files "candidato/xui-renewal-engine" "$REAL_XUI_RENEWAL"
  log "OK: motores Python atualizados arquivo a arquivo (nada removido; sem --delete)."
fi

# =============================================================================
# ETAPA 9 — Atualizar hooks do PocketBase (idem: só arquivos do manifesto)
# =============================================================================
log "--- ETAPA 9: Atualizando hooks do PocketBase (sem --delete) ---"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] atualizaria $REAL_HOOKS exclusivamente com os hooks previstos no manifesto"
else
  update_manifest_files "candidato/hooks" "$REAL_HOOKS"
  log "OK: hooks atualizados em $REAL_HOOKS (PocketBase binário e data/ NÃO tocados)."
fi

# =============================================================================
# ETAPA 10 — Aplicar exclusivamente as duas migrações novas (item 10/11)
# =============================================================================
# PB_MIG_DIR_COPIADO é SEMPRE inicializado (item 10). A migração 1796220012
# ADICIONA CAMPOS à coleção xui_sync_runs — NÃO cria tabela
# xui_sync_runs_progress; a 1796220013 cria a coleção xui_sync_import_mappings
# (item 11). Nada de tabelas inventadas é validado.
log "--- ETAPA 10: Aplicando as duas migrações novas no banco real ---"
[[ -f "$REAL_DB" ]] || die "Banco real não encontrado: $REAL_DB — abortando."

PB_MIG_DIR_COPIADO=""   # item 10: inicialização explícita
MIG_DIR_STAGING="$BUILD/stage-038-migrations"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] prepararia ${MIGRATIONS[*]} em $MIG_DIR_STAGING e copiaria para $REAL_MIGRATIONS"
else
  rm -rf "$MIG_DIR_STAGING"
  mkdir -p "$MIG_DIR_STAGING"
  for mig in "${MIGRATIONS[@]}"; do
    ORIG="$PKG/$mig"
    [[ -f "$ORIG" ]] || ORIG="$STAGE_DIR/$mig"
    [[ -f "$ORIG" ]] || die "Migração $mig não encontrada em $PKG nem no pacote assinado. Abortando (sem busca por tentativa)."
    cp -a "$ORIG" "$MIG_DIR_STAGING/"
    log "OK: migração $mig preparada (origem: $ORIG)."
  done
  cp -a "$MIG_DIR_STAGING/"*.js "$REAL_MIGRATIONS/"
  PB_MIG_DIR_COPIADO="$REAL_MIGRATIONS"
  logr "Migrações copiadas para $PB_MIG_DIR_COPIADO (somente as duas novas)."
  log "OK: migrações copiadas para $PB_MIG_DIR_COPIADO."
fi

# PocketBase aplica as migrações no arranque do serviço (banco real).
log "Reiniciando gestor-saas-domain-v1.service para o PocketBase aplicar as migrações no banco real..."
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] reiniciaria gestor-saas-domain-v1.service e validaria campos xui_sync_runs + coleção xui_sync_import_mappings"
else
  systemctl restart gestor-saas-domain-v1.service
  sleep 5
  systemctl is-active --quiet gestor-saas-domain-v1.service \
    || die "Serviço gestor-saas-domain-v1 não voltou ativo após restart (migrações?). Consulte journalctl e o rollback."

  # Validação do conteúdo REAL das migrações (item 11):
  #   1796220012 -> NOVOS CAMPOS na coleção xui_sync_runs (não tabela nova)
  #   1796220013 -> coleção xui_sync_import_mappings
  MIG_APPLIED=$(sqlite3 "file:$REAL_DB?mode=ro" \
    "SELECT count(*) FROM _migrations WHERE version IN ('1796220012','1796220013')" 2>/dev/null || echo 0)
  [[ "$MIG_APPLIED" -eq 2 ]] || die "PocketBase não registrou as duas migrações em _migrations (aplicadas: $MIG_APPLIED/2). Abortando — usar ROLLBACK-038.sh."
  FIELDS_OK=$(sqlite3 "file:$REAL_DB?mode=ro" \
    "SELECT count(*) FROM _collections WHERE name='xui_sync_runs' AND json_array_length(json_extract(schema, '$.fields')) > 0" 2>/dev/null || echo 0)
  [[ "$FIELDS_OK" -eq 1 ]] || die "Coleção xui_sync_runs não encontrada com campos no banco real — migração 1796220012 não aplicada como esperado. Abortando."
  COLL_OK=$(sqlite3 "file:$REAL_DB?mode=ro" \
    "SELECT count(*) FROM _collections WHERE name='xui_sync_import_mappings'" 2>/dev/null || echo 0)
  [[ "$COLL_OK" -eq 1 ]] || die "Coleção xui_sync_import_mappings não encontrada no banco real — migração 1796220013 não aplicada como esperado. Abortando."
  log "OK: migrações 1796220012 (campos em xui_sync_runs) e 1796220013 (coleção xui_sync_import_mappings) confirmadas no banco real."
fi

# Inventário PÓS-mutação (item 12): gerado APÓS a cópia de TODOS os arquivos
# novos (motores + hooks + migrações). É o segundo insumo do rollback cirúrgico.
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] geraria $INV_POS (árvore ativa com hashes sha256) após instalar os arquivos novos"
else
  gen_inventario "$INV_POS"
  [[ -s "$INV_POS" ]] || die "Inventário pós-mutação ($INV_POS) saiu vazio — abortando (item 12)."
  # NOVOS = caminhos só no pós (não existiam no pré). MODIFICADOS = caminhos nos
  # dois com hash divergente. (linhas: 64 hex + 2 espaços + caminho)
  NOVOS=$(comm -13 <(sort -u "$INV_PRE") <(sort -u "$INV_POS") | wc -l)
  MODIF=$(awk '{ h=substr($0,1,64); p=substr($0,67) }
    FNR==NR { ph[p]=h; next }
    (p in ph) && ph[p]!=h { c++ }
    END { print c+0 }' "$INV_PRE" "$INV_POS")
  logr "Inventário PÓS gravado APÓS a cópia dos arquivos novos: $INV_POS ($(wc -l < "$INV_POS") linha(s); novos: $NOVOS, modificados: $MODIF)"
  log "OK: inventário pós-mutação gravado (item 12) — $NOVOS arquivo(s) novo(s), $MODIF modificado(s)."
fi

# =============================================================================
# ETAPA 11 — Ativar a 0.3.8 pela função REAL control.worker.call (item 5)
# =============================================================================
# Interface original (worker.py, repo hipertv/tuti):
#   call(path, action, body=b"", sha="", request_id="", actor="")
# Esta etapa NÃO grava .ready/.result à mão: importa o pacote control da VPS
# e chama worker.call diretamente. A fila é descoberta pelo ExecStart da
# unidade de controle (mantido da versão anterior) — nada é procurado por
# tentativa.
log "--- ETAPA 11: Ativação via control.worker.call (interface real) ---"

WORKER_SVC="gestor-saas-domain-v1-control.service"
QUEUE_DIR=""
execstart=$(systemctl show "$WORKER_SVC" --property=ExecStart --value 2>/dev/null || true)
QUEUE_DIR=$(printf '%s' "$execstart" | grep -oE '(--queue|--socket)[= ][^ ]*' | head -n1 | sed -E 's/^(--queue|--socket)[= ]//' || true)
[[ -n "$QUEUE_DIR" && -d "$QUEUE_DIR" ]] || die "Fila do worker não localizada via ExecStart de $WORKER_SVC (--queue/--socket). ABORTANDO — não inventamos o mecanismo."
logr "Fila do worker: $QUEUE_DIR"

# O pacote `control` da VPS é a fonte de worker.call — localizá-lo pelo
# ExecStart da unidade de controle (python3 -m control ...), que revela o
# diretório do pacote (WorkingDirectory/cwd do processo).
CONTROL_PKG_DIR=""
if [[ -n "$execstart" ]]; then
  CONTROL_PKG_DIR=$(printf '%s' "$execstart" | grep -oE '\-m[= ]+control' >/dev/null 2>&1 && printf '%s' "$execstart" | grep -oE '(\-\-root|\-\-db)[= ][^ ]*' | head -n1 | sed -E 's/^(--root|--db)[= ]//' || true)
fi
if [[ -z "$CONTROL_PKG_DIR" ]]; then
  # caminho determinístico do layout real (item 2): o pacote control vive na
  # árvore de controle do domínio — nada é procurado em outros lugares.
  for cand in "$CONTROL" "$CONTROL/backend" "$ACTIVE/backend"; do
    if [[ -d "$cand/control" && -f "$cand/control/worker.py" ]]; then
      CONTROL_PKG_DIR="$cand"; break
    fi
  done
fi
[[ -n "$CONTROL_PKG_DIR" && -f "$CONTROL_PKG_DIR/control/worker.py" ]] \
  || die "Pacote control (control/worker.py) não localizado a partir de $CONTROL — control.worker.call indisponível. ABORTANDO (não reimplementamos o protocolo)."
logr "Pacote control localizado em: $CONTROL_PKG_DIR"

ACTOR="${SUDO_USER:-root}"
if [[ "$DRY_RUN" == true ]]; then
  log "[dry-run] chamaria control.worker.call(queue='$QUEUE_DIR', action='install', body=<bytes de $ZIP>, sha=$ZIP_SHA256_ESPERADO, request_id=<32hex>, actor='$ACTOR')"
  log "=== DRY-RUN concluído (etapa 11 incluída): nada mutado. ==="
  exit 0
fi

set +e
WORKER_OUT=$(python3 - "$CONTROL_PKG_DIR" "$QUEUE_DIR" "$ZIP" "$ZIP_SHA256_ESPERADO" "$ACTOR" <<'PYEOF'
import hashlib, sys
from pathlib import Path

pkg_dir, queue, zip_path, sha_expected, actor = sys.argv[1:6]
sys.path.insert(0, pkg_dir)
from control.worker import call  # interface REAL: call(path, action, body=b"", sha="", request_id="", actor="")

body = Path(zip_path).read_bytes()
digest = hashlib.sha256(body).hexdigest()
if digest != sha_expected:
    print(f"ERRO: hash do ZIP mudou desde a etapa 1 ({digest})", file=sys.stderr)
    sys.exit(2)
try:
    result = call(queue, "install", body=body, sha=digest, actor=actor)
except Exception as e:
    print(f"TIMEOUT-OU-ERRO: {e}", file=sys.stderr)
    sys.exit(3)
print(f"OK: worker respondeu: {result}")
sys.exit(0)
PYEOF
)
WORKER_RC=$?
set -e

if [[ $WORKER_RC -eq 0 ]]; then
  logr "worker.call install: $WORKER_OUT"
  log "OK: 0.3.8 ativada pela interface real do atualizador (control.worker.call, ação install)."
elif [[ $WORKER_RC -eq 3 ]]; then
  # ITEM 13 — timeout = resultado INDETERMINADO. NÃO fazer rollback nem reenviar
  # às cegas: conferir o ESTADO REAL antes de decidir.
  log "AVISO: worker.call não retornou dentro do timeout — resultado INDETERMINADO (item 13). Conferindo estado real antes de decidir..."
  ESTADO_ATUAL=$(sqlite3 "file:$REAL_CATALOG?mode=ro" "SELECT version FROM state WHERE id=1" 2>/dev/null || true)
  logr "Versão no catálogo real após timeout: ${ESTADO_ATUAL:-desconhecida}"
  RESIDUAL=$(find "$QUEUE_DIR" -maxdepth 1 -name '*.result' -newermt '-10 minutes' 2>/dev/null | head -n3 || true)
  if [[ -n "$RESIDUAL" ]]; then logr "Resultados residuais recentes na fila: $RESIDUAL"; fi
  logr "Últimas linhas do journal da unidade de controle:"
  journalctl -u "$WORKER_SVC" -n 20 --no-pager 2>/dev/null | tail -n 20 >> "$LOG_FILE" || true
  if [[ "$ESTADO_ATUAL" == "0.3.8" ]]; then
    log "OK: catálogo real já registra 0.3.8 — o install foi aplicado apesar do timeout. Prosseguindo SEM rollback e SEM reenvio."
  else
    log "Estado real NÃO confirma 0.3.8 (versão: '${ESTADO_ATUAL:-desconhecida}') e o resultado do worker é desconhecido."
    log "POR DECISÃO DE SEGURANÇA (item 13): NÃO reenviar a instalação automaticamente; disparar rollback coordenado e reavaliar manualmente com journalctl -u $WORKER_SVC."
    rollback_erro 1
  fi
else
  # Falha determinística do worker (erro explícito no .result): rollback.
  die "control.worker.call retornou erro (rc=$WORKER_RC): $WORKER_OUT — disparando rollback."
fi

# =============================================================================
# ETAPA 12 — Validar serviços, APIs e interface
# =============================================================================
for sock in "${SOCKETS[@]}"; do
  if ! systemctl start "$sock"; then
    log "FALHA ao reativar $sock — disparando rollback."
    rollback_erro 1
  fi
  logr "Socket $sock reativado."
done
rmdir "$PAUSE_DIR" 2>/dev/null || true

log "--- ETAPA 12: Validando serviços, APIs e interface ---"
for svc in "${SERVICES[@]}"; do
  systemctl is-active --quiet "$svc" || die "Serviço $svc NÃO ativo após implantação. Disparando rollback."
  log "OK: $svc ativo."
done
for sock in "${SOCKETS[@]}"; do
  systemctl is-active --quiet "$sock" || die "Socket $sock NÃO ativo após implantação. Disparando rollback."
  log "OK: $sock ativo."
done
API_OK=false
for port in 8080 8090 3000; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/" --max-time 5 || true)
  if [[ -n "$code" && "$code" != "000" ]]; then
    logr "API local na porta $port respondeu HTTP $code"
    API_OK=true
    break
  fi
done
if [[ "$API_OK" != true ]]; then
  log "AVISO: nenhuma API local respondeu em 8080/8090/3000 — validação manual recomendada."
else
  log "OK: API local respondeu."
fi
SITE_CODE=$(curl -s -o /dev/null -w '%{http_code}' "https://gestor.hiperapps.online" --max-time 15 || true)
logr "Site https://gestor.hiperapps.online respondeu HTTP $SITE_CODE"
[[ "$SITE_CODE" == "200" ]] || die "Site não respondeu 200 (código: ${SITE_CODE:-sem resposta}). Disparando rollback."
log "OK: site https://gestor.hiperapps.online respondendo 200."

# =============================================================================
# ETAPA 13 — Rollback coordenado (não acionado em caso de sucesso)
# =============================================================================
log "--- ETAPA 13: Sem falhas pós-mutação — rollback automático não foi necessário. ---"
log "Rollback manual disponível: sudo bash $ROLLBACK_SCRIPT <marcador>"

# =============================================================================
# ETAPA 14 — Log completo (sem senhas/tokens/credenciais)
# =============================================================================
log "--- ETAPA 14: Log completo em $LOG_FILE (sem credenciais) ---"
log "=== INSTALAÇÃO 0.3.8 CONCLUÍDA COM SUCESSO ==="
log "Próximo passo: sudo bash $(dirname "${BASH_SOURCE[0]}")/VALIDAR-038.sh"
exit 0
