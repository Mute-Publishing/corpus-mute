# Load the Mute data into the LOCAL Wikibase. Windows wrapper: the work is done by local-load.sh in WSL
# (on Linux, run that script directly).
#
#   .\scripts\local-load.ps1 -Mode all                # everything below, in the right order (default)
#   .\scripts\local-load.ps1 -Mode bootstrap          # once: properties + class/series/language items
#   .\scripts\local-load.ps1 -Mode import             # issues; skips ones that already exist (safe to re-run)
#   .\scripts\local-load.ps1 -Mode extend             # create properties/items added later (image, license, Commons category)
#   .\scripts\local-load.ps1 -Mode images             # upload images\mute-covers\*.jpg + category pages (skips unchanged files)
#   .\scripts\local-load.ps1 -Mode covers             # add the image statement (license + Commons category qualifiers)
#   .\scripts\local-load.ps1 -Mode status             # set the QA status of existing issues to the value in the XML
#   .\scripts\local-load.ps1 -Mode wikidata           # link every issue to its Wikidata item (output\wikidata_items.csv)
#   .\scripts\local-load.ps1 -Mode exhibitions        # exhibition records from exhibitions\xml\mute-exhibitions.xml
#   .\scripts\local-load.ps1 -Mode pages              # Project:SPARQL/examples, Module:MuteIssues, Main Page
#   .\scripts\local-load.ps1 -Mode import -Dry        # print only
param(
    [ValidateSet("bootstrap", "extend", "import", "images", "covers", "status", "wikidata", "exhibitions", "pages", "all")][string]$Mode = "all",
    [switch]$Dry
)
$arguments = @($Mode)
if ($Dry) { $arguments += "--dry" }
& "$PSScriptRoot\wsl-bash.ps1" -Script "local-load.sh" -Arguments $arguments
exit $LASTEXITCODE
