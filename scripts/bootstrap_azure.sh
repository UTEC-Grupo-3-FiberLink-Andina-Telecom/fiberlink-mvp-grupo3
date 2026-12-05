#!/usr/bin/env bash
# Bootstrap ÚNICO en Azure Cloud Shell. Funciona con permisos solo de resource group (cuenta invitada del curso):
# estado remoto + identidad administrada con credenciales federadas para GitHub (OIDC, sin llaves).
# Uso: REPO=<owner>/<repo> RG=rg-prg-arq-multinube ./scripts/bootstrap_azure.sh
set -euo pipefail
: "${REPO:?Define REPO=owner/repo}"
RG="${RG:-rg-prg-arq-multinube}"
LOC=$(az group show -n "$RG" --query location -o tsv)
SUF="spvh$RANDOM"; TAGS="proyecto=fiberlink entorno=mvp owner=grupo3"

# 1) Estado remoto de Terraform
az storage account create -n "sttf${SUF}" -g "$RG" -l "$LOC" --sku Standard_LRS --tags $TAGS \
  --min-tls-version TLS1_2 --allow-blob-public-access false -o none
ST_ID=$(az storage account show -n "sttf${SUF}" -g "$RG" --query id -o tsv)

# 2) Identidad administrada para GitHub Actions (no requiere permisos en Entra ID)
az identity create -n id-gh-fiberlink-mvp -g "$RG" -l "$LOC" --tags $TAGS -o none
CLIENT_ID=$(az identity show -n id-gh-fiberlink-mvp -g "$RG" --query clientId -o tsv)
PRINCIPAL=$(az identity show -n id-gh-fiberlink-mvp -g "$RG" --query principalId -o tsv)
# La org usa el formato inmutable del sujeto OIDC (repo:Owner@ownerId/repo@repoId:...): se registran ambos.
OWNER_ID=$(curl -s "https://api.github.com/repos/$REPO" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["owner"]["id"])')
REPO_ID=$(curl -s "https://api.github.com/repos/$REPO" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
INM="repo:${REPO%%/*}@$OWNER_ID/${REPO#*/}@$REPO_ID"
for SUB in "repo:$REPO:pull_request" "repo:$REPO:ref:refs/heads/main" "repo:$REPO:environment:mvp" \
           "$INM:pull_request" "$INM:ref:refs/heads/main" "$INM:environment:mvp"; do
  NAME=$(echo "$SUB" | tr ':/@' '---' | cut -c1-120)
  az identity federated-credential create -n "$NAME" --identity-name id-gh-fiberlink-mvp -g "$RG" \
    --issuer https://token.actions.githubusercontent.com --subject "$SUB" \
    --audiences api://AzureADTokenExchange -o none
done

# 3) Roles solo sobre el resource group (mínimo privilegio).
#    La condición ABAC de la cuenta del curso NO permite delegar «Role Based Access Control Administrator»,
#    por eso Terraform no crea role assignments: los roles de datos se asignan aquí, una sola vez.
sleep 20
RG_ID=$(az group show -n "$RG" --query id -o tsv)
for ROLE in "Contributor" "Cost Management Contributor" "Key Vault Secrets Officer"; do
  az role assignment create --assignee-object-id "$PRINCIPAL" --assignee-principal-type ServicePrincipal \
    --role "$ROLE" --scope "$RG_ID" -o none
done
az role assignment create --assignee-object-id "$PRINCIPAL" --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Contributor" --scope "$ST_ID" -o none

# 4) Identidad de la Function y de APIM (la referencia Terraform con un data source)
az identity create -n id-fn-fiberlink-mvp -g "$RG" -l "$LOC" --tags $TAGS -o none
FN_PRINCIPAL=$(az identity show -n id-fn-fiberlink-mvp -g "$RG" --query principalId -o tsv)
sleep 20
for ROLE in "Azure Service Bus Data Receiver" "Azure Service Bus Data Sender" "Key Vault Secrets User" \
            "Storage Blob Data Owner" "Storage Queue Data Contributor" "Storage Table Data Contributor"; do
  az role assignment create --assignee-object-id "$FN_PRINCIPAL" --assignee-principal-type ServicePrincipal \
    --role "$ROLE" --scope "$RG_ID" -o none
done
# Para escribir el estado con identidad
ME=$(az ad signed-in-user show --query id -o tsv 2>/dev/null || true)
[ -n "$ME" ] && az role assignment create --assignee-object-id "$ME" --assignee-principal-type User \
  --role "Storage Blob Data Contributor" --scope "$ST_ID" -o none || true
az storage container create -n tfstate --account-name "sttf${SUF}" --auth-mode key -o none

echo "Variables del repo (no son secretos):"
echo "  AZURE_CLIENT_ID=$CLIENT_ID"
echo "  AZURE_TENANT_ID=$(az account show --query tenantId -o tsv)"
echo "  AZURE_SUBSCRIPTION_ID=$(az account show --query id -o tsv)"
echo "  TFSTATE_RG=$RG"
echo "  TFSTATE_ACCOUNT=sttf${SUF}"
