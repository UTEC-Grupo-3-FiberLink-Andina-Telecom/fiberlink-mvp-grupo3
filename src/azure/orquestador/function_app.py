"""Function App «orquestador» (Durable Functions, modelo Python v2) · rama de adaptación.

Diferencias con el C4 nivel 3 (brechas declaradas): la entrada es la Function `ingesta` (en lugar de
API Management) y el estado vive en Table Storage (en lugar de Cosmos DB); guardar_estado publica el
cambio al bus en la misma actividad (al menos una vez; los consumidores son idempotentes).
"""
import json
import logging
import os
import time

import azure.durable_functions as df
import azure.functions as func

import circuito
import saga
from adaptadores import Adaptador
from dominio import guardar_estado, leer_estado, leer_traza, registrar_clave, registrar_traza

app = df.DFApp(http_auth_level=func.AuthLevel.FUNCTION)
PLAZO = int(os.environ.get("PLAZO_INSTALACION_SEG", "120"))
UMBRAL = int(os.environ.get("CB_UMBRAL_FALLAS", "1"))
ABIERTO_SEG = int(os.environ.get("CB_ABIERTO_SEG", "300"))


_CLAVE_AWS = None


def _clave_aws():
    """Lee la API key de los sistemas simulados desde Key Vault con la identidad de la Function (una vez)."""
    global _CLAVE_AWS
    if _CLAVE_AWS is None:
        if os.environ.get("AWS_API_KEY"):
            _CLAVE_AWS = os.environ["AWS_API_KEY"]
        else:
            from azure.identity import DefaultAzureCredential
            from azure.keyvault.secrets import SecretClient

            kv = SecretClient(os.environ["KV_URI"], DefaultAzureCredential())
            _CLAVE_AWS = kv.get_secret(os.environ.get("AWS_API_KEY_SECRET", "aws-api-key")).value
    return _CLAVE_AWS


def _adp():
    return Adaptador(os.environ["AWS_API_URL"], _clave_aws())


# 0) Ingesta HTTP: reemplaza a API Management; publica en el bus con MessageId = idOperacion
@app.route(route="{evento:regex(^(contratos|instalaciones|confirmaciones)$)}", methods=["POST"])
def ingesta(req: func.HttpRequest) -> func.HttpResponse:
    from azure.identity import DefaultAzureCredential
    from azure.servicebus import ServiceBusClient, ServiceBusMessage

    cuerpo = req.get_json()
    if not cuerpo.get("idOperacion") or not cuerpo.get("idServicio"):
        return func.HttpResponse('{"error":"idOperacion e idServicio son obligatorios"}', status_code=400, mimetype="application/json")
    etiqueta = {"contratos": "ContratoFirmado", "instalaciones": "InstalacionCompletada",
                "confirmaciones": "ServicioActivado"}[req.route_params["evento"]]
    registrar_traza(cuerpo["idServicio"], "ingesta", f"{etiqueta} · {cuerpo['idOperacion']}")  # antes del envío: orden real
    with ServiceBusClient(os.environ["SB__fullyQualifiedNamespace"], DefaultAzureCredential()) as sb:
        with sb.get_topic_sender("alta-eventos") as tx:
            tx.send_messages(ServiceBusMessage(json.dumps(cuerpo), message_id=cuerpo["idOperacion"], subject=etiqueta))
    return func.HttpResponse('{"aceptado":true}', status_code=202, mimetype="application/json")


