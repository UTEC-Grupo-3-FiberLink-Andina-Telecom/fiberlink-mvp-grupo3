"""Dominio del alta: estados del Entregable 2 y persistencia en Azure Table Storage.

Adaptación del MVP: la suscripción del curso no tiene habilitado Cosmos DB, así que el estado y las
claves de operación viven en Table Storage, que también usa ETag (control de versión) y
inserción condicional (consumidor idempotente).
"""
import os
from datetime import datetime, timezone
from enum import Enum


class Estado(str, Enum):
    CONTRATADO = "CONTRATADO"
    EN_ACTIVACION = "EN_ACTIVACION"
    ACTIVO = "ACTIVO"
    FACTURADO = "FACTURADO"
    PENDIENTE_CONFIRMACION = "PENDIENTE_CONFIRMACION"
    EN_COMPENSACION = "EN_COMPENSACION"
    FALLIDO = "FALLIDO"


TRANSICIONES = {
    None: {Estado.CONTRATADO},
    Estado.CONTRATADO: {Estado.EN_ACTIVACION, Estado.EN_COMPENSACION},
    Estado.EN_ACTIVACION: {Estado.ACTIVO, Estado.PENDIENTE_CONFIRMACION, Estado.EN_COMPENSACION},
    Estado.PENDIENTE_CONFIRMACION: {Estado.EN_ACTIVACION, Estado.EN_COMPENSACION},
    Estado.ACTIVO: {Estado.FACTURADO},
    Estado.EN_COMPENSACION: {Estado.FALLIDO},
    Estado.FACTURADO: set(),
    Estado.FALLIDO: set(),
}


class TransicionInvalida(Exception):
    pass


def validar_transicion(actual, nuevo):
    actual = Estado(actual) if actual else None
    nuevo = Estado(nuevo)
    if nuevo not in TRANSICIONES[actual]:
        raise TransicionInvalida(f"{actual} -> {nuevo} no está permitida")
    return nuevo


def _tabla(nombre):
    """Cliente de tabla con identidad administrada (sin llaves)."""
    from azure.data.tables import TableClient
    from azure.identity import DefaultAzureCredential

    return TableClient(endpoint=os.environ["TABLE_ENDPOINT"], table_name=nombre, credential=DefaultAzureCredential())


def registrar_clave(id_operacion, tabla=None):
    """Consumidor idempotente: True la primera vez, False si la clave ya existía."""
    from azure.core.exceptions import ResourceExistsError

    t = tabla or _tabla("claves")
    try:
        t.create_entity({"PartitionKey": "op", "RowKey": id_operacion, "registrado": datetime.now(timezone.utc).isoformat()})
        return True
    except ResourceExistsError:
        return False


def guardar_estado(evento, tabla=None):
    """Guarda el estado con control de versión (ETag): una confirmación vieja no pisa una nueva."""
    from azure.core import MatchConditions
    from azure.core.exceptions import ResourceNotFoundError
    from azure.data.tables import UpdateMode

    t = tabla or _tabla("estado")
    ids = evento["idServicio"]
    try:
        doc = t.get_entity(partition_key=ids, row_key="estado")
    except ResourceNotFoundError:
        doc = None
    validar_transicion(doc["estado"] if doc else None, evento["estado"])
    nuevo = {
        "PartitionKey": ids,
        "RowKey": "estado",
        "idServicio": ids,
        "estado": Estado(evento["estado"]).value,
        "motivo": evento.get("motivo", ""),
        "actualizado": datetime.now(timezone.utc).isoformat(),
    }
    if doc is None:
        t.create_entity(nuevo)
    else:
        t.update_entity(nuevo, mode=UpdateMode.REPLACE, etag=doc.metadata["etag"], match_condition=MatchConditions.IfNotModified)
    return nuevo


def leer_estado(id_servicio, tabla=None):
    from azure.core.exceptions import ResourceNotFoundError

    t = tabla or _tabla("estado")
    try:
        d = t.get_entity(partition_key=id_servicio, row_key="estado")
        return {k: d[k] for k in ("idServicio", "estado", "motivo", "actualizado") if k in d}
    except ResourceNotFoundError:
        return None


def registrar_traza(id_servicio, paso, detalle="", resultado="ok", tabla=None):
    """Traza del recorrido (para la consola de demo). Nunca interrumpe el flujo del alta."""
    import uuid

    try:
        t = tabla or _tabla("traza")
        ahora = datetime.now(timezone.utc).isoformat()
        t.create_entity(
            # RowKey sin / \\ # ? (Table Storage no los admite en las claves)
            {"PartitionKey": id_servicio, "RowKey": f"{ahora}_{uuid.uuid4().hex[:6]}", "paso": paso,
             "detalle": str(detalle)[:200], "resultado": resultado, "momento": ahora}
        )
    except Exception as e:  # noqa: BLE001 - la traza es observabilidad, no negocio: se registra y se sigue
        import logging

        logging.warning("No se pudo registrar la traza de %s: %s", id_servicio, e)


def leer_traza(id_servicio, tabla=None):
    t = tabla or _tabla("traza")
    filas = t.query_entities("PartitionKey eq @p", parameters={"p": id_servicio})
    return sorted(
        ({k: f[k] for k in ("paso", "detalle", "resultado", "momento") if k in f} for f in filas),
        key=lambda f: f["momento"],
    )
