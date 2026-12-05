"""Function App «orquestador» (Durable Functions, modelo Python v2).

Componentes del C4 nivel 3: receptor, orquestador del alta, circuito_oss (entidad),
adaptadores (actividades), guardar_estado, publicador (change feed = outbox) y API de estado (CQRS).
"""
import json
import logging
import os

import azure.durable_functions as df
import azure.functions as func

import circuito
import saga
from adaptadores import Adaptador
from dominio import guardar_estado, leer_estado, registrar_clave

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


# 1) Receptor: consumidor idempotente (EDA)
@app.service_bus_topic_trigger(arg_name="msg", topic_name="alta-eventos", subscription_name="orquestador", connection="SB")
@app.durable_client_input(client_name="client")
async def receptor(msg: func.ServiceBusMessage, client: df.DurableOrchestrationClient):
    evento = json.loads(msg.get_body())
    tipo = msg.label or evento.get("tipo")
    op, ids = evento["idOperacion"], evento["idServicio"]
    if tipo == "ContratoFirmado":
        if not registrar_clave(op):
            logging.warning("Duplicado descartado: %s", op)
            return
        await client.start_new("orquestador_alta", instance_id=ids, client_input=evento)
    elif tipo == "InstalacionCompletada":
        await client.raise_event(ids, "InstalacionCompletada", evento)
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
@app.activity_trigger(input_name="a")
def reservar_puerto(a: dict):
    return _adp().post("inventario/reservas", a)


@app.activity_trigger(input_name="a")
def liberar_puerto(a: dict):
    return _adp().post("inventario/liberaciones", a)


@app.activity_trigger(input_name="a")
def activar_oss(a: dict):
    return _adp().post("oss/activaciones", a, modo=a.get("modoOss"))


@app.activity_trigger(input_name="a")
def desactivar_oss(a: dict):
    return _adp().post("oss/desactivaciones", a)


@app.activity_trigger(input_name="a")
def registrar_cargo(a: dict):
    return _adp().post("facturacion/cargos", a, idem=a["idOperacion"])


@app.activity_trigger(input_name="a")
def notificar(a: dict):
    return _adp().post("notificaciones/avisos", a)


# 5) Guardar estado (Cosmos con ETag) y publicador por change feed = transactional outbox
@app.function_name("guardar_estado")
@app.activity_trigger(input_name="e")
def guardar_estado_act(e: dict):
    return guardar_estado(e)["estado"]


@app.cosmos_db_trigger(arg_name="docs", database_name="fiberlink", container_name="estado",
                       connection="COSMOS", lease_container_name="leases")
@app.service_bus_topic_output(arg_name="out", topic_name="estado-servicio", connection="SB")
def publicador(docs: func.DocumentList, out: func.Out[str]):
    cambios = [{"idServicio": d["idServicio"], "estado": d["estado"], "version": d.get("_etag")} for d in docs]
    out.set(json.dumps(cambios))


# 6) API de estado: lectura separada (CQRS)
@app.route(route="estado/{idServicio}", methods=["GET"])
def api_estado(req: func.HttpRequest) -> func.HttpResponse:
    doc = leer_estado(req.route_params["idServicio"])
    return func.HttpResponse(json.dumps(doc or {}), status_code=200 if doc else 404, mimetype="application/json")
