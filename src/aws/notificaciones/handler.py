"""Avisos por rol: publica en Amazon SNS (suscripción por correo).

Fallas -> mesa de ayuda (con ticket); activaciones confirmadas -> supervisor de ventas y asesor.
En el MVP todos los roles llegan a los correos del equipo; en producción cada rol tiene su lista.
"""
import json
import os

import boto3

_sns = None

ROLES = {
    "mesa_ayuda": "Mesa de ayuda",
    "supervisor": "Supervisor de ventas y asesor",
}


def armar(body: dict) -> tuple[str, str]:
    ids = body.get("idServicio", "")
    destino = body.get("destino") or body.get("tipo", "aviso")
    rol = ROLES.get(destino, "Operaciones")
    texto = body.get("texto", "")
    if destino == "mesa_ayuda":
        ticket = "INC-" + ids.split("-")[-1]
        asunto = f"[{rol}] Ticket {ticket} · revisar activación {ids}"
        cuerpo = (f"Para: {rol}\nTicket: {ticket}\nServicio: {ids}\n\n{texto}\n\n"
                  "No se cobró al cliente. Acción: revisar y contactar al cliente para reprogramar.")
    elif destino == "supervisor":
        asunto = f"[{rol}] Activación confirmada · {ids}"
        cuerpo = f"Para: {rol}\nServicio: {ids}\n\n{texto}"
    else:
        asunto = f"[{rol}] {ids}"
        cuerpo = texto
    cuerpo += "\n\n(MVP FiberLink · Grupo 3: aviso simulado; todos los roles llegan a los correos del equipo)"
    return asunto[:100], cuerpo


def handler(event, context):
    global _sns
    _sns = _sns or boto3.client("sns")
    asunto, cuerpo = armar(json.loads(event.get("body") or "{}"))
    _sns.publish(TopicArn=os.environ["TOPIC_ARN"], Subject=asunto, Message=cuerpo)
    return {"statusCode": 202, "headers": {"content-type": "application/json"}, "body": json.dumps({"enviado": True})}
