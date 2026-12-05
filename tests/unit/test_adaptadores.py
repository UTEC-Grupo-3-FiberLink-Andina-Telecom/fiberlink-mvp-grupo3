import pytest
import requests
import responses

from adaptadores import Adaptador, FallaTecnica

URL = "https://mocks.example.com/mvp"


@responses.activate
def test_2xx_ok_y_envia_api_key_e_idempotencia():
    responses.post(f"{URL}/facturacion/cargos", json={"cargo": "registrado"}, status=201)
    r = Adaptador(URL, "k").post("facturacion/cargos", {"idServicio": "S1"}, idem="OP-1")
    assert r == {"ok": True, "cargo": "registrado"}
    h = responses.calls[0].request.headers
    assert h["x-api-key"] == "k" and h["Idempotency-Key"] == "OP-1"


@responses.activate
def test_4xx_es_rechazo_de_negocio():
    responses.post(f"{URL}/oss/activaciones", json={"motivo": "Puerto sin señal óptica"}, status=422)
    assert Adaptador(URL, "k").post("oss/activaciones", {}) == {"ok": False, "motivo": "Puerto sin señal óptica"}


@responses.activate
def test_5xx_es_falla_tecnica():
    responses.post(f"{URL}/oss/activaciones", status=504)
    with pytest.raises(FallaTecnica):
        Adaptador(URL, "k").post("oss/activaciones", {})


@responses.activate
def test_timeout_es_falla_tecnica():
    responses.post(f"{URL}/oss/activaciones", body=requests.Timeout())
    with pytest.raises(FallaTecnica):
        Adaptador(URL, "k").post("oss/activaciones", {})
