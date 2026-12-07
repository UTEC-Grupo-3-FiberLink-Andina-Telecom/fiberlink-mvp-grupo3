import importlib.util
import pathlib

_p = pathlib.Path(__file__).parents[2] / "src/aws/notificaciones/handler.py"
_spec = importlib.util.spec_from_file_location("notificaciones", _p)
notif = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notif)


def test_falla_va_a_mesa_de_ayuda_con_ticket():
    asunto, cuerpo = notif.armar({"idServicio": "DEMO-AB12CD", "destino": "mesa_ayuda", "texto": "OSS sin respuesta"})
    assert asunto.startswith("[Mesa de ayuda] Ticket INC-AB12CD")
    assert "No se cobró" in cuerpo


def test_exito_va_al_supervisor():
    asunto, _ = notif.armar({"idServicio": "DEMO-AB12CD", "destino": "supervisor", "texto": "ok"})
    assert asunto == "[Supervisor de ventas y asesor] Activación confirmada · DEMO-AB12CD"
