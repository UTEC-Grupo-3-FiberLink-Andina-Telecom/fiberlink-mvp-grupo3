#!/usr/bin/env bash
# Bootstrap ÚNICO (manual): estado remoto, resource group y federación OIDC GitHub -> Azure.
# Uso: az login && REPO=<owner>/<repo> ./scripts/bootstrap_azure.sh
set -euo pipefail
: "${REPO:?Define REPO=owner/repo}"
LOC=eastus2; SUF="spvh$RANDOM"; TAGS="proyecto=fiberlink entorno=mvp owner=grupo5"
az group create -n rg-fiberlink-tfstate -l $LOC --tags $TAGS -o none
az storage account create -n "sttf${SUF}" -g rg-fiberlink-tfstate -l $LOC --sku Standard_LRS \
  --min-tls-version TLS1_2 --allow-blob-public-access false -o none
az storage container create -n tfstate --account-name "sttf${SUF}" --auth-mode login -o none
az group create -n rg-fiberlink-mvp -l $LOC --tags $TAGS -o none

APP_ID=$(az ad app create --display-name gh-fiberlink-mvp --query appId -o tsv)
az ad sp create --id "$APP_ID" -o none || true
for SUB in "repo:$REPO:pull_request" "repo:$REPO:ref:refs/heads/main" "repo:$REPO:environment:mvp"; do
  NAME=$(echo "$SUB" | tr ':/' '--')
  az ad app federated-credential create --id "$APP_ID" --parameters \
    "{\"name\":\"$NAME\",\"issuer\":\"https://token.actions.githubusercontent.com\",\"subject\":\"$SUB\",\"audiences\":[\"api://AzureADTokenExchange\"]}" -o none
done
SUBS=$(az account show --query id -o tsv); TENANT=$(az account show --query tenantId -o tsv)
RG=/subscriptions/$SUBS/resourceGroups/rg-fiberlink-mvp
az role assignment create --assignee "$APP_ID" --role Contributor --scope "$RG" -o none
az role assignment create --assignee "$APP_ID" --role "Role Based Access Control Administrator" --scope "$RG" -o none
az role assignment create --assignee "$APP_ID" --role "Storage Blob Data Contributor" \
  --scope "$(az storage account show -n "sttf${SUF}" -g rg-fiberlink-tfstate --query id -o tsv)" -o none
# Para el presupuesto del resource group
az role assignment create --assignee "$APP_ID" --role "Cost Management Contributor" --scope "$RG" -o none

echo "Variables del repo (no son secretos):"
echo "  AZURE_CLIENT_ID=$APP_ID"
echo "  AZURE_TENANT_ID=$TENANT"
echo "  AZURE_SUBSCRIPTION_ID=$SUBS"
echo "  TFSTATE_RG=rg-fiberlink-tfstate"
echo "  TFSTATE_ACCOUNT=sttf${SUF}"
