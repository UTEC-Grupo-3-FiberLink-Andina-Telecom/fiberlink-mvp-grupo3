"""Circuit breaker como Durable Entity: lógica pura, probada sin el runtime."""
from datetime import datetime, timedelta

ESTADO_INICIAL = {"fallas": 0, "abierto_hasta": None}


def aplicar(estado, operacion, arg, umbral=1, abierto_seg=300):
    """Devuelve (nuevo_estado, resultado)."""
    s = dict(estado or ESTADO_INICIAL)
    if operacion == "falla":
        s["fallas"] += 1
        if s["fallas"] >= umbral:
            s["abierto_hasta"] = (datetime.fromisoformat(arg) + timedelta(seconds=abierto_seg)).isoformat()
        return s, None
    if operacion == "exito":
        return dict(ESTADO_INICIAL), None
    if operacion == "esta_abierto":
        return s, bool(s["abierto_hasta"] and arg < s["abierto_hasta"])
    raise ValueError(f"operación desconocida: {operacion}")
