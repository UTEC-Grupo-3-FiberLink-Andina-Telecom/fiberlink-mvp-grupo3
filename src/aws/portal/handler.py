"""Consola de demo del MVP (canal web en AWS).

Sirve una página y hace de backend-for-frontend: el navegador nunca ve claves. La Lambda llama a la
ingesta HTTP en Azure (clave de función) y a la facturación simulada en AWS (API key), y devuelve
estado, cargos y latencias para dibujar el recorrido del alta.
"""

import json
import os
import pathlib
import time
import urllib.error
import urllib.request

PAGINA = (pathlib.Path(__file__).parent / "index.html").read_text(encoding="utf-8")


def _http(metodo, url, cabeceras, cuerpo=None, timeout=10):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(url, data=datos, method=metodo, headers={"content-type": "application/json", **cabeceras})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            codigo, texto = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        codigo, texto = e.code, e.read().decode()
    ms = round((time.perf_counter() - t0) * 1000)
    try:
        cuerpo = json.loads(texto) if texto else {}
    except ValueError:
        cuerpo = {"texto": texto[:200]}
    return codigo, cuerpo, ms


def _azure(metodo, ruta, cuerpo=None):
    clave = os.environ["AZURE_KEY"]  # Function (rama de adaptación) o suscripción de API Management (main)
    cab = {"x-functions-key": clave, "Ocp-Apim-Subscription-Key": clave}
    return _http(metodo, f"{os.environ['AZURE_URL']}/{ruta}", cab, cuerpo)


def _cargos(ids):
    codigo, cuerpo, ms = _http(
        "GET", f"{os.environ['MOCKS_URL']}/facturacion/cargos/{ids}", {"x-api-key": os.environ["MOCKS_KEY"]}
    )
    return (cuerpo.get("cargos", 0) if codigo == 200 else None), ms


def _metricas_lambdas():
    """Invocaciones y errores de las Lambdas en los últimos 15 minutos (CloudWatch, sin consola de AWS)."""
    import datetime as dt

    import boto3

    pre = os.environ.get("PREFIJO", "")
    nombres = ["inventario", "oss", "facturacion", "notificaciones", "portal"]
    consultas = []
    for i, n in enumerate(nombres):
        for m in ("Invocations", "Errors"):
            consultas.append({
                "Id": f"{m.lower()}{i}",
                "MetricStat": {"Metric": {"Namespace": "AWS/Lambda", "MetricName": m,
                                          "Dimensions": [{"Name": "FunctionName", "Value": f"{pre}-{n}"}]},
                               "Period": 900, "Stat": "Sum"},
            })
    fin = dt.datetime.now(dt.timezone.utc)
    r = boto3.client("cloudwatch").get_metric_data(
        MetricDataQueries=consultas, StartTime=fin - dt.timedelta(minutes=15), EndTime=fin
    )
    valores = {x["Id"]: int(sum(x["Values"])) for x in r["MetricDataResults"]}
    return {n: {"invocaciones": valores.get(f"invocations{i}", 0), "errores": valores.get(f"errors{i}", 0)}
            for i, n in enumerate(nombres)}


def _salud():
    codigo, azure, ms = _azure("GET", "salud")
    datos = {"azure": azure if codigo == 200 else {"funcion": {"ok": False, "error": f"HTTP {codigo}"}},
             "msAzure": ms}
    datos["azure"]["funcion"] = {"ok": codigo == 200, "ms": ms}
    try:
        datos["lambdas"] = _metricas_lambdas()
    except Exception as e:  # noqa: BLE001
        datos["lambdas"] = {"error": str(e)[:120]}
    return datos


def _r(codigo, datos, tipo="application/json"):
    cuerpo = datos if isinstance(datos, str) else json.dumps(datos)
    return {"statusCode": codigo, "headers": {"content-type": tipo, "cache-control": "no-store"}, "body": cuerpo}


def handler(event, context):
    metodo = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    ruta = event.get("rawPath", "/")
    if metodo == "GET" and ruta in ("/", "/index.html"):
        pagina = PAGINA.replace("__APPI_URL__", os.environ.get("APPI_URL", "#")).replace(
            "__CW_URL__", os.environ.get("CW_URL", "#")
        )
        return _r(200, pagina, "text/html; charset=utf-8")
    if metodo == "POST" and ruta in ("/api/contratos", "/api/instalaciones", "/api/confirmaciones"):
        cuerpo = json.loads(event.get("body") or "{}")
        if not str(cuerpo.get("idServicio", "")).startswith("DEMO-"):
            return _r(400, {"error": "idServicio debe empezar con DEMO-"})
        codigo, resp, ms = _azure("POST", ruta.split("/")[-1], cuerpo)
        return _r(200, {"codigo": codigo, "respuesta": resp, "ms": ms})
    if metodo == "GET" and ruta.startswith("/api/estado/"):
        ids = ruta.rsplit("/", 1)[-1]
        codigo, estado, ms = _azure("GET", f"estado/{ids}")
        cargos, ms_cargos = _cargos(ids)
        return _r(200, {"estado": estado if codigo == 200 else None, "cargos": cargos, "ms": ms, "msCargos": ms_cargos})
    if metodo == "GET" and ruta.startswith("/api/traza/"):
        codigo, traza, ms = _azure("GET", f"traza/{ruta.rsplit('/', 1)[-1]}")
        return _r(200, {"traza": traza if codigo == 200 else [], "ms": ms})
    if metodo == "GET" and ruta == "/api/salud":
        return _r(200, _salud())
    return _r(404, {"error": "ruta no encontrada"})
