#!/usr/bin/env bash
# Load the Mute data into the LOCAL Wikibase (counterpart of server-load.sh for production).
# Runs on Linux and in WSL; on Windows, local-load.ps1 calls this script through WSL.
# The admin password is read from wikibase-suite/.env for the uploader only (never printed).
#
#   bash scripts/local-load.sh all              # everything below, in the right order (default)
#   bash scripts/local-load.sh bootstrap        # once: properties + class/series/language items
#   bash scripts/local-load.sh import           # issues; skips ones that already exist (safe to re-run)
#   bash scripts/local-load.sh extend           # properties/items added later (image, license, Commons category)
#   bash scripts/local-load.sh images           # upload images/mute-covers/*.jpg + category pages (skips unchanged files)
#   bash scripts/local-load.sh covers           # add the image statement (license + Commons category qualifiers)
#   bash scripts/local-load.sh status           # set the QA status of existing issues to the value in the XML
#   bash scripts/local-load.sh wikidata         # link every issue to its Wikidata item (output/wikidata_items.csv)
#   bash scripts/local-load.sh exhibitions      # exhibition records from exhibitions/xml/mute-exhibitions.xml (safe to re-run)
#   bash scripts/local-load.sh pages            # Project:SPARQL/examples, Module:MuteIssues, Main Page
#   bash scripts/local-load.sh import --dry     # print only
#
# Optional environment: PYTHON (default python3), LIMIT, OFFSET, COVERS_DIR (see upload_to_wikibase.py).
set -euo pipefail

deploy="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
repo="$(dirname -- "$deploy")"
env_file="$deploy/wikibase-suite/.env"
uploader="$repo/mute-er-model/etl/upload_to_wikibase.py"
exhibitions="$repo/exhibitions/scripts/upload_exhibitions.py"
state="$repo/mute-er-model/output/bootstrap.local.json"
container=mute-wikibase-local-wikibase-1
api=http://localhost:8091/w/api.php

fail() { echo "[ERROR] $*" >&2; exit 1; }

mode=all
dry=false
for arg in "$@"; do
  case "$arg" in
    bootstrap|extend|import|images|covers|status|wikidata|exhibitions|pages|all) mode="$arg" ;;
    --dry) dry=true ;;
    *) fail "unknown argument '$arg' (use bootstrap|extend|import|images|covers|status|wikidata|exhibitions|pages|all, --dry)" ;;
  esac
done
[ -f "$env_file" ] || fail "missing $env_file - create it first (README, 'Local')."

env_value() { sed -n "s/^$1=//p" "$env_file" | head -n 1 | tr -d '\r' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//'; }

run_loader() {
  WB_TARGET=local WB_API="$api" DRY_RUN="$dry" \
    WB_USER="$(env_value MW_ADMIN_NAME)" WB_PASSWORD="$(env_value MW_ADMIN_PASS)" \
    "${PYTHON:-python3}" "$@"
}
upload() { run_loader "$uploader" "$1"; }

load_page() {
  local file="$1" title="$2" summary="$3"
  docker cp "$deploy/$file" "$container:/tmp/page.wikitext"
  docker exec "$container" sh -c \
    "php /var/www/html/maintenance/run.php edit --user \"\$MW_ADMIN_NAME\" --summary \"$summary\" \"$title\" < /tmp/page.wikitext && rm -f /tmp/page.wikitext"
}

load_pages() {
  load_page config/sparql-examples.wiki "Project:SPARQL/examples" "Load Query UI examples from repo"
  # Module first, so the Main Page that calls it renders cleanly on first save.
  load_page config/Module-MuteIssues.lua "Module:MuteIssues" "Load issue-list module from repo"
  load_page config/main-page.wiki "Main Page" "Load home page from repo"
  # Edits from the command line do not reach the web server's memory cache: without this it keeps running the
  # old module. Module first, then the page that uses it.
  local title
  for title in Module:MuteIssues Main_Page; do
    curl -fsS -o /dev/null --max-time 60 -d action=purge -d format=json --data-urlencode "titles=$title" "$api"
  done
}

# OpenSearch starts more slowly than the wiki, and edits made before it is up can be missing from search.
wait_for_search() {
  local deadline=$((SECONDS + 300)) told=false
  until curl -fsS --max-time 30 "$api?action=query&list=search&srsearch=mute&srnamespace=120&format=json" 2>/dev/null \
        | grep -q '"query"'; do
    [ "$SECONDS" -lt "$deadline" ] || fail "the wiki's search is not answering after 5 minutes (check: docker logs mute-wikibase-local-elasticsearch-1)."
    $told || echo "Waiting for the wiki's search (OpenSearch) to start ..."
    told=true
    sleep 5
  done
}

if ! $dry; then
  curl -fsS -o /dev/null --max-time 60 "$api?action=query&meta=siteinfo&format=json" \
    || fail "the local wiki is not answering at $api (start it per README 'Local'; the first start takes a few minutes)."
  if [ "$mode" != pages ]; then
    wait_for_search
    # The state file can describe an older wiki, for example after a reset or a ProdToLocal sync.
    upload reconcile
  fi
fi

case "$mode" in
  all)
    if [ -f "$state" ]; then echo "$(basename "$state") exists - skipping bootstrap"; else upload bootstrap; fi
    # On a new wiki a dry run has no state file, and the later steps need one.
    if $dry && [ ! -f "$state" ]; then echo "[dry] stopping here: the other steps need the IDs from bootstrap"; exit 0; fi
    # Import before extend: this keeps the issue item IDs the same as on production (MI001 = Q4).
    for step in import extend images covers wikidata; do upload "$step"; done
    run_loader "$exhibitions"
    $dry || load_pages
    ;;
  exhibitions) run_loader "$exhibitions" ;;
  pages) if $dry; then echo "[dry] would load 3 wiki pages"; else load_pages; fi ;;
  *) upload "$mode" ;;
esac
