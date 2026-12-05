"""Adaptadores (anti-corruption layer) hacia los sistemas simulados en AWS.

2xx -> {"ok": True, ...}; 4xx -> {"ok": False, "motivo": ...} (rechazo de negocio, no se reintenta);
5xx o timeout -> excepción (falla técnica: Durable reintenta y el circuit breaker cuenta la falla).
"""
import requests


class RechazoNegocio(Exception):
    pass


class FallaTecnica(Exception):
    pass


class Adaptador:
    def __init__(self, base_url, api_key, timeout=3.0, session=None):
        self.base = base_url.rstrip("/")
        self.key = api_key
        self.timeout = timeout
        self.http = session or requests.Session()

    def post(self, ruta, cuerpo, idem=None, modo=None):
        headers = {"x-api-key": self.key, "content-type": "application/json"}
        if idem:
            headers["Idempotency-Key"] = idem
        if modo:
            headers["x-mock-mode"] = modo
        try:
            r = self.http.post(f"{self.base}/{ruta.lstrip('/')}", json=cuerpo, headers=headers, timeout=self.timeout)
        except requests.Timeout as e:
            raise FallaTecnica(f"timeout en {ruta}") from e
        except requests.ConnectionError as e:
            raise FallaTecnica(f"sin conexión a {ruta}") from e
        if 200 <= r.status_code < 300:
            data = r.json() if r.content else {}
            return {"ok": True, **data}
        if 400 <= r.status_code < 500:
            motivo = (r.json() if r.content else {}).get("motivo", f"HTTP {r.status_code}")
            return {"ok": False, "motivo": motivo}
        raise FallaTecnica(f"HTTP {r.status_code} en {ruta}")
