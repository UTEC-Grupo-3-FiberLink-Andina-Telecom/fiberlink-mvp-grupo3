"""Facturación simulada: la misma Idempotency-Key no genera un segundo cargo."""

import importlib.util
import json
import pathlib

from botocore.exceptions import ClientError


class TablaFalsa:
    def __init__(self):
        self.filas = {}

    def put_item(self, Item, ConditionExpression=None):
        clave = (Item["idServicio"], Item["registro"])
        if ConditionExpression and clave in self.filas:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.filas[clave] = Item


def _modulo(tabla):
    p = pathlib.Path(__file__).resolve().parents[2] / "src/aws/facturacion/handler.py"
    spec = importlib.util.spec_from_file_location("facturacion", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._tabla = tabla
    return m


def _cobrar(m, idem):
    ev = {"path": "/facturacion/cargos", "headers": {"Idempotency-Key": idem}, "body": json.dumps({"idServicio": "S1"})}
    return m.handler(ev, None)["statusCode"]


def test_reintento_con_misma_clave_no_cobra_dos_veces():
    t = TablaFalsa()
    m = _modulo(t)
    assert _cobrar(m, "OP-1") == 201
    assert _cobrar(m, "OP-1") == 200
    assert len(t.filas) == 1


def test_claves_distintas_son_cargos_distintos():
    t = TablaFalsa()
    m = _modulo(t)
    assert _cobrar(m, "OP-1") == 201 and _cobrar(m, "OP-2") == 201
    assert len(t.filas) == 2
