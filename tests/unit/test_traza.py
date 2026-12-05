"""Traza del recorrido: se guarda en orden y nunca rompe el flujo del alta."""

from dominio import leer_traza, registrar_traza


class TablaTraza:
    def __init__(self):
        self.filas = []

    def create_entity(self, e):
        self.filas.append(e)

    def query_entities(self, filtro, parameters):
        return [f for f in self.filas if f["PartitionKey"] == parameters["p"]]


class TablaRota:
    def create_entity(self, e):
        raise RuntimeError("sin conexión")


def test_traza_en_orden_y_por_servicio():
    t = TablaTraza()
    registrar_traza("S1", "ingesta", "ContratoFirmado", tabla=t)
    registrar_traza("S2", "ingesta", "otro", tabla=t)
    registrar_traza("S1", "facturacion", "ya registrado", "repetido", tabla=t)
    pasos = leer_traza("S1", tabla=t)
    assert [p["paso"] for p in pasos] == ["ingesta", "facturacion"]
    assert pasos[1]["resultado"] == "repetido"
    assert not any(c in f["RowKey"] for f in t.filas for c in "/\\#?")  # caracteres prohibidos en Table Storage


def test_traza_no_interrumpe_el_alta():
    registrar_traza("S1", "ingesta", tabla=TablaRota())
