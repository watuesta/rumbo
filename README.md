# Rumbo

Sabe a dónde vas. App web para registrar peso, pasos y calorías, con gráficas
de evolución. Cada persona tiene su cuenta y solo ve sus propios datos.

Hecha con Django, PostgreSQL, Chart.js y openpyxl (para los reportes en Excel). Se despliega con Docker Compose en un
NAS Synology, gestionado con Portainer, detrás de Nginx Proxy Manager.

## Qué hace

Rumbo está pensada para usarse desde el celular en pocos segundos al día: anotas
el pesaje de la mañana, los pasos y lo que comiste, y la app te muestra cuánto
has avanzado hacia tu meta.

- **Inicio.** Un saludo y tres tarjetas. **Peso**: tu último peso, cuánto
  has bajado desde el inicio y una barra de tu peso inicial a tu meta con el
  porcentaje recorrido y los kilos que faltan. **Hoy**: la misma tarjeta de
  calorías y proteína que ves en el día (lo que te queda del objetivo, la base
  y las activas, y la proteína frente al mínimo y al ideal), más los pasos de
  hoy frente a tu meta diaria. Cada fila muestra a la derecha cuánto llevas en
  porcentaje: de las calorías del objetivo (naranja si te pasaste), de la
  proteína ideal y de la meta de pasos. **Esta semana**: una barra por día de
  lunes a domingo con el porcentaje de sus calorías frente al objetivo de ese
  día (naranja si te pasaste; los días sin comidas y los que no han llegado
  muestran una raya), y debajo lo consumido frente al presupuesto semanal y los
  pasos acumulados frente a tu meta semanal (la meta diaria del perfil por
  siete), cada uno con su porcentaje y una barra.
- **Esta semana.** El presupuesto semanal de calorías suma el objetivo de hoy,
  de los días que faltan y de los días pasados en los que anotaste comidas: un
  día sin anotar no cuenta como margen, y la app lo avisa. La tarjeta dice
  cuánto puedes comer en promedio por día de mañana al domingo: lo que te queda
  de hoy se reserva para hoy (ya se ve en la tarjeta Hoy) y el resto se reparte
  entre los días siguientes; si hoy te pasaste, el exceso sale de esos días. El
  domingo muestra lo que te queda para cerrar la semana. También avisa si el
  promedio por día baja del mínimo seguro. Se reinicia cada lunes.
