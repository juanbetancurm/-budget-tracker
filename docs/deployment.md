# Actualización desde GitHub a la VPS

Repositorio: https://github.com/juanbetancurm/-budget-tracker.git

Estos pasos actualizan **el servicio existente**. Conserva la carpeta y el `.env` del servidor. `compose.yaml` mantiene `name: fastbudgetapp`, el volumen `fastbudgetapp_travel-budget-data`, la red `web` y el alias `viaje-budget`; cambiar el nombre del repositorio no debe crear otro volumen vacío.

## 1. Antes de actualizar

Desde la carpeta actual de la app en la VPS (la instalación anterior usaba `/home/olav/fastBudgetApp`):

```bash
cd /home/olav/fastBudgetApp
git status --short
git rev-parse HEAD
docker compose exec -T app python -m scripts.backup_db /data/backups/antes-de-margen.sqlite3
docker compose exec -T app python -c "import sqlite3; d=sqlite3.connect('/data/backups/antes-de-margen.sqlite3'); print(d.execute('PRAGMA integrity_check').fetchone()[0]); print(d.execute('SELECT COUNT(*),COALESCE(SUM(amount),0) FROM expenses').fetchone()); d.close()"
```

Anota el commit anterior y el resultado del conteo y suma. Copia el respaldo también fuera de la VPS. Si hay modificaciones locales, revísalas antes de traer cambios.

## 2. Traer el código y reconstruir

```bash
git remote set-url origin https://github.com/juanbetancurm/-budget-tracker.git
git fetch origin
git pull --ff-only origin main
docker compose build app
docker compose stop app
docker compose run --rm --no-deps app python scripts/migrate_general_budgets.py
docker compose up -d app
docker compose logs --tail=100 app
docker compose exec -T app python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
```

El `pull --ff-only` requiere que la VPS provenga del historial original de esta app. Si Git informa historiales divergentes, detente y revisa ambos historiales; no uses reset ni un push forzado para resolverlo.

El comando de migración utiliza el `.env` y la ruta persistente del contenedor. Crea un respaldo adicional `before-general-*.sqlite3` antes de migrar. No hay que cambiar Nginx, DNS, certificados o red para actualizar esta instalación. Nunca ejecutes `docker compose down -v`.

## 3. Credenciales por usuario

El usuario del viaje existente será **admin**, con la misma contraseña anterior. Si configuras `ADMIN_USERNAME` antes de migrar, ese será el usuario inicial en su lugar. `ADMIN_DISPLAY_NAME` define su nombre visible. Estas variables se usan solo al crear o migrar la primera cuenta; cambiarlas después no cambia su contraseña.

Crea una cuenta distinta para el hombre que usará el presupuesto de dos meses:

```bash
docker compose exec app flask --app wsgi create-user --username nuevo.usuario --name 'Nombre de la persona'
```

El comando solicita y confirma una contraseña de al menos 12 caracteres, sin mostrarla. Cada usuario empieza sin presupuestos y no puede consultar los de otra cuenta. Comunica las credenciales por tu canal privado habitual. Al entrar, crea el presupuesto de búsqueda de empleo con los ahorros y las fechas reales.

Para restablecer una contraseña:

```bash
docker compose exec app flask --app wsgi reset-password --username nuevo.usuario
```

El administrador debe tener acceso confiable a la VPS; no existe registro público ni recuperación por correo.

## 4. Verificar la actualización

```bash
docker compose exec -T app python -c "import sqlite3; d=sqlite3.connect('/data/travel_budget.sqlite3'); print('schema', d.execute('PRAGMA user_version').fetchone()[0]); print('integrity', d.execute('PRAGMA integrity_check').fetchone()[0]); print('legacy', d.execute('SELECT COUNT(*),COALESCE(SUM(amount),0) FROM legacy_expenses').fetchone()); print('migrated travel', d.execute('SELECT COUNT(*),COALESCE(SUM(amount),0) FROM expenses WHERE budget_id=1').fetchone()); d.close()"
```

El esquema debe ser 1, la integridad `ok` y los totales del viaje deben coincidir con el respaldo. La consulta `legacy_expenses` aplica a una instalación migrada, no a una base creada nueva.

Verifica también desde el navegador:

1. Acceder como admin y abrir «Ver anteriores y archivados» para consultar el viaje.
2. Ingresar con la nueva cuenta: no debe ver el viaje de admin.
3. Crear el plan, reservar pagos, guardar/editar/eliminar un gasto y comprobar el disponible.
4. Cambiar de presupuesto y confirmar que categorías, saldos y movimientos cambian juntos.
5. Reiniciar `docker compose restart app` y verificar que persisten usuarios y movimientos.

## Recuperación

No borres las copias ni las tablas `legacy_*` hasta terminar las verificaciones. Antes de restaurar, conserva también un respaldo de la base migrada si hay movimientos nuevos.

Para volver al estado anterior, usa el hash de commit que anotaste:

```bash
docker compose stop app
docker compose run --rm --no-deps app python scripts/restore_db.py /data/backups/antes-de-margen.sqlite3
git switch --detach COMMIT_ANTERIOR
docker compose build app
docker compose up -d app
```

La restauración devuelve la base completa al momento del respaldo; los movimientos posteriores no estarán en esa copia. Ensaya primero en un entorno separado cuando cambies datos reales. Para volver a la versión nueva después, usa `git switch main` y repite la actualización.
