import pytest
from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError

from dominio import Estado, TransicionInvalida, guardar_estado, registrar_clave, validar_transicion


class ContenedorFalso:
    def __init__(self):
        self.items, self.v = {}, 0

    def create_item(self, item):
        if item["id"] in self.items:
            raise CosmosResourceExistsError(message="existe")
        self.v += 1
        self.items[item["id"]] = {**item, "_etag": str(self.v)}

    def read_item(self, item, partition_key):
        if item not in self.items:
            raise CosmosResourceNotFoundError(message="no")
        return self.items[item]

    def replace_item(self, item, body, etag, match_condition):
        assert self.items[item]["_etag"] == etag, "ETag desactualizado"
        self.v += 1
        self.items[item] = {**body, "_etag": str(self.v)}


def test_camino_feliz_permitido():
    actual = None
    for e in ["CONTRATADO", "EN_ACTIVACION", "ACTIVO", "FACTURADO"]:
        actual = validar_transicion(actual, e)
    assert actual is Estado.FACTURADO


def test_no_se_cobra_sin_activar():
    with pytest.raises(TransicionInvalida):
        validar_transicion("EN_ACTIVACION", "FACTURADO")


def test_compensacion_termina_en_fallido():
    assert validar_transicion("EN_COMPENSACION", "FALLIDO") is Estado.FALLIDO
    with pytest.raises(TransicionInvalida):
        validar_transicion("FALLIDO", "ACTIVO")


def test_consumidor_idempotente():
    c = ContenedorFalso()
    assert registrar_clave("OP-1", c) is True
    assert registrar_clave("OP-1", c) is False


def test_guardar_estado_con_version():
    c = ContenedorFalso()
    guardar_estado({"idServicio": "S1", "estado": "CONTRATADO"}, c)
    guardar_estado({"idServicio": "S1", "estado": "EN_ACTIVACION"}, c)
    assert c.items["S1"]["estado"] == "EN_ACTIVACION"
    with pytest.raises(TransicionInvalida):
        guardar_estado({"idServicio": "S1", "estado": "FACTURADO"}, c)
