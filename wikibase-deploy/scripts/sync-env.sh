#!/usr/bin/env bash
# Sync the wiki CONTENT between LOCAL (localhost:8091) and PRODUCTION (corpus.metamute.org).
# Runs on Linux and in WSL; on Windows, sync-env.ps1 calls this script through WSL.
# Run by an operator when needed. Whole-database replace of the TARGET, in one direction:
#
#   bash scripts/sync-env.sh local-to-prod             # publish local content to the server
#   bash scripts/sync-env.sh prod-to-local             # refresh local from the server
#   bash scripts/sync-env.sh local-to-prod --dry-run   # dump + compare counts only, change no content
#
# Options: --host HOST  --user USER  --key FILE (default ~/.ssh/id_wikibase_sync)
#
# What is copied: all wiki content (items, properties, wiki pages, revisions, logs, ...).
# What is NOT copied (each side keeps its own): user accounts and passwords, OAuth
# consumers (QuickStatements), caches, job queue, .env, uploaded files (image volume).
#
# Safety: the target is full-dumped first (local: backups/sync/, server:
# /var/backups/mute-wikibase/pre-sync-*.sql.gz); you must type SYNC to proceed; the
# script refuses an empty source, and the restore aborts if the two sides' user tables
# differ. After the restore the target's search index is rebuilt and its SPARQL store
# (WDQS) is reset and reloads by itself (a minute or two; SPARQL results lag until then).
#
# Last-writer-wins: anything edited on the TARGET since the last sync is overwritten
# (recoverable from the safety backup). Do not edit both sides between syncs.
set -euo pipefail

scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
deploy="$(dirname -- "$scripts")"
sync_dir="$deploy/backups/sync"
stamp="$(date +%Y%m%d-%H%M%S)"
local_project=mute-wikibase-local
local_mysql="$local_project-mysql-1"
local_wb="$local_project-wikibase-1"
compose=(docker compose -f "$deploy/wikibase-suite/docker-compose.yml" -f "$deploy/docker-compose.override.local.yml"
         --project-directory "$deploy/wikibase-suite")
remote_root=/opt/mute-wikibase

step() { printf '\n=== %s ===\n' "$*"; }
fail() { echo "[ERROR] $*" >&2; exit 1; }

direction=""
dry_run=false
prod_host=178.105.222.174
prod_user=root
prod_key="$HOME/.ssh/id_wikibase_sync"
while [ $# -gt 0 ]; do
  case "$1" in
    local-to-prod|prod-to-local) direction="$1"; shift ;;
    --dry-run) dry_run=true; shift ;;
    --host) prod_host="${2:?--host needs a value}"; shift 2 ;;
    --user) prod_user="${2:?--user needs a value}"; shift 2 ;;
    --key)  prod_key="${2:?--key needs a value}"; shift 2 ;;
    *) fail "unknown argument '$1' (use local-to-prod|prod-to-local, --dry-run, --host, --user, --key)" ;;
  esac
done
[ -n "$direction" ] || fail "say which way to sync: local-to-prod or prod-to-local"

work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

# ---------------------------------------------------------------- ssh
[ -f "$prod_key" ] || fail "SSH key not found: $prod_key (use --key FILE)"
ssh_opts=(-o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3)
known_hosts="$(dirname -- "$prod_key")/known_hosts"
if [ -f "$known_hosts" ]; then
  ssh_opts+=(-o "UserKnownHostsFile=\"$known_hosts\" ~/.ssh/known_hosts")
fi
# ssh refuses a key that others can read, which is how WSL shows every file on a Windows drive.
if [ -n "$(find -L "$prod_key" -perm /077)" ]; then
  install -m 600 -- "$prod_key" "$work/key"
  prod_key="$work/key"
fi
ssh_opts+=(-i "$prod_key")

# remote TIMEOUT COMMAND: shows the output and keeps a copy in $work/remote.out
remote() {
  local rc=0
  timeout "$1" ssh -n "${ssh_opts[@]}" "$prod_user@$prod_host" "$2" 2>&1 | tee "$work/remote.out" || rc=$?
  [ "$rc" -ne 124 ] || fail "remote command timed out after $1 s: $2"
  return "$rc"
}
# remote_step MARKER TIMEOUT COMMAND: also requires the success line that server-sync.sh prints
remote_step() {
  remote "$2" "$3" || fail "server step '$1' failed."
  grep -qF "SYNC-OK: $1" "$work/remote.out" || fail "server step '$1' did not report success."
}
push() { timeout "$3" scp "${ssh_opts[@]}" "$1" "$prod_user@$prod_host:$2" < /dev/null || fail "upload of $1 failed."; }
pull() { timeout "$3" scp "${ssh_opts[@]}" "$prod_user@$prod_host:$1" "$2" < /dev/null || fail "download of $1 failed."; }

local_sync_db() { docker exec "$local_mysql" sh /tmp/sync-db.sh "$@"; }

# ---------------------------------------------------------------- pre-flight
step "Pre-flight"
running="$(docker ps --format '{{.Names}}')" || fail "Docker is not available here."
grep -qx "$local_mysql" <<< "$running" || fail "local stack is not running (start it per README 'Local')."
docker cp "$scripts/sync-db.sh" "$local_mysql:/tmp/sync-db.sh"
local_counts="$(local_sync_db counts)"

