import importlib.util
import pathlib

_p = pathlib.Path(__file__).parents[2] / "src/aws/notificaciones/handler.py"
_spec = importlib.util.spec_from_file_location("notificaciones", _p)
notif = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(notif)


def test_sin_confirmacion_va_a_backoffice():
    asunto, cuerpo = notif.armar({"idServicio": "DEMO-AB12CD", "destino": "backoffice", "texto": "OSS sin respuesta"})
    assert asunto.startswith("[Backoffice] Caso BO-AB12CD")
    assert "No se cobró" in cuerpo


def test_rechazo_va_al_coordinador_de_instalaciones():
    asunto, _ = notif.armar({"idServicio": "DEMO-AB12CD", "destino": "coordinador", "texto": "Puerto ocupado"})
    assert asunto.startswith("[Coordinador de instalaciones] Caso TAR-AB12CD")


def test_exito_va_al_supervisor():
    asunto, _ = notif.armar({"idServicio": "DEMO-AB12CD", "destino": "supervisor", "texto": "ok"})
    assert asunto == "[Supervisor de ventas y asesor] Activación confirmada · DEMO-AB12CD"
