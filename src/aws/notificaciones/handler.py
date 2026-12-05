"""Avisos al cliente y alertas: publica en Amazon SNS (suscripción por correo)."""
import json
import os

import boto3

_sns = None


def handler(event, context):
    global _sns
    _sns = _sns or boto3.client("sns")
    body = json.loads(event.get("body") or "{}")
    asunto = f"FiberLink · {body.get('tipo', 'aviso')} · {body.get('idServicio', '')}"[:100]
    _sns.publish(TopicArn=os.environ["TOPIC_ARN"], Subject=asunto, Message=body.get("texto", ""))
    return {"statusCode": 202, "headers": {"content-type": "application/json"}, "body": json.dumps({"enviado": True})}
