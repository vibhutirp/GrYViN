#!/usr/bin/env bash
# Deploy the public tracker to Azure Container Apps, following the event's
# "Deploying to Azure Container Apps" runbook. One always-on replica.
# The match token is deliberately NOT passed: every feed the tracker reads is public.
set -euo pipefail
cd "$(dirname "$0")/.."

RG="${RG:-rg-gryvin-tracker}"
LOC="${LOC:-westus2}"
ACR="${ACR:-acrgryvin$RANDOM}"        # must be globally unique, lowercase
ENV="${ENV:-cae-gryvin}"
APP="${APP:-gryvin-tracker}"

test -f .dockerignore && grep -qx '.env' .dockerignore || { echo ".dockerignore must exclude .env"; exit 1; }

az group create -n "$RG" -l "$LOC" -o none
az acr create -g "$RG" -n "$ACR" --sku Basic --admin-enabled true -o none
az acr build -r "$ACR" -t gryvin-tracker:v1 .
az containerapp env create -g "$RG" -n "$ENV" -l "$LOC" -o none
az containerapp create -g "$RG" -n "$APP" --environment "$ENV" \
  --image "$ACR.azurecr.io/gryvin-tracker:v1" \
  --registry-server "$ACR.azurecr.io" \
  --min-replicas 1 --max-replicas 1 \
  --cpu 0.5 --memory 1.0Gi \
  --ingress external --target-port 8080 -o none

FQDN=$(az containerapp show -g "$RG" -n "$APP" --query properties.configuration.ingress.fqdn -o tsv)
echo "Tracker:  https://$FQDN/"
echo "Brief:    https://$FQDN/brief"
echo "Logs:     az containerapp logs show -g $RG -n $APP --follow"
