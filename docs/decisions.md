# Decisiones del presupuesto personal

La aplicación sigue el [plan de producto](general-budget-product-plan.html), con estas decisiones confirmadas para esta entrega:

- Interfaz en español, paleta azul, sin registrar género ni asumir el nombre de la persona.
- Cada usuario tiene sus propias credenciales y varios presupuestos privados. Viaje y búsqueda de empleo son presupuestos separados. El acceso se verifica en el servidor para cada operación.
- Flask, SQLite, Jinja, JavaScript y Chart.js local. Se conservan el volumen Docker, el alias de red y el proxy actuales.
- Primera moneda: COP, en pesos enteros entre 1 y 999.999.999.999. La interfaz lo indica; no convierte monedas ni inventa ahorros iniciales.
- El plan de búsqueda de empleo propone dos meses calendario, desde hoy en la zona horaria del usuario hasta el día anterior al aniversario de dos meses. Se ajustan los días que no existen en el mes final. Las fechas se revisan y se pueden cambiar antes y después de crear.
- El servidor calcula las fechas y los saldos. Antes del inicio usa todos los días del período; durante el período incluye hoy; al terminar muestra cero días y un aviso. El navegador vuelve a verificar al recuperar el foco y al cambiar de fecha.
- Los gastos nuevos y editados deben estar dentro del período. No se puede acortar un presupuesto dejando gastos guardados fuera. Los registros históricos migrados se conservan exactamente, incluso si antes permitían fechas fuera del viaje.
- Los gastos futuros son reservas explícitas: se descuentan una sola vez desde que se guardan. La creación permite añadir pagos conocidos de vivienda, servicios, comida y transporte con importe y fecha. No hay repetición automática. Se pueden editar o eliminar desde movimientos.
- Disponible = ahorros iniciales − todos los gastos guardados, incluidos los futuros. Recomendación diaria = máximo(disponible, 0) dividido entre días restantes, redondeado hacia abajo a pesos enteros. Los pagos todavía no registrados no forman parte de la recomendación.
- Estados: activo, completado y archivado. Completados y archivados son de solo lectura y se pueden reactivar desde configuración. El fin del período avisa, pero no cambia automáticamente el estado ni borra datos. Un presupuesto con gastos nunca se elimina; uno vacío se puede eliminar por API.
- El registro público está deshabilitado. El administrador crea cuentas y restablece contraseñas mediante comandos interactivos en el servidor. No se incluyen contraseñas en el repositorio.
- La migración automática crea una copia consistente verificada con SQLite, conserva las tablas originales, verifica cantidades y totales y marca la versión dentro de una transacción. Reintentar no duplica datos.

No se incluyen sincronización bancaria, ingresos, tasas de cambio, intereses, metas de ahorro crecientes ni pagos recurrentes automáticos. La entrega se centra en administrar el dinero que ya tiene cada persona.
