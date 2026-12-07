"""Escenarios de la demo contra el MVP desplegado (guion de la exposición).

Requiere: APIM_URL, APIM_KEY, AWS_API_URL, AWS_API_KEY (los entrega el job cd con terraform output).
"""
import os
import time
import uuid

import pytest
import requests

APIM, KEY = os.getenv("APIM_URL"), os.getenv("APIM_KEY")
MOCKS, MKEY = os.getenv("AWS_API_URL"), os.getenv("AWS_API_KEY")
pytestmark = pytest.mark.skipif(not (APIM and KEY and MOCKS and MKEY), reason="MVP no desplegado")
# En la rama de adaptación la clave es de la Function (x-functions-key); se envían ambos encabezados.
H = {"Ocp-Apim-Subscription-Key": KEY or "", "x-functions-key": KEY or "", "content-type": "application/json"}


def alta(**extra):
    s = f"SRV-{uuid.uuid4().hex[:8]}"
    return {"idServicio": s, "idOperacion": f"OP-{s}", "plan": "Hogar 600 Mbps", **extra}


def enviar(ruta, cuerpo):
    r = requests.post(f"{APIM}/{ruta}", json=cuerpo, headers=H, timeout=15)
    assert r.status_code in (200, 201, 202), r.text


def esperar(ids, finales, limite=150):
    fin = time.time() + limite
    while time.time() < fin:
        r = requests.get(f"{APIM}/estado/{ids}", headers=H, timeout=15)
        if r.status_code == 200 and r.json().get("estado") in finales:
            return r.json()["estado"]
        time.sleep(5)
    pytest.fail(f"{ids} no llegó a {finales}")


def cargos(ids):
    r = requests.get(f"{MOCKS}/facturacion/cargos/{ids}", headers={"x-api-key": MKEY}, timeout=15)
    return r.json()["cargos"]


def test_1_alta_feliz_un_solo_cargo():
    a = alta()
    enviar("contratos", a)
    time.sleep(10)
    enviar("instalaciones", {"idServicio": a["idServicio"], "idOperacion": f"INST-{a['idServicio']}"})
    assert esperar(a["idServicio"], {"FACTURADO"}) == "FACTURADO"
    assert cargos(a["idServicio"]) == 1


def test_2_confirmacion_repetida_no_cobra_dos_veces():
    """HU-202 ESC-202-P01: el OSS repite la confirmación de una operación que ya registró su cargo."""
    a = alta()
    enviar("contratos", a)
    time.sleep(10)
    enviar("instalaciones", {"idServicio": a["idServicio"], "idOperacion": f"INST-{a['idServicio']}"})
    esperar(a["idServicio"], {"FACTURADO"})
    enviar("confirmaciones", {"idServicio": a["idServicio"], "idOperacion": f"ACT-{a['idServicio']}"})
    time.sleep(15)
    assert esperar(a["idServicio"], {"FACTURADO"}, limite=20) == "FACTURADO"
    assert cargos(a["idServicio"]) == 1


def test_3_oss_rechaza_compensa_sin_cobrar():
    a = alta(modoOss="rechaza")
    enviar("contratos", a)
    time.sleep(10)
    enviar("instalaciones", {"idServicio": a["idServicio"], "idOperacion": f"INST-{a['idServicio']}"})
    assert esperar(a["idServicio"], {"FALLIDO"}) == "FALLIDO"
    assert cargos(a["idServicio"]) == 0


def test_4_oss_no_responde_pendiente_y_alerta():
    a = alta(modoOss="timeout")
    enviar("contratos", a)
    time.sleep(10)
    enviar("instalaciones", {"idServicio": a["idServicio"], "idOperacion": f"INST-{a['idServicio']}"})
    assert esperar(a["idServicio"], {"PENDIENTE_CONFIRMACION"}, limite=240) == "PENDIENTE_CONFIRMACION"
    assert cargos(a["idServicio"]) == 0
