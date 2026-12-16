# Margen · Presupuestos personales

Aplicación privada en español para administrar ahorros durante una búsqueda de empleo, un viaje u otro período. Interfaz azul adaptable a móvil, Flask, SQLite y Chart.js incluido localmente.

Cada persona ingresa con sus propias credenciales y accede únicamente a sus presupuestos. El plan de búsqueda de empleo propone dos meses calendario; ahorros, nombre, pagos previstos y fechas son editables. No incluye importes ficticios ni movimientos de ejemplo.

## Funciones

- Selección de presupuestos independientes, incluidos anteriores y archivados.
- Creación en tres pasos: propósito, dinero/fechas y revisión explícita.
- Reserva opcional de pagos conocidos durante la creación; quedan como gastos editables.
- Registro, edición y eliminación confirmada de gastos, con búsqueda, filtros y orden.
- Disponible, gastos, porcentaje utilizado y recomendación por día calculados por el servidor en pesos enteros COP.
- Fechas comprobadas en la zona horaria del plan. Los gastos deben quedar dentro del período; el fin del período muestra un aviso. La interfaz se actualiza al cambiar de día y al recuperar el foco.
- Resumen por categoría y día, con datos de gráfico accesibles también como texto.
- Estados activo, completado y archivado. Los dos últimos son de solo lectura y se pueden reactivar.
- Cuentas con contraseñas hasheadas, sesiones privadas, CSRF y límite de intentos de ingreso. Registro público deshabilitado.
- Migración respaldada del viaje anterior sin pérdida de registros, categorías, fechas o credenciales.

El disponible descuenta **todos los gastos guardados**, incluidos pagos futuros. Un pago se cuenta una sola vez. La recomendación no incluye pagos que todavía no se hayan registrado. Cambiar el filtro del historial no cambia el saldo del presupuesto.

## Arranque local

Python 3.12 o posterior. En PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(48))"
$env:COOKIE_SECURE = "false"
$env:ADMIN_USERNAME = "admin"
$env:ADMIN_DISPLAY_NAME = "Mi cuenta"
$env:ADMIN_PASSWORD = Read-Host "Contraseña inicial, mínimo 12 caracteres"
$env:DATABASE_PATH = "$PWD\travel_budget.sqlite3"
python -m flask --app wsgi run
```

Abre http://127.0.0.1:5000. Una base nueva crea únicamente la primera cuenta; el usuario crea sus presupuestos con sus propios importes. Una base del viaje original se respalda y migra automáticamente a la versión 1.

Para crear otra cuenta:

```powershell
python -m flask --app wsgi create-user --username otra.persona --name "Nombre visible"
```

El comando solicita la contraseña y su confirmación. Para recuperarla, usa `python -m flask --app wsgi reset-password --username otra.persona`. No hay contraseñas predefinidas de producción.

## GitHub y VPS

Repositorio: https://github.com/juanbetancurm/-budget-tracker.git

Sigue la [guía de actualización y recuperación](docs/deployment.md) para respaldar la base, traer el código, migrar, crear cuentas y verificar la aplicación. Mantén el proyecto Docker `fastbudgetapp` y su volumen existente aunque cambie el repositorio. No necesitas cambiar Nginx, DNS ni certificados para actualizar el servicio actual.

Primera instalación en Docker: copia `.env.example` como `.env`, genera `SECRET_KEY`, define una contraseña inicial privada y comprueba que la red externa `web` exista. Luego `docker compose build app` y `docker compose up -d app`. La configuración actual supone un proxy HTTPS; no publica un puerto en el host.

En instalaciones migradas, la cuenta inicial es `admin` y conserva la contraseña anterior. Puedes usar `ADMIN_USERNAME` y `ADMIN_DISPLAY_NAME` al migrar para personalizar esa primera cuenta. Estas variables y `ADMIN_PASSWORD` solo aprovisionan la primera cuenta, no modifican usuarios existentes.

## Pruebas

```powershell
python -m unittest discover -s tests -v
node --check app/static/js/app.js
```

Las pruebas cubren autenticación, CSRF, credenciales independientes, aislamiento por usuario y presupuesto, fechas, estados de solo lectura, cálculos, pagos futuros, categorías, persistencia, respaldo/restauración y migración repetible con conciliación de totales.

## Copias e importación

```bash
docker compose exec -T app python scripts/backup_db.py
```

El respaldo usa la API online de SQLite y verifica integridad. Conserva también copias fuera de la VPS. Para recuperar datos detén el servicio y sigue la guía; nunca uses `docker compose down -v`.

La importación opcional del Excel de viaje requiere ahora un presupuesto de destino explícito:

```bash
docker compose exec -T app python scripts/import_excel.py /tmp/presupuesto.xlsm --budget-id 1
```

Solo se importan filas válidas dentro del período de un presupuesto activo; las categorías y la deduplicación se limitan a ese presupuesto. No se ejecutan macros ni fórmulas.

Consulta las [decisiones del producto](docs/decisions.md) y el [plan original](docs/general-budget-product-plan.html).
