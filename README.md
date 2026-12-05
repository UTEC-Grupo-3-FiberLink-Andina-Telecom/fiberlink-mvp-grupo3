# FiberLink · MVP multinube (Entregable 3 · Grupo 3)

MVP del **flujo crítico del caso Andina Telecom**: contrato → instalación → activación → **cobro único**.
Es el C4 nivel 3 del contenedor «Orquestador del ciclo de vida» (Entregable 2 v17), desplegado en **Azure + AWS**,
**100 % con Terraform** y **CI/CD en GitHub Actions con OIDC** (sin llaves guardadas).

> **`main` = versión desplegada.** La suscripción del curso no tiene registrados Cosmos DB ni API Management, así que
> la entrada es la Function `ingesta` y el estado vive en Table Storage (con ETag). Se mantienen EDA, SAGA y resiliencia;
> se pierden el outbox por change feed (el cambio se publica desde la misma actividad, al menos una vez) y el límite de
> llamadas de API Management. La versión ideal, con **Cosmos DB y API Management**, está en la rama
> **`ideal-cosmos-apim`** y se despliega igual cuando la suscripción tenga esos dos proveedores registrados.

```
Consola de demo (AWS: API Gateway HTTP + Lambda) ──HTTPS + clave──► Function «ingesta» (Azure)
                                                    │ MessageId = idOperacion
                                Service Bus «alta-eventos» (duplicados · DLQ)
                                                    │ AMQP
                     Function App «orquestador» (Flex Consumption · Python 3.11)
                     ├─ receptor (trigger Service Bus) ─► Table «claves» (consumidor idempotente)
                     ├─ orquestador_alta (Durable · SAGA con compensación + temporizador)
                     ├─ circuito_oss (Durable Entity · circuit breaker)
                     ├─ actividades = adaptadores ──HTTPS + API key (Key Vault)──► AWS API Gateway REST
                     │                                    ├─ Lambda inventario / oss (ok·rechaza·timeout)
                     │                                    ├─ Lambda facturación ─► DynamoDB «cargos» (1 por Idempotency-Key)
                     │                                    └─ Lambda notificaciones ─► SNS (correo)
                     ├─ guardar_estado ─► Table «estado» (ETag) ─► topic estado-servicio
                     └─ api_estado (HTTP GET /estado/{id})  (lectura separada = CQRS)
```

## Patrones (requisito: mínimo 3)

| Patrón | Dónde está |
| --- | --- |
| **EDA** | Topics de Service Bus `alta-eventos` y `estado-servicio` |
| **SAGA orquestada con compensación** | `src/azure/orquestador/saga.py` |
| **Resiliencia** | Reintento (Durable), circuit breaker (`circuito.py`), DLQ, temporizador |
| Consumidor idempotente | Detección de duplicados del bus + `registrar_clave()` (inserción condicional en Table) + `Idempotency-Key` en facturación |
| CQRS (lectura) | `api_estado` (Function HTTP) separada de la escritura |

## Estructura

| Carpeta | Contenido |
| --- | --- |
| `infra/` | Terraform: raíz con `azure_core`, `aws_mocks` y `aws_portal` (consola de demo + tablero) |
| `policy/` | Políticas OPA/Conftest (etiquetas, región, SKUs, TLS, API key) y sus pruebas |
| `src/azure/orquestador/` | Function App (Durable Functions, modelo Python v2) |
| `src/aws/*` | Lambdas que simulan OSS, inventario, facturación y avisos; `portal/` = consola de demo |
| `tests/unit/` | Pruebas de la saga, estados, adaptadores y circuit breaker (sin nube) |
| `tests/e2e/` | Los 4 escenarios de la demo contra el MVP desplegado |
| `.github/` | `ci`, `codeql`, `_terraform` (reutilizable), `cd`, `destroy` y acciones compuestas |
| `scripts/` | Bootstrap único de estado remoto y OIDC |

## Puesta en marcha

