"""Facturación simulada: registra CADA llamada en DynamoDB (el libro no corrige duplicados).

Si el orquestador cobrara dos veces, aparecerían dos filas: así la demo prueba el cobro único.
"""
import json
import os
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key

_tabla = None


def tabla():
    global _tabla
    if _tabla is None:
        _tabla = boto3.resource("dynamodb").Table(os.environ["TABLA_CARGOS"])
    return _tabla


def handler(event, context):
    metodo = event.get("httpMethod", "POST")
    if metodo == "GET":
        ids = (event.get("pathParameters") or {}).get("proxy", "").split("/")[-1]
        items = tabla().query(KeyConditionExpression=Key("idServicio").eq(ids))["Items"]
        return _r(200, {"idServicio": ids, "cargos": len(items)})
    body = json.loads(event.get("body") or "{}")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if "anulaciones" in event.get("path", ""):
        return _r(200, {"idServicio": body.get("idServicio"), "anulado": True})
    ahora = datetime.now(timezone.utc).isoformat()
    tabla().put_item(Item={
        "idServicio": body["idServicio"],
        "registro": f"{ahora}#{uuid.uuid4()}",
        "idempotencyKey": headers.get("idempotency-key", ""),
        "plan": body.get("plan", ""),
    })
    return _r(201, {"idServicio": body["idServicio"], "cargo": "registrado"})


def _r(code, data):
    return {"statusCode": code, "headers": {"content-type": "application/json"}, "body": json.dumps(data)}
