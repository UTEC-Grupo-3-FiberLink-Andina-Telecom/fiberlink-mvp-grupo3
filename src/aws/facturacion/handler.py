"""Facturación simulada: un cargo por Idempotency-Key, como un sistema de cobro real.

El orquestador reintenta las actividades (entrega al menos una vez): si un timeout corta una respuesta
que sí se registró, el reintento llega con la misma Idempotency-Key (= idOperacion) y no genera un
segundo cargo. Cada intento queda en el log de la Lambda; el libro de cargos guarda solo uno.
"""
import json
import os
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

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
    idem = headers.get("idempotency-key", "")
    ahora = datetime.now(timezone.utc).isoformat()
    registro = f"cargo#{idem}" if idem else f"cargo#{ahora}#{uuid.uuid4()}"
    item = {"idServicio": body["idServicio"], "registro": registro, "idempotencyKey": idem,
            "plan": body.get("plan", ""), "registradoEn": ahora}
    try:
        tabla().put_item(Item=item, ConditionExpression="attribute_not_exists(registro)")
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        print(json.dumps({"evento": "cargo_repetido", "idServicio": body["idServicio"], "idempotencyKey": idem}))
        return _r(200, {"idServicio": body["idServicio"], "cargo": "ya registrado"})
    return _r(201, {"idServicio": body["idServicio"], "cargo": "registrado"})


def _r(code, data):
    return {"statusCode": code, "headers": {"content-type": "application/json"}, "body": json.dumps(data)}