for f in sync-db.sh server-sync.sh; do
  push "$scripts/$f" "$remote_root/scripts/$f" 60
  remote 30 "sed -i 's/\r\$//' $remote_root/scripts/$f && chmod 755 $remote_root/scripts/$f" || fail "could not prepare $f on the server."
done
if ! remote 60 "docker exec mute-wikibase-prod-mysql-1 true && bash $remote_root/scripts/server-sync.sh counts" > /dev/null \
   || ! grep -qF "SYNC-OK: counts" "$work/remote.out"; then
  cat "$work/remote.out" >&2
  fail "production database container is not reachable or not running. If production is deliberately offline, start it first (README: 'Taking production offline and restarting it')."
fi
prod_counts="$(grep '^items=' "$work/remote.out")"
echo "local : $local_counts"
echo "server: $prod_counts"

if [ "$direction" = local-to-prod ]; then
  src=LOCAL; dst=PRODUCTION; src_counts="$local_counts"
else
  src=PRODUCTION; dst=LOCAL; src_counts="$prod_counts"
fi
[[ "$src_counts" =~ ^items=[1-9] ]] || fail "$src has no items, so this sync would empty $dst. Nothing was changed."

# ---------------------------------------------------------------- dump source
step "1. Dump $src content"
mkdir -p "$sync_dir"
dump="$sync_dir/${src,,}-$stamp.sql"
if [ "$direction" = local-to-prod ]; then
  local_sync_db dump /tmp/mute-sync.sql
  docker cp "$local_mysql:/tmp/mute-sync.sql" "$dump"
  docker exec "$local_mysql" rm -f /tmp/mute-sync.sql
else
  remote_step dump 180 "bash $remote_root/scripts/server-sync.sh dump"
  pull "$remote_root/sync/outgoing.sql" "$dump" 300
  remote 30 "rm -f $remote_root/sync/outgoing.sql" || echo "warning: could not delete $remote_root/sync/outgoing.sql on the server"
fi
size="$(stat -c %s "$dump")"
[ "$size" -ge 102400 ] || fail "dump is suspiciously small ($size bytes): $dump"
echo "dump: $dump ($((size / 1024)) KB)"

if $dry_run; then
  printf '\nDRY RUN: no content was changed on %s. Dump kept at %s\n' "$dst" "$dump"
  exit 0
fi

# ---------------------------------------------------------------- confirm
printf '\nThis REPLACES all wiki content on %s with the content of %s.\n' "$dst" "$src"
echo "Users, passwords and OAuth consumers on $dst are kept. A safety backup is taken first."
answer=""
read -r -p "Type SYNC to continue: " answer || true
[ "$answer" = SYNC ] || { echo "Aborted - no changes made."; exit 0; }

# ---------------------------------------------------------------- restore
if [ "$direction" = local-to-prod ]; then
  step "2. Upload dump to the server"
  push "$dump" "$remote_root/sync/incoming.sql" 300
  step "3. Restore on PRODUCTION (safety backup, restore, search reindex, SPARQL reset)"
  remote_step restore 900 "bash $remote_root/scripts/server-sync.sh restore"
else
  step "2. Safety backup of LOCAL (full dump)"
  safety="$sync_dir/local-pre-sync-$stamp.sql"
  local_sync_db dump-full /tmp/pre-sync.sql
  docker cp "$local_mysql:/tmp/pre-sync.sql" "$safety"
  docker exec "$local_mysql" rm -f /tmp/pre-sync.sql
  echo "saved $safety"

  step "3. Restore into LOCAL"
  docker cp "$dump" "$local_mysql:/tmp/mute-sync.sql"
  local_sync_db restore /tmp/mute-sync.sql
  docker exec "$local_mysql" rm -f /tmp/mute-sync.sql
  docker exec "$local_wb" apachectl graceful  # clear revisions cached in memory, see server-sync.sh

  step "4. Rebuild recent changes + search index"
  docker exec "$local_wb" php /var/www/html/maintenance/run.php rebuildrecentchanges
  docker exec "$local_wb" php /var/www/html/maintenance/run.php \
    /var/www/html/extensions/CirrusSearch/maintenance/ForceSearchIndex.php --skipLinks --indexOnSkip

  step "5. Reset local SPARQL (WDQS)"
  "${compose[@]}" stop wdqs-updater wdqs
  docker run --rm -v "${local_project}_wdqs-data:/d" alpine sh -c 'rm -f /d/*.jnl'
  "${compose[@]}" up -d wdqs wdqs-updater
fi

# ---------------------------------------------------------------- verify
step "Verify"
echo "local : $(local_sync_db counts)"
remote 60 "bash $remote_root/scripts/server-sync.sh counts" > /dev/null || fail "could not read the server's counts after the sync."
echo "server: $(grep '^items=' "$work/remote.out")"
printf '\nSync %s complete. SPARQL on %s repopulates within a few minutes.\n' "$direction" "$dst"
echo "Dump kept at $dump (gitignored). Delete old files in backups/sync/ when no longer needed."
