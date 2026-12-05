"""Prueba la SAGA sin el runtime de Durable: un contexto falso registra cada tarea."""
from datetime import datetime, timezone

import pytest

import saga
from adaptadores import FallaTecnica


class Tarea:
    def __init__(self, tipo, nombre=None, data=None):
        self.tipo, self.nombre, self.data, self.cancelada = tipo, nombre, data, False

    def cancel(self):
        self.cancelada = True


class Ctx:
    current_utc_datetime = datetime(2026, 12, 7, 19, 0, tzinfo=timezone.utc)

    def __init__(self, alta):
        self.alta, self.senales = alta, []

    def get_input(self):
        return self.alta

    def call_activity(self, n, d):
        return Tarea("act", n, d)

    def call_activity_with_retry(self, n, r, d):
        return Tarea("act", n, d)

    def create_timer(self, t):
        self.timer = Tarea("timer")
        return self.timer

    def wait_for_external_event(self, n):
        self.evento = Tarea("evento", n)
        return self.evento

    def task_any(self, tareas):
        return Tarea("any", data=tareas)

    def call_entity(self, e, op, arg):
        return Tarea("entidad", op)

    def signal_entity(self, e, op, arg=None):
        self.senales.append(op)


def correr(respuestas, instalacion=True, circuito_abierto=False):
    """respuestas: nombre de actividad -> dict o excepción. Devuelve (resultado, llamadas, estados, ctx)."""
    ctx = Ctx({"idServicio": "S1", "idOperacion": "OP-1"})
    gen = saga.orquestador_alta(ctx)
    llamadas, estados, valor = [], [], None
    try:
        t = gen.send(None)
        while True:
            enviar, lanzar = None, None
            if t.tipo == "act":
                llamadas.append(t.nombre)
                if t.nombre == "guardar_estado":
                    estados.append(t.data["estado"])
                r = respuestas.get(t.nombre, {"ok": True})
                if isinstance(r, Exception):
                    lanzar = r
                else:
                    enviar = r
            elif t.tipo == "any":
                enviar = ctx.evento if instalacion else ctx.timer
            elif t.tipo == "entidad":
                enviar = circuito_abierto
            t = gen.throw(lanzar) if lanzar else gen.send(enviar)
    except StopIteration as fin:
        valor = fin.value
    return valor, llamadas, estados, ctx


def test_alta_feliz_un_solo_cargo():
    valor, llamadas, estados, ctx = correr({})
    assert valor == "FACTURADO"
    assert llamadas.count("registrar_cargo") == 1
    assert estados == ["CONTRATADO", "EN_ACTIVACION", "ACTIVO", "FACTURADO"]
    assert ctx.timer.cancelada and ctx.senales == ["exito"]


def test_oss_rechaza_compensa_sin_cobrar():
    valor, llamadas, estados, _ = correr({"activar_oss": {"ok": False, "motivo": "sin señal"}})
    assert valor == "FALLIDO"
    assert "registrar_cargo" not in llamadas and "liberar_puerto" in llamadas
    assert estados[-2:] == ["EN_COMPENSACION", "FALLIDO"]


def test_oss_no_responde_queda_pendiente_sin_cobrar():
    valor, llamadas, estados, ctx = correr({"activar_oss": FallaTecnica("timeout")})
    assert valor == "PENDIENTE_CONFIRMACION"
    assert "registrar_cargo" not in llamadas and "liberar_puerto" not in llamadas
    assert ctx.senales == ["falla"] and "notificar" in llamadas


def test_circuito_abierto_no_llama_a_oss():
    valor, llamadas, _, _ = correr({}, circuito_abierto=True)
    assert valor == "PENDIENTE_CONFIRMACION" and "activar_oss" not in llamadas


def test_instalacion_vencida_alerta_y_no_activa():
    valor, llamadas, _, _ = correr({}, instalacion=False)
    assert valor == "CONTRATADO" and "activar_oss" not in llamadas and "notificar" in llamadas


def test_sin_capacidad_compensa_desde_contratado():
    valor, llamadas, estados, _ = correr({"reservar_puerto": {"ok": False, "motivo": "sin capacidad"}})
    assert valor == "FALLIDO" and estados == ["CONTRATADO", "EN_COMPENSACION", "FALLIDO"]
    assert "liberar_puerto" not in llamadas


@pytest.mark.parametrize("modo", ["ok", "rechaza"])
def test_lambda_oss(modo):
    import importlib.util
    import json
    import pathlib
    p = pathlib.Path(__file__).resolve().parents[2] / "src/aws/oss/handler.py"
    spec = importlib.util.spec_from_file_location("oss", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    r = m.handler({"path": "/oss/activaciones", "body": json.dumps({"idServicio": "S1", "modoOss": modo})}, None)
    assert r["statusCode"] == (200 if modo == "ok" else 422)
