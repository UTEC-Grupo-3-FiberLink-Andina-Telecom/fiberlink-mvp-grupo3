"""Inventario simulado: reserva y libera puertos (simula el servicio Java/REST del DC central)."""
import json


def handler(event, context):
    body = json.loads(event.get("body") or "{}")
    ruta = event.get("path", "")
    if "liberaciones" in ruta:
        return _r(200, {"idServicio": body.get("idServicio"), "puerto": "liberado"})
    if body.get("sinCapacidad"):
        return _r(422, {"motivo": "Sin capacidad en la CTO"})
    return _r(200, {"idServicio": body.get("idServicio"), "puerto": "CTO-LIM-0042/7", "reservado": True})


def _r(code, data):
    return {"statusCode": code, "headers": {"content-type": "application/json"}, "body": json.dumps(data)}