- **Registrar hoy.** Una sola pantalla por día con peso, pasos, calorías
  activas y medidas del cuerpo, todos opcionales: puedes anotar el peso en la
  mañana y los pasos en la noche. Calorías activas y pasos van arriba, cada uno
  en su tarjeta. El peso y las medidas (cuello, pecho, antebrazo, muslo, bíceps,
  cintura, cadera y pantorrilla, en cm) van juntos en la tarjeta «Medidas y
  peso», con una figura que marca con un anillo dónde se toma cada medida; el
  anillo del campo que estás llenando se pone verde. En el computador la
  tarjeta sale abierta; en el celular se abre sola solo si ese día ya tiene
  peso o medidas. En la misma pantalla agregas comidas: eliges cuál es (desayuno,
  media mañana, almuerzo, media tarde o cena; para hoy se sugiere según la
  hora) y anotas sus calorías, los gramos de proteína (opcional) y una
  descripción corta. Las comidas se ven agrupadas por tipo. Encima, un resumen
  con dos barras: las calorías que te quedan (o las que te pasaste) del
  objetivo del día, con una marca donde termina tu base si ese día sumaste
  calorías activas; y la proteína del día, con una marca en el mínimo, el
  ideal al final y cuánto te falta para la siguiente meta.
  Las calorías y la proteína las escribes tú; la app no las calcula.
  Las comidas registradas antes de que existieran los tipos quedaron
  clasificadas por la hora en que se anotaron, con la misma regla de la
  sugerencia (desayuno antes de las 10, media mañana desde las 10, almuerzo
  desde las 12, media tarde desde las 15 y cena desde las 18). Las que se
  anotaron otro día se clasificaron por orden: la primera de ese día como
  desayuno, la segunda como almuerzo y las demás como cena. Las calorías activas
  (ejercicio, movimiento) se suman al objetivo de ese día. Peso y medidas
  aceptan coma o punto decimal. Si conectaste Apple Salud, las tarjetas de
  pasos y calorías activas dicen **Salud** cuando la cifra llegó del atajo y
  **A mano** cuando la corregiste tú (ver [Sincronizar con Apple
  Salud](#sincronizar-con-apple-salud)).
- **Historial.** Los días registrados, agrupados por semana (de lunes a
  domingo) con el promedio de calorías y de pasos de cada una. Cada día muestra
  sus calorías frente al objetivo con una barra (naranja y con el exceso si te
  pasaste), los pasos, las calorías activas, la proteína (en verde si llegaste
  al mínimo) y, si te pesaste, el peso y cuánto cambió desde el pesaje
  anterior. Desde ahí abres cualquier día para corregirlo o borrarlo, y editas
  o borras comidas.
- **Gráficas.** Peso diario con su promedio móvil de 7 días y la línea de la
  meta; pasos por día frente a la meta diaria; calorías totales por día frente
  al objetivo de cada día; y medidas del cuerpo, una a la vez: eliges cuál ver
  (cintura, cadera, pecho…) entre las que tienen datos, con una nota del cambio
  en centímetros entre la primera y la última medida del rango. Puedes ver los
  últimos 30 días, 90 días o todo el historial.
- **Reportes.** Al final de Gráficas descargas tus datos en Excel o CSV para
  analizarlos: eliges las fechas y qué descargar. *Comidas* trae cada comida con
  su fecha, tipo, descripción, calorías y proteína. *Por día* trae peso y su
  promedio de 7 días, pasos, calorías activas, calorías frente al objetivo,
  proteína frente al mínimo, calorías de cada tipo de comida y medidas. *Por
  semana* y *por mes* resumen promedios de calorías, proteína, peso y pasos y el
  cambio de peso. *Por tipo de comida* muestra cuánto aporta cada comida del día.
  *Todo* es un Excel con una hoja por reporte. El CSV usa punto y coma y coma
  decimal para abrirse bien en Excel en español.
- **Perfil.** Peso inicial, fecha de inicio, peso meta, meta diaria de pasos
  (8.000 por defecto), sexo, fecha de nacimiento y altura. Se pide la primera vez
  que entras y lo puedes cambiar cuando quieras. Con tu último peso, sexo, edad
  y altura, la app calcula tu objetivo diario de calorías: tu mantenimiento
  (Mifflin-St Jeor, con vida sedentaria) menos 500 kcal, sin bajar de 1.200 kcal
  en mujeres ni de 1.500 en hombres. También calcula la proteína mínima del día:
  1,2 g por kilo de tu último peso (lo recomendado en déficit para no perder
  músculo), con 1,6 g por kilo como referencia si entrenas fuerza.
  Desde el perfil también conectas Apple Salud: creas, cambias o revocas el
  token del atajo y ves cuándo fue la última sincronización.

Otros detalles:

- **Privada por cuenta.** No hay registro público: las cuentas se crean desde el
  panel de administración y cada persona ve y edita solo sus propios datos.
- **Hecha para el iPhone.** Botones grandes, teclado numérico en los campos de
  números y opción de agregarla a la pantalla de inicio con su propio ícono.
- **Registrar hoy desde cualquier sección.** Un botón redondo con un **+**,
  abajo a la derecha, abre el registro de hoy. Está en inicio, historial,
  gráficas y perfil; no aparece en las páginas de un día, porque ahí ya estás
  registrando.
- **También en el computador.** En pantallas anchas el menú pasa a una barra
  lateral a la izquierda y las páginas se reparten en columnas.
- **Modo claro y oscuro.** Por defecto sigue la configuración del teléfono o
  del computador, y cambia sola cuando el sistema pasa de claro a oscuro. El
  botón de arriba alterna entre Automático, Claro y Oscuro; si eliges Claro u
  Oscuro, lo recuerda en ese dispositivo hasta que vuelvas a Automático.
- **En español**, con hora de Colombia (America/Bogota), kilos y centímetros.
- **Sesión de 90 días**, para no tener que entrar seguido.

## Sincronizar con Apple Salud

Un atajo del iPhone suma los pasos y las calorías activas del día en Salud y
se los manda a Rumbo, que crea o actualiza ese día. Reemplaza los valores, no
los suma, así que el atajo puede correr muchas veces sin duplicar nada. Lo que
hayas corregido a mano en un día no se sobrescribe; para que Salud vuelva a
llenarlo, borra el número y guarda el día. Si dejas vacíos todos los datos del
día, se borran (las comidas no) y la siguiente sincronización los vuelve a
llenar. Los pasos y calorías activas anotados antes de
esta función quedaron marcados como escritos a mano.

### 1. Crear el token

En **Perfil > Apple Salud**, pulsa **Crear token**. Cópialo en ese momento:
Rumbo guarda solo su huella (SHA-256) y no lo vuelve a mostrar. **Crear token
nuevo** reemplaza al anterior y **Desconectar Apple Salud** lo revoca. Cada
persona tiene su propio token: el atajo es el mismo para las dos cuentas.

### 2. Instalar el atajo

1. Desde el iPhone, abre el atajo compartido y pulsa **Agregar atajo**:
   https://www.icloud.com/shortcuts/941d1da9157747a9a1e5ff349fed2b55
2. Ábrelo para editarlo y, en el bloque **Guardar TUTOKEN como
   rumbo_token**, cambia `TUTOKEN` por el token que creaste en tu perfil.
3. En el bloque **Obtener contenido de URL**, cambia
   `https://rumbo.ejemplo.com/api/salud/` por la **Dirección para el atajo**
   que muestra tu perfil.
4. Haz que corra solo cada vez que abras WhatsApp. Si el atajo trae la
   automatización **Al abrir WhatsApp** desactivada, actívala. Si no aparece,
   créala: **Atajos > Automatización > App**, elige WhatsApp, *Se abre*,
   *Ejecutar inmediatamente* y este atajo. Se eligió WhatsApp porque casi todo
   el mundo lo abre muchas veces al día; una hora fija falla a veces si el
   iPhone está bloqueado.

El enlace no lleva ningún token ni la dirección real de Rumbo. Si compartes
tu propia copia del atajo, quita antes tu token: con él, el atajo escribe en
tus días.

### 3. Qué hace el atajo

Por si quieres revisarlo o armarlo desde cero:

1. **Buscar muestras de Salud**: tipo *Pasos*, fecha de inicio *es hoy*,
   unidad *conteo* y **Agrupar por: Día**.
2. **Calcular estadísticas**: *Suma* de las muestras.
3. **Buscar muestras de Salud**: tipo *Energía de actividad*, fecha de inicio
   *es hoy* y unidad **kcal**.
4. **Calcular estadísticas**: *Suma*.
5. **Formatear fecha**: fecha actual, formato personalizado `yyyy-MM-dd`.
6. **Obtener contenido de URL**:
   - URL: la **Dirección para el atajo** que muestra el perfil
     (`https://rumbo.ejemplo.com/api/salud/`).
   - Método: `POST`.
   - Encabezado `Authorization` con el valor `Bearer <tu token>`.
   - Cuerpo de la solicitud: *JSON* con `fecha` (texto), `pasos` y
     `kcal_activas` (de tipo *Número*).

Rumbo acepta decimales con punto o coma y los redondea; rechaza negativos,
fechas futuras y cifras fuera de rango (más de 200.000 pasos o 5.000 kcal).
Si un valor llega vacío (por ejemplo, un día sin energía activa), ese campo no
se toca. La respuesta es un JSON con lo que quedó guardado y, en `respetados`,
los campos que no cambió por estar corregidos a mano; si algo falla, trae
`error` con el motivo.

**Las calorías activas llegan exactas; los pasos, aproximados.** El iPhone y
el Apple Watch guardan cada uno sus pasos y la app Salud quita lo que se
solapa. El atajo no puede hacer exactamente lo mismo: sin agrupar salen de
más, filtrando solo el reloj se pierden los pasos dados sin él, y agrupando
por día (la opción del atajo) quedan cerca pero no siempre iguales. Si un día
quieres la cifra exacta, corrígela a mano y la sincronización ya no la toca.

El atajo siempre manda el día de hoy: lo que camines después de la última vez
que abras WhatsApp antes de medianoche no llega a ese día. Si te importa,
abre WhatsApp antes de dormir o corrige la cifra a mano.

La sincronización es opcional: sin token, pasos y calorías activas se
escriben a mano en el día, como siempre.

Las calorías activas que llegan de Salud se suman al objetivo del día igual
que las que escribes a mano.

## Despliegue en Portainer

En esta guía, `rumbo.ejemplo.com` representa tu dominio y `192.168.1.10` la IP
de tu NAS en la red local. Cámbialos por los tuyos.

### 1. Crear el stack desde el repositorio

1. En Portainer, entra a **Stacks > Add stack**.
2. Ponle de nombre `rumbo` y elige **Repository**.
3. Antes de desplegar, crea la carpeta de los respaldos: en DSM, ve a
   **Panel de control > Carpeta compartida**, crea una carpeta compartida
   `backups` y, dentro, una subcarpeta `rumbo`.
4. Completa:
   - **Repository URL:** `https://github.com/watuesta/rumbo`
   - **Repository reference:** `refs/heads/main`
   - **Compose path:** `docker-compose.yml`
5. En **Environment variables**, agrega las variables de `.env.example` con sus
   valores reales:

   | Variable | Valor |
   |---|---|
   | `SECRET_KEY` | Una clave larga y aleatoria. Genérala con `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` |
   | `DEBUG` | `False` |
   | `ALLOWED_HOSTS` | `rumbo.ejemplo.com` |
   | `CSRF_TRUSTED_ORIGINS` | `https://rumbo.ejemplo.com` |
   | `POSTGRES_DB` | `rumbo` |
   | `POSTGRES_USER` | `rumbo` |
   | `POSTGRES_PASSWORD` | Una contraseña larga y aleatoria |
   | `BACKUP_DIR` | `/volume1/backups/rumbo` (la carpeta del paso 3) |
   | `BACKUP_RETENCION_DIAS` | `30`, opcional |

6. Pulsa **Deploy the stack**. Portainer descarga el repo, construye la imagen
   desde el `Dockerfile` y levanta tres contenedores:
   - `web`: la app, publicada en el puerto **8130** del NAS.
   - `db`: PostgreSQL, sin puerto publicado. Sus datos quedan en el volumen
     `rumbo_pgdata` (Portainer lo muestra como `rumbo_rumbo_pgdata`).
   - `backup`: respalda la base de datos todos los días en `BACKUP_DIR`. Ver
     [Respaldos](#respaldos).

Al arrancar, `web` aplica las migraciones y recopila los archivos estáticos por
su cuenta.

> Guarda `SECRET_KEY` y `POSTGRES_PASSWORD` en tu gestor de contraseñas. Si
> cambias `POSTGRES_PASSWORD` después del primer despliegue, Postgres no la
> toma: la contraseña queda fijada al crear el volumen.

### 2. Publicar el dominio en Nginx Proxy Manager

1. Crea un **Proxy Host** para `rumbo.ejemplo.com`.
2. Destino: esquema `http`, IP `192.168.1.10`, puerto `8130`.
3. En la pestaña **SSL**, pide un certificado de Let's Encrypt y activa
   **Force SSL**.

El atajo de Apple Salud manda el token en el encabezado `Authorization`;
Nginx Proxy Manager lo deja pasar sin configurar nada más.

Entra siempre por `https://rumbo.ejemplo.com`. Con `DEBUG=False` las cookies
solo viajan por HTTPS, así que el login no funciona si entras directo a
`http://192.168.1.10:8130`.

### 3. Crear el superusuario

1. En Portainer, ve a **Containers** y abre el contenedor `web` del stack
   `rumbo` (se llama algo como `rumbo-web-1`).
2. Pulsa **Console**, deja el comando en `/bin/bash`, escribe `rumbo` en
   **User** y pulsa **Connect**.
3. Ejecuta:

   ```sh
   python manage.py createsuperuser
   ```

4. Escribe el usuario, el correo (opcional) y la contraseña.

### 4. Crear la cuenta del segundo usuario

1. Entra a `https://rumbo.ejemplo.com/admin/` con el superusuario.
2. En **Usuarios**, pulsa **Agregar usuario**.
3. Escribe el nombre de usuario y la contraseña, y guarda.
4. No marques "Es staff" ni "Es superusuario": la cuenta solo necesita usar la
   app.
5. Comparte el usuario y la contraseña con la otra persona. La primera vez que
   entre, Rumbo le pide su peso inicial, su meta y su meta de pasos.

No hay registro público: todas las cuentas se crean desde el panel de
administración.

## Actualizar tras un cambio en el repo

1. Haz push del cambio a `main` en GitHub.
2. Si el cambio toca modelos o migraciones, haz antes un respaldo: en
   Portainer, reinicia el contenedor `rumbo-backup-1` y revisa en sus logs que
   diga `Respaldo creado`.
3. En Portainer, abre **Stacks > rumbo**.
4. Pulsa **Pull and redeploy** y confirma. Activa **Re-pull image and
   redeploy** solo si cambió la imagen de Postgres; para cambios de la app no
   hace falta.
5. Portainer descarga el código nuevo, reconstruye `web` y lo reinicia. Las
   migraciones nuevas se aplican solas al arrancar.

Los datos de Postgres viven en el volumen `rumbo_pgdata` y se conservan entre
despliegues, reinicios y aunque el contenedor `db` se recree. No borres ese
volumen.

## Respaldos

El contenedor `backup` ejecuta `pg_dump` al arrancar y luego cada 24 horas.
Arranca después de que `web` aparece como *healthy*, es decir, con las
migraciones ya aplicadas; si `web` no llega a ese estado, `backup` tampoco
arranca. Guarda archivos como `rumbo-2026-11-14_0300.dump` en `BACKUP_DIR` y
borra los que tengan más de `BACKUP_RETENCION_DIAS` días (30 por defecto).

- **Revisar que funciona:** en Portainer, abre los logs de `rumbo-backup-1`.
  Cada respaldo deja una línea `Respaldo creado: ...` o
  `ERROR: no se pudo crear el respaldo`.
- **Respaldo inmediato:** reinicia `rumbo-backup-1`. Hazlo antes de desplegar
  cambios que toquen la base de datos.
- **Copia fuera del NAS:** configura Hyper Backup para copiar la carpeta
  compartida `backups` a un disco USB, otro NAS o la nube. Si el NAS falla, los
  respaldos guardados solo en él se pierden con los datos.

Los respaldos contienen los datos personales de cada cuenta. No los subas al
repositorio ni los compartas.

### Restaurar un respaldo

Restaurar **reemplaza** todos los datos actuales por los del archivo.

1. En Portainer, detén el contenedor `rumbo-web-1` para que nadie escriba
   mientras tanto.
2. Abre la **Console** de `rumbo-backup-1` con `/bin/sh` y pulsa **Connect**.
3. Lista los respaldos y elige uno:

   ```sh
   ls -l /respaldos
   ```

4. Restáuralo, cambiando el nombre del archivo:

   ```sh
   pg_restore --clean --if-exists --no-owner -d "$PGDATABASE" /respaldos/rumbo-2026-11-14_0300.dump
   ```

5. Vuelve a iniciar `rumbo-web-1` y revisa la app.

Prueba una restauración al menos una vez: un respaldo que nunca se restauró no
está garantizado.

## Desarrollo local

Requiere Python 3.13 o superior. Sin `POSTGRES_DB` definida, la app usa SQLite.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export DEBUG=True
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py runserver
```

Tests:

```sh
DEBUG=True .venv/bin/python manage.py test
```

## Créditos

- [Chart.js](https://www.chartjs.org/) 4.4.7, licencia MIT, en `static/vendor/`.
- [openpyxl](https://openpyxl.readthedocs.io/) 3.1.5, licencia MIT, para los
  reportes en Excel.
- [Bricolage Grotesque](https://github.com/ateliertriay/bricolage), licencia
  SIL Open Font License, en `static/fonts/`.
