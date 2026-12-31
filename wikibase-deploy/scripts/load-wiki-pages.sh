#!/usr/bin/env bash
# Load the repo-tracked wiki pages into the running PRODUCTION wiki (idempotent:
# re-saving unchanged text is a no-op). Run on the server.
#   config/sparql-examples.wiki -> Project:SPARQL/examples  (Query UI "Examples" dialog)
set -euo pipefail

ROOT=/opt/mute-wikibase
CONTAINER=mute-wikibase-prod-wikibase-1

load_page() {
  local file="$1" title="$2" summary="$3"
  docker cp "$ROOT/$file" "$CONTAINER:/tmp/page.wikitext"
  docker exec "$CONTAINER" sh -c \
    "php /var/www/html/maintenance/run.php edit --user \"\$MW_ADMIN_NAME\" --summary \"$summary\" \"$title\" < /tmp/page.wikitext; rm -f /tmp/page.wikitext"
}

load_page "config/sparql-examples.wiki" "Project:SPARQL/examples" "Load Query UI examples from repo"
# Module first, so the Main Page that calls it renders cleanly on first save.
load_page "config/Module-MuteIssues.lua" "Module:MuteIssues" "Load issue-list module from repo"
load_page "config/main-page.wiki" "Main Page" "Load home page from repo"

# Edits from the command line do not reach the web server's memory cache, so purge through the web.
# Module first, then the page that uses it.
host="$(grep -E '^WIKIBASE_PUBLIC_HOST=' "$ROOT/wikibase-suite/.env" | head -1 | cut -d= -f2-)"
for title in Module:MuteIssues Main_Page; do
  curl -fsS -o /dev/null --max-time 60 -d action=purge -d format=json --data-urlencode "titles=$title" "https://$host/w/api.php"
done
