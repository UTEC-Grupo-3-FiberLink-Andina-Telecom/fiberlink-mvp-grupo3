#!/usr/bin/env bash
# Bootstrap ÚNICO (manual): proveedor OIDC y rol para GitHub Actions en AWS.
# Uso: aws sso login (o credenciales temporales) && REPO=<owner>/<repo> ./scripts/bootstrap_aws.sh
set -euo pipefail
# La org usa el formato inmutable del sujeto OIDC (repo:Owner@id/repo@id:...), por eso se aceptan ambos formatos.
: "${REPO:?Define REPO=owner/repo}"
ACC=$(aws sts get-caller-identity --query Account --output text)
aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com >/dev/null 2>&1 || echo "El proveedor OIDC ya existía"
cat > /tmp/trust.json <<JSON
{"Version":"2012-10-17","Statement":[{"Effect":"Allow",
 "Principal":{"Federated":"arn:aws:iam::$ACC:oidc-provider/token.actions.githubusercontent.com"},
 "Action":"sts:AssumeRoleWithWebIdentity",
 "Condition":{"StringEquals":{"token.actions.githubusercontent.com:aud":"sts.amazonaws.com"},
              "StringLike":{"token.actions.githubusercontent.com:sub":["repo:$REPO:*","repo:${REPO%%/*}@*/${REPO#*/}@*:*"]}}}]}
JSON
cat > /tmp/iam-min.json <<JSON
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["iam:CreateRole","iam:DeleteRole","iam:GetRole","iam:PassRole",
 "iam:AttachRolePolicy","iam:DetachRolePolicy","iam:PutRolePolicy","iam:DeleteRolePolicy","iam:GetRolePolicy",
 "iam:ListRolePolicies","iam:ListAttachedRolePolicies","iam:ListInstanceProfilesForRole","iam:TagRole","iam:UntagRole"],
 "Resource":"arn:aws:iam::$ACC:role/fiberlink-*"}]}
JSON
aws iam create-role --role-name gh-fiberlink-mvp --assume-role-policy-document file:///tmp/trust.json >/dev/null
aws iam attach-role-policy --role-name gh-fiberlink-mvp --policy-arn arn:aws:iam::aws:policy/PowerUserAccess
aws iam put-role-policy --role-name gh-fiberlink-mvp --policy-name iam-lambda-roles --policy-document file:///tmp/iam-min.json
echo "Variables del repo:"
echo "  AWS_ROLE_ARN=arn:aws:iam::$ACC:role/gh-fiberlink-mvp"
echo "  AWS_REGION=us-east-1"
