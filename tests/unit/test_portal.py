"""Consola de demo: sirve la página sin claves y solo acepta servicios DEMO-*."""

import importlib.util
import json
import pathlib


def _modulo(monkeypatch):
    for k, v in {"AZURE_URL": "https://az/api", "AZURE_KEY": "secreto-az", "MOCKS_URL": "https://aws/mvp",
                 "MOCKS_KEY": "secreto-aws", "APPI_URL": "https://portal/appi", "CW_URL": "https://cw"}.items():
        monkeypatch.setenv(k, v)
    p = pathlib.Path(__file__).resolve().parents[2] / "src/aws/portal/handler.py"
    spec = importlib.util.spec_from_file_location("portal", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _ev(metodo, ruta, cuerpo=None):
    return {"rawPath": ruta, "requestContext": {"http": {"method": metodo}}, "body": json.dumps(cuerpo) if cuerpo else None}


def test_pagina_sin_claves(monkeypatch):
    m = _modulo(monkeypatch)
    r = m.handler(_ev("GET", "/"), None)
    assert r["statusCode"] == 200 and "text/html" in r["headers"]["content-type"]
    assert "secreto" not in r["body"] and "https://portal/appi" in r["body"]


def test_rechaza_servicios_que_no_son_demo(monkeypatch):
    m = _modulo(monkeypatch)
    r = m.handler(_ev("POST", "/api/contratos", {"idServicio": "SRV-1", "idOperacion": "OP-1"}), None)
    assert r["statusCode"] == 400


def test_reenvia_a_azure_con_clave(monkeypatch):
    m = _modulo(monkeypatch)
    vistos = []

    def falso(metodo, url, cab, cuerpo=None, timeout=10):
        vistos.append((url, cab))
        return 202, {"aceptado": True}, 12

    monkeypatch.setattr(m, "_http", falso)
    r = m.handler(_ev("POST", "/api/contratos", {"idServicio": "DEMO-1", "idOperacion": "OP-DEMO-1"}), None)
    assert json.loads(r["body"])["codigo"] == 202
    assert vistos[0][0] == "https://az/api/contratos" and vistos[0][1]["x-functions-key"] == "secreto-az"


def test_traza_y_salud_pasan_por_la_lambda(monkeypatch):
    m = _modulo(monkeypatch)

    def falso(metodo, url, cab, cuerpo=None, timeout=10):
        if url.endswith("/salud"):
            return 200, {"serviceBus": {"ok": True, "dlq": 0}}, 30
        return 200, [{"paso": "ingesta"}], 15

    monkeypatch.setattr(m, "_http", falso)
    monkeypatch.setattr(m, "_metricas_lambdas", lambda: {"oss": {"invocaciones": 3, "errores": 0}})
    traza = json.loads(m.handler(_ev("GET", "/api/traza/DEMO-1"), None)["body"])
    assert traza["traza"][0]["paso"] == "ingesta"
    salud = json.loads(m.handler(_ev("GET", "/api/salud"), None)["body"])
    assert salud["azure"]["funcion"]["ok"] and salud["lambdas"]["oss"]["invocaciones"] == 3


def test_consola_define_las_ventanas_de_los_4_escenarios():
    import pathlib
    import re

    html = (pathlib.Path(__file__).parents[2] / "src/aws/portal/index.html").read_text(encoding="utf-8")
    for nombre in ("ventana", "ventanaFinal", "formulario", "separador"):
        assert re.search(rf"function {nombre}\(", html), nombre
    for nombre in ("PRE_REP", "PRUEBA_REP", "FINAL", "FORM_CONTRATO", "FORM_INSTAL"):
        assert f"const {nombre}=" in html, nombre
