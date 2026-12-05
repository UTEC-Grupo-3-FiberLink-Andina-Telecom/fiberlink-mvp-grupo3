import pytest
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

from dominio import Estado, TransicionInvalida, guardar_estado, registrar_clave, validar_transicion


class Entidad(dict):
    def __init__(self, data, etag):
        super().__init__(data)
        self.metadata = {"etag": etag}


class TablaFalsa:
    def __init__(self):
        self.filas, self.v = {}, 0

    def create_entity(self, e):
        k = (e["PartitionKey"], e["RowKey"])
        if k in self.filas:
            raise ResourceExistsError("existe")
        self.v += 1
        self.filas[k] = Entidad(e, str(self.v))

    def get_entity(self, partition_key, row_key):
        if (partition_key, row_key) not in self.filas:
            raise ResourceNotFoundError("no")
        return self.filas[(partition_key, row_key)]

    def update_entity(self, e, mode, etag, match_condition):
        k = (e["PartitionKey"], e["RowKey"])
        assert self.filas[k].metadata["etag"] == etag, "ETag desactualizado"
        self.v += 1
        self.filas[k] = Entidad(e, str(self.v))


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
    t = TablaFalsa()
    assert registrar_clave("OP-1", t) is True
    assert registrar_clave("OP-1", t) is False


def test_guardar_estado_con_version():
    t = TablaFalsa()
    guardar_estado({"idServicio": "S1", "estado": "CONTRATADO"}, t)
    guardar_estado({"idServicio": "S1", "estado": "EN_ACTIVACION"}, t)
    assert t.filas[("S1", "estado")]["estado"] == "EN_ACTIVACION"
    with pytest.raises(TransicionInvalida):
        guardar_estado({"idServicio": "S1", "estado": "FACTURADO"}, t)
