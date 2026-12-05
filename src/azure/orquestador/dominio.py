"""Dominio del alta: estados del Entregable 2 (diagrama de estados) y acceso a Cosmos DB."""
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


# Transiciones permitidas (subconjunto del diagrama de estados del Entregable 2 que cubre el MVP).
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


_cliente = None


def _contenedor(nombre):
    """Cliente de Cosmos con identidad administrada (sin llaves)."""
    global _cliente
    if _cliente is None:
        from azure.cosmos import CosmosClient
        from azure.identity import DefaultAzureCredential

        _cliente = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=DefaultAzureCredential())
    db = _cliente.get_database_client(os.environ.get("COSMOS_DB", "fiberlink"))
    return db.get_container_client(nombre)


def registrar_clave(id_operacion, contenedor=None):
    """Consumidor idempotente: True la primera vez, False si la clave ya existía (409)."""
    from azure.cosmos.exceptions import CosmosResourceExistsError

    c = contenedor or _contenedor("claves")
    try:
        c.create_item({"id": id_operacion, "registrado": datetime.now(timezone.utc).isoformat()})
        return True
    except CosmosResourceExistsError:
        return False


def guardar_estado(evento, contenedor=None):
    """Guarda el estado con control de versión (ETag): una confirmación vieja no pisa una nueva."""
    from azure.core import MatchConditions
    from azure.cosmos.exceptions import CosmosResourceNotFoundError

    c = contenedor or _contenedor("estado")
    ids = evento["idServicio"]
    try:
        doc = c.read_item(ids, partition_key=ids)
    except CosmosResourceNotFoundError:
        doc = None
    validar_transicion(doc["estado"] if doc else None, evento["estado"])
    nuevo = {
        "id": ids,
        "idServicio": ids,
        "estado": Estado(evento["estado"]).value,
        "motivo": evento.get("motivo", ""),
        "actualizado": datetime.now(timezone.utc).isoformat(),
    }
    if doc is None:
        c.create_item(nuevo)
    else:
        c.replace_item(ids, nuevo, etag=doc["_etag"], match_condition=MatchConditions.IfNotModified)
    return nuevo


def leer_estado(id_servicio, contenedor=None):
    from azure.cosmos.exceptions import CosmosResourceNotFoundError

    c = contenedor or _contenedor("estado")
    try:
        d = c.read_item(id_servicio, partition_key=id_servicio)
        return {k: d[k] for k in ("idServicio", "estado", "motivo", "actualizado") if k in d}
    except CosmosResourceNotFoundError:
        return None
