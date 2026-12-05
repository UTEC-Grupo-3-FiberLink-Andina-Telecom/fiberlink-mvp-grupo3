"""OSS simulada: activa o desactiva el servicio. Modo de falla por header x-mock-mode o campo modoOss."""
import json
import time


def handler(event, context):
    body = json.loads(event.get("body") or "{}")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    modo = headers.get("x-mock-mode") or body.get("modoOss") or "ok"
    if "desactivaciones" in event.get("path", ""):
        return _r(200, {"idServicio": body.get("idServicio"), "activo": False})
    if modo == "timeout":
        time.sleep(int(body.get("demoraSeg", 10)))
        return _r(504, {"motivo": "OSS sin respuesta"})
    if modo == "rechaza":
        return _r(422, {"motivo": "Puerto sin señal óptica"})
    return _r(200, {"idServicio": body.get("idServicio"), "activo": True})


def _r(code, data):
    return {"statusCode": code, "headers": {"content-type": "application/json"}, "body": json.dumps(data)}