# 1) Receptor: consumidor idempotente (EDA)
@app.service_bus_topic_trigger(arg_name="msg", topic_name="alta-eventos", subscription_name="orquestador", connection="SB")
@app.durable_client_input(client_name="client")
async def receptor(msg: func.ServiceBusMessage, client: df.DurableOrchestrationClient):
    evento = json.loads(msg.get_body())
    tipo = msg.label or evento.get("tipo")
    op, ids = evento["idOperacion"], evento["idServicio"]
    registrar_traza(ids, "receptor", f"{tipo} · {op}")
    if tipo == "ContratoFirmado":
        if not registrar_clave(op):
            logging.warning("Duplicado descartado: %s", op)
            registrar_traza(ids, "duplicado", f"{op} ya procesado", "descartado")
            return
        await client.start_new("orquestador_alta", instance_id=ids, client_input=evento)
        registrar_traza(ids, "orquestador", "saga iniciada")
    elif tipo == "ServicioActivado":
        # HU-202 ESC-202-P01: el OSS repite la confirmación de una operación que ya registró su cargo
        actual = (leer_estado(ids) or {}).get("estado")
        if actual in ("ACTIVO", "FACTURADO"):
            registrar_traza(ids, "duplicado", f"{op} · confirmación repetida: el servicio ya está {actual}, sin otro cargo", "descartado")
        else:
            registrar_traza(ids, "duplicado", f"{op} · confirmación sin orden en espera ({actual}): se guarda como evidencia", "descartado")
    elif tipo == "InstalacionCompletada":
        await client.raise_event(ids, "InstalacionCompletada", evento)
        registrar_traza(ids, "orquestador", "instalación recibida")
    else:
        logging.warning("Evento ignorado: %s", tipo)


# 2) Orquestador del alta: SAGA con compensación, temporizador y circuit breaker
@app.orchestration_trigger(context_name="context")
def orquestador_alta(context: df.DurableOrchestrationContext):
    result = yield from saga.orquestador_alta(context, df=df, plazo_seg=PLAZO)
    return result


# 3) Circuit breaker como Durable Entity
@app.entity_trigger(context_name="context")
def circuito_oss(context: df.DurableEntityContext):
    estado = context.get_state(lambda: dict(circuito.ESTADO_INICIAL))
    nuevo, resultado = circuito.aplicar(estado, context.operation_name, context.get_input(), UMBRAL, ABIERTO_SEG)
    context.set_state(nuevo)
    if resultado is not None:
        context.set_result(resultado)


# 4) Actividades = adaptadores (reintento lo da Durable)
def _llamar(a, paso, ruta, **kw):
    """Adaptador con traza: cada intento (también los reintentos de Durable) queda en la consola."""
    t0 = time.perf_counter()
    try:
        r = _adp().post(ruta, a, **kw)
    except Exception as e:
        registrar_traza(a["idServicio"], paso, f"{e} · {round((time.perf_counter() - t0) * 1000)} ms", "falla")
        raise
    ms = round((time.perf_counter() - t0) * 1000)
    if not r.get("ok"):
        registrar_traza(a["idServicio"], paso, f"{r.get('motivo', '')} · {ms} ms", "rechazo")
    else:
        res = "repetido" if r.get("cargo") == "ya registrado" else "ok"
        registrar_traza(a["idServicio"], paso, f"{a.get('texto', '')} {ms} ms".strip(), res)
    return r


@app.activity_trigger(input_name="a")
def reservar_puerto(a: dict):
    return _llamar(a, "inventario", "inventario/reservas")


@app.activity_trigger(input_name="a")
def liberar_puerto(a: dict):
    return _llamar(a, "inventario_libera", "inventario/liberaciones")


@app.activity_trigger(input_name="a")
def activar_oss(a: dict):
    return _llamar(a, "oss", "oss/activaciones", modo=a.get("modoOss"))


@app.activity_trigger(input_name="a")
def desactivar_oss(a: dict):
    return _llamar(a, "oss_desactiva", "oss/desactivaciones")


@app.activity_trigger(input_name="a")
def registrar_cargo(a: dict):
    return _llamar(a, "facturacion", "facturacion/cargos", idem=a["idOperacion"])


@app.activity_trigger(input_name="a")
def notificar(a: dict):
    return _llamar(a, "notificacion", "notificaciones/avisos")