1. **Bootstrap (una vez, en Azure Cloud Shell):** `REPO=<owner>/<repo> RG=rg-prg-arq-multinube ./scripts/bootstrap_azure.sh` (identidad administrada con credenciales federadas; basta con permisos sobre el resource group) y `./scripts/bootstrap_aws.sh`.
2. **Variables del repo** (Settings → Secrets and variables → Variables): `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
   `AZURE_SUBSCRIPTION_ID`, `TFSTATE_RG`, `TFSTATE_ACCOUNT`, `AWS_ROLE_ARN`, `AWS_REGION`, `ALERT_EMAIL`. No hay secretos.
3. **Environment `mvp`** con revisor requerido; protección de `main` (PR + checks `lint-test`, `iac`, `analyze`).
4. Push a `main` → `cd`: plan → aprobación → apply → despliegue de la Function App → e2e.
5. Confirmar la suscripción de SNS que llega al correo de `ALERT_EMAIL`.

## Prender y apagar el MVP

Todo lo que cobra está en Terraform; lo que permite volver a desplegar (bootstrap) se crea una sola vez y **no se borra**.

| Se conserva al apagar (costo ≈ 0) | Lo borra `destroy` y lo recrea `cd` |
|---|---|
| Cuenta de estado `sttfspvh25146` (contenedor `tfstate`) | Service Bus, Function App, Key Vault, Storage, App Insights, presupuesto (Azure) |
| Identidades `id-gh-fiberlink-mvp` (pipeline, OIDC) e `id-fn-fiberlink-mvp` (Function) con sus roles | API Gateway, Lambdas, DynamoDB, SNS, presupuesto, consola de demo y tablero (AWS) |
| Rol AWS `gh-fiberlink-mvp` y proveedor OIDC | |
| Variables del repo y environment `mvp` | |

**Apagar:** Actions → `destroy` → *Run workflow* → `main` → escribir `DESTRUIR` → aprobar `mvp`.

**Prender:** Actions → `cd` → *Run workflow* → `main` → aprobar `mvp` dos veces (apply y deploy-y-e2e). Tarda ~11 min y termina con los 4 escenarios.

- Las URLs cambian en cada encendido (sufijo aleatorio). El run `cd` las publica en su resumen: consola de demo, CloudWatch y Application Insights.
- Los correos de `ALERT_EMAIL` reciben de nuevo la confirmación de SNS (y la verificación del presupuesto de AWS).
- No cancelar un run a mitad de `plan`/`apply`: deja bloqueado el estado. Si pasa: `az storage blob lease break -c tfstate -b fiberlink-mvp.tfstate --account-name sttfspvh25146 --auth-mode key`.
- Antes de exponer, ejecutar un escenario en la consola para calentar las funciones (arranque en frío).

## Escenarios de la demo

Se ejecutan en la **consola de demo** (URL en el resumen del run `cd`) o con `pytest tests/e2e`.

| # | Qué se envía | Resultado esperado |
| --- | --- | --- |
| 1 | Contrato + instalación | `FACTURADO`, 1 cargo en DynamoDB |
| 2 | El mismo contrato dos veces | Se descarta el duplicado; sigue 1 cargo |
| 3 | `modoOss = rechaza` | Saga compensa (libera puerto); `FALLIDO`; 0 cargos |
| 4 | `modoOss = timeout` | Reintentos → circuito abierto → `PENDIENTE_CONFIRMACION` + alerta; 0 cargos |

Local: `pip install -r requirements-dev.txt -r src/azure/orquestador/requirements.txt && pytest tests/unit`.

## Costo estimado por mes (a confirmar con las calculadoras)

| Nube | Servicios | USD/mes |
| --- | --- | --- |
| Azure | Service Bus Standard (cargo base) | ≈ 10 |
| Azure | Functions Flex, Storage (tablas), Key Vault, App Insights | 0 a 3 |
| AWS | API Gateway, Lambda, DynamoDB, SNS, CloudWatch | 0 a 2 |

Presupuestos de USD 20 por nube con alerta al 80 % (Terraform). Al terminar: workflow `destroy` con `DESTRUIR`.

## Brechas declaradas frente a producción

VPN site-to-site IPsec (aquí HTTPS + API key), plan Premium con zonas (aquí Flex Consumption), multirregión,
correlación de red en GCP y una identidad de solo lectura para los planes de PR.
