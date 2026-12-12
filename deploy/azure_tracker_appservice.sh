#!/usr/bin/env bash
# Deploy the public tracker to Azure App Service (Linux, Python) in the team's
# hack-rg. No Docker and no ACR Tasks needed (both are a problem on the free
# trial): the code is zip-deployed and run with a startup command (stdlib only). Only tracker/ is uploaded, from a
# clean staging folder, so .env and local data can never leave this machine.
# The match token is deliberately NOT set: every feed the tracker reads is public.
set -euo pipefail
cd "$(dirname "$0")/.."

RG="${RG:-hack-rg}"                      # created by the organizers' Procedure 2
APP="${APP:-gryvin-tracker-$RANDOM}"     # becomes <APP>.azurewebsites.net
PLAN="${PLAN:-gryvin-plan}"
SKU="${SKU:-B1}"                         # B1 allows Always On, so the poller never sleeps

LOC=$(az group show -n "$RG" --query location -o tsv)
STAGE=$(mktemp -d)
cp -R tracker "$STAGE/"
rm -rf "$STAGE/tracker/out" "$STAGE/tracker/__pycache__"
test ! -e "$STAGE/.env"

( cd "$STAGE" && zip -qr ../tracker-app.zip . && mv ../tracker-app.zip "$STAGE/app.zip" )
STARTUP="python3 -u tracker/watch.py --serve 8000 --host 0.0.0.0 --db /home/data/tracker.db --html /home/data/status.html"

az appservice plan create -g "$RG" -n "$PLAN" -l "$LOC" --is-linux --sku "$SKU" -o none
az webapp create -g "$RG" -p "$PLAN" -n "$APP" --runtime "PYTHON:3.12" --startup-file "$STARTUP" -o none
az webapp config set -g "$RG" -n "$APP" --always-on true -o none
az webapp config appsettings set -g "$RG" -n "$APP" -o none \
  --settings WEBSITES_PORT=8000 SCM_DO_BUILD_DURING_DEPLOYMENT=false
az webapp deploy -g "$RG" -n "$APP" --src-path "$STAGE/app.zip" --type zip -o none
az webapp restart -g "$RG" -n "$APP"
rm -rf "$STAGE"

echo "Tracker:  https://$APP.azurewebsites.net/"
echo "Brief:    https://$APP.azurewebsites.net/brief"
echo "Logs:     az webapp log tail -g $RG -n $APP"