# 5) Guardar estado (Table Storage con ETag) y publicar el cambio en estado-servicio
@app.function_name("guardar_estado")
@app.activity_trigger(input_name="e")
@app.service_bus_topic_output(arg_name="out", topic_name="estado-servicio", connection="SB")
def guardar_estado_act(e: dict, out: func.Out[str]):
    nuevo = guardar_estado(e)
    registrar_traza(nuevo["idServicio"], "estado", f"{nuevo['estado']} {nuevo.get('motivo', '')}".strip())
    out.set(json.dumps({"idServicio": nuevo["idServicio"], "estado": nuevo["estado"]}))
    return nuevo["estado"]


# 6) API de estado: lectura separada (CQRS)
@app.route(route="estado/{idServicio}", methods=["GET"])
def api_estado(req: func.HttpRequest) -> func.HttpResponse:
    doc = leer_estado(req.route_params["idServicio"])
    return func.HttpResponse(json.dumps(doc or {}), status_code=200 if doc else 404, mimetype="application/json")


# 7) Traza del recorrido para la consola de demo
@app.route(route="traza/{idServicio}", methods=["GET"])
def api_traza(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(leer_traza(req.route_params["idServicio"])), mimetype="application/json")


# 8) Salud de los servicios (sin portal: la consola la muestra sin iniciar sesión)
@app.route(route="salud", methods=["GET"])
@app.durable_client_input(client_name="client")
async def api_salud(req: func.HttpRequest, client: df.DurableOrchestrationClient) -> func.HttpResponse:
    import requests
    from azure.identity import DefaultAzureCredential
    from azure.servicebus import ServiceBusClient, ServiceBusSubQueue

    salud = {}

    def medir(nombre, fn):
        t0 = time.perf_counter()
        try:
            extra = fn()
            salud[nombre] = {"ok": True, "ms": round((time.perf_counter() - t0) * 1000), **(extra or {})}
        except Exception as e:  # noqa: BLE001
            salud[nombre] = {"ok": False, "error": str(e)[:120]}

    def tablas():
        leer_estado("salud")

    def bus():
        with ServiceBusClient(os.environ["SB__fullyQualifiedNamespace"], DefaultAzureCredential()) as sb:
            with sb.get_subscription_receiver("alta-eventos", "orquestador", sub_queue=ServiceBusSubQueue.DEAD_LETTER) as rx:
                return {"dlq": len(rx.peek_messages(max_message_count=50))}

    def boveda():
        _clave_aws()

    def aws():
        r = requests.get(f"{os.environ['AWS_API_URL']}/facturacion/cargos/salud", headers={"x-api-key": _clave_aws()}, timeout=5)
        r.raise_for_status()

    async def durable():
        from datetime import datetime, timedelta, timezone

        desde = datetime.now(timezone.utc) - timedelta(hours=2)
        filas = await client.get_status_by(created_time_from=desde)
        cuenta = {}
        for f in filas:
            k = f.runtime_status.name if f.runtime_status else "Desconocido"
            cuenta[k] = cuenta.get(k, 0) + 1
        return {"instancias": cuenta}

    medir("tablas", tablas)
    medir("serviceBus", bus)
    medir("keyVault", boveda)
    medir("awsApi", aws)
    t0 = time.perf_counter()
    try:
        from datetime import datetime, timezone

        r = await client.read_entity_state(df.EntityId(*saga.ENTIDAD_CB))
        st = r.entity_state if r and r.entity_exists else None
        st = json.loads(st) if isinstance(st, str) else (st or {})
        hasta = st.get("abierto_hasta")
        quedan = (datetime.fromisoformat(hasta).replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).total_seconds() if hasta else 0
        salud["circuito"] = {"ok": True, "abierto": quedan > 0, "segundos": max(0, round(quedan)),
                             "ms": round((time.perf_counter() - t0) * 1000)}
    except Exception as e:  # noqa: BLE001
        salud["circuito"] = {"ok": False, "error": str(e)[:120]}
    t0 = time.perf_counter()
    try:
        extra = await durable()
        salud["durable"] = {"ok": True, "ms": round((time.perf_counter() - t0) * 1000), **extra}
    except Exception as e:  # noqa: BLE001
        salud["durable"] = {"ok": False, "error": str(e)[:120]}
    return func.HttpResponse(json.dumps(salud), mimetype="application/json")
