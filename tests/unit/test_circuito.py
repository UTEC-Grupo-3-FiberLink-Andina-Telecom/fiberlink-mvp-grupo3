from circuito import ESTADO_INICIAL, aplicar

T0 = "2026-12-07T19:00:00+00:00"


def test_abre_tras_umbral_y_expira():
    s, _ = aplicar(ESTADO_INICIAL, "falla", T0, umbral=2, abierto_seg=300)
    assert aplicar(s, "esta_abierto", T0, umbral=2)[1] is False
    s, _ = aplicar(s, "falla", T0, umbral=2, abierto_seg=300)
    assert aplicar(s, "esta_abierto", "2026-12-07T19:02:00+00:00")[1] is True
    assert aplicar(s, "esta_abierto", "2026-12-07T19:06:00+00:00")[1] is False


def test_exito_cierra():
    s, _ = aplicar(ESTADO_INICIAL, "falla", T0)
    s, _ = aplicar(s, "exito", T0)
    assert s == ESTADO_INICIAL
