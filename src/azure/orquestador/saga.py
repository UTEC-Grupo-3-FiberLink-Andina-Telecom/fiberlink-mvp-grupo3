"""Orquestador del alta (SAGA orquestada con compensación).

Generador Durable puro: recibe el contexto y produce tareas; se prueba con un contexto falso.
Estados = diagrama de estados del Entregable 2.
"""
from datetime import timedelta

from dominio import Estado

ENTIDAD_CB = ("circuito_oss", "oss")


def orquestador_alta(ctx, df=None, plazo_seg=120):
    alta = ctx.get_input()
    ids = alta["idServicio"]
    retry = df.RetryOptions(first_retry_interval_in_milliseconds=2000, max_number_of_attempts=3) if df else None
    cb = df.EntityId(*ENTIDAD_CB) if df else ENTIDAD_CB
    hechos = []

    def estado(e, motivo=""):
        return ctx.call_activity("guardar_estado", {"idServicio": ids, "estado": e.value, "motivo": motivo})

    def avisar(destino, texto):
        # destino según HU-201: backoffice (sin confirmación), coordinador (rechazo), supervisor (activación)
        return ctx.call_activity("notificar", {"idServicio": ids, "tipo": destino, "destino": destino, "texto": texto})

    yield estado(Estado.CONTRATADO)
    try:
        r = yield ctx.call_activity_with_retry("reservar_puerto", retry, alta)
        if not r["ok"]:
            raise _Rechazo(r["motivo"])
        hechos.append("puerto")

        # Espera InstalaciónCompletada con temporizador (24/72 h en producción; segundos en la demo)
        timer = ctx.create_timer(ctx.current_utc_datetime + timedelta(seconds=plazo_seg))
        inst = ctx.wait_for_external_event("InstalacionCompletada")
        ganador = yield ctx.task_any([inst, timer])
        if ganador is timer:
            yield avisar("backoffice", "Instalación no confirmada en plazo: reprogramar la visita o cancelar el contrato.")
            return Estado.CONTRATADO.value
        timer.cancel()
        yield estado(Estado.EN_ACTIVACION)

        abierto = yield ctx.call_entity(cb, "esta_abierto", ctx.current_utc_datetime.isoformat())
        if abierto:
            yield avisar("backoffice", "OSS no disponible (circuito abierto): activación en espera, sin cobro.")
            yield estado(Estado.PENDIENTE_CONFIRMACION, "circuito OSS abierto")
            return Estado.PENDIENTE_CONFIRMACION.value
        try:
            r = yield ctx.call_activity_with_retry("activar_oss", retry, alta)
            ctx.signal_entity(cb, "exito")
        except Exception:
            ctx.signal_entity(cb, "falla", ctx.current_utc_datetime.isoformat())
            yield avisar("backoffice", "OSS sin respuesta tras 3 intentos: activación pendiente de confirmar, sin cobro.")
            yield estado(Estado.PENDIENTE_CONFIRMACION, "OSS sin respuesta: no se cobra ni se compensa a ciegas")
            return Estado.PENDIENTE_CONFIRMACION.value
        if not r["ok"]:
            raise _Rechazo(r["motivo"])
        hechos.append("oss")
        yield estado(Estado.ACTIVO)

        yield ctx.call_activity_with_retry("registrar_cargo", retry, alta)
        yield estado(Estado.FACTURADO)
        yield avisar("supervisor", "Activación confirmada por el OSS y un solo cargo registrado. El cliente recibe su bienvenida.")
        return Estado.FACTURADO.value
    except _Rechazo as e:
        yield estado(Estado.EN_COMPENSACION, str(e))
        for paso in reversed(hechos):
            compensa = {"oss": "desactivar_oss", "puerto": "liberar_puerto"}[paso]
            yield ctx.call_activity_with_retry(compensa, retry, alta)
        yield estado(Estado.FALLIDO, str(e))
        yield avisar("coordinador", f"Activación rechazada: {e}. Saga compensada, sin cobro. Tarea: reasignar puerto y reprogramar.")
        return Estado.FALLIDO.value


class _Rechazo(Exception):
    pass
