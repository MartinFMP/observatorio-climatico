# Observatorio Climático

## Asistente del dashboard

El botón «MM-Bot» abre un chat sobre los datos y la metodología
del dashboard. El HTML incorpora la interfaz; las llamadas a OpenAI pasan por
un servicio Python separado. La clave nunca se incluye en el HTML ni en el repositorio.
El avatar es un joven con lentes, sin ojos visibles. MM-Bot consulta todos los
indicadores y zonas del index, incluso al combinar variables en una pregunta;
los filtros solo sirven para interpretar expresiones como «esta zona».

Para usarlo en esta computadora, abrir PowerShell en esta carpeta y ejecutar
(no requiere habilitar scripts PowerShell):

```powershell
python .\iniciar_chatbot.py
```

También existe `iniciar_chatbot.ps1` para equipos que permiten scripts PowerShell.
El inicio Python solicita la API key en una ventana con campo oculto y botón
«Pegar», sin depender del teclado de PowerShell. La conserva solo en memoria
y permite «Recordar en este equipo»: al marcarlo, se guarda con el Administrador
de credenciales de Windows, bajo `MM-Bot:OpenAI`, para el mismo usuario y equipo.
El siguiente inicio la recupera sin pedirla otra vez. Para quitarla, abrir el
Administrador de credenciales de Windows y eliminar esa credencial genérica.
La clave no se escribe en Python, HTML, GitHub ni archivos del proyecto.
El servicio usa la clave en memoria
y sirve el dashboard en `http://127.0.0.1:8765/`, sin abrir pestañas.
Si se usa el servicio local, navegar a esa dirección en la misma pestaña
del dashboard. MM-Bot permanece integrado como panel del index; no tiene
una página separada. Mantener la ventana del servicio abierta durante el uso;
Ctrl+C detiene el servicio. Si la clave ya está en la variable de entorno
`OPENAI_API_KEY`, no vuelve a solicitarla. No escribir la clave en un comando,
un archivo del proyecto, el navegador ni una conversación.

Alternativamente, con la variable ya configurada: `python -m Chatbot`.
El servicio utiliza la biblioteca estándar de Python; no requiere instalar
paquetes adicionales. El modelo inicial es `gpt-6.2-sol`, configurable mediante
`OPENAI_MODEL`. Las consultas reales consumen créditos de la cuenta de API.

Abrir directamente el HTML conserva todos los gráficos y descargas; para
conversar se necesita el servicio. Sin API key, el panel informa que falta la
configuración y no simula respuestas. El servidor lee el `window.DATA` de
`index.html`: las siguientes actualizaciones del archivo también actualizan
la información disponible para el chat, conservando las fechas de cada fuente.
Las imágenes de NOAA se identifican con sus fechas; el asistente no extrae
valores numéricos de sus colores.

GitHub Pages sirve archivos estáticos y no ejecuta este servidor Python. Para
el chat en la web pública o en el entorno interno se necesita alojar un servicio
con HTTPS, autenticación, controles de consumo y acceso a la misma versión de
los datos. El servidor incluido escucha solo en localhost. No basta con subir
`index.html` para activar la conexión pública. Tras disponer de ese servicio,
su URL completa, terminada en `/api/chat`, se configura al generar el HTML con
`DASHBOARD_CHAT_ENDPOINT`; en GitHub Actions se usa una variable del repositorio
del mismo nombre. Esta URL no es una clave. Un servicio en otro dominio debe
autorizar expresamente el origen del dashboard mediante CORS; nunca `*` con
credenciales. La clave permanece en el gestor de secretos del servidor.

El chat recibe únicamente la pregunta, el historial corto de esa conversación
y los filtros. El servidor construye el contexto desde los datos propios;
no acepta cifras aportadas por el navegador como si fueran oficiales. Las
respuestas se muestran como texto, con límites de tamaño y consultas; los
mensajes no se guardan en archivos del proyecto. Al recargar se inicia una
conversación nueva. Esta función no añade control de acceso al dashboard.

Pruebas sin consumo de API: `python -m unittest discover -s tests -p "test_chat*.py"`.
Las pruebas de navegador usan Playwright y Microsoft Edge instalados localmente.

El dashboard muestra **Monitoreo El Niño 26-27** y la fecha de generación del
HTML debajo del encabezado. Esa fecha indica cuándo se actualizó la página;
la última fecha de lluvia disponible permanece en el pie de página.

La comparación histórica incluye el checkbox **2016-2017** (temporada julio de
2016–junio de 2017; ATSM enero de 2016–septiembre de 2017). Está desmarcado
inicialmente, igual que 2023/24. El promedio de referencia continúa siendo
1981–2025 y la comparación conserva las mismas estaciones por mes.

Cada gráfico tiene un botón **Descarga**, junto al título. El `.xlsx` incluye una tabla
con los valores de las líneas visibles y un gráfico nativo editable de Excel,
vinculado a esas celdas, con colores, marcadores, estilos de línea y leyenda
inferior. Los faltantes quedan vacíos. Una hoja adicional identifica fuente,
fecha e indicador. El HTML local incorpora JSZip y el exportador para funcionar
sin conexión. En GitHub Pages se descargan cuando se solicita el primer Excel.

### Consultas sobre todos los registros publicados

MM-Bot consulta los datos numericos y la metodologia publicados del observatorio,
aunque la pantalla muestre otro indicador. El generador incorpora tambien
`rain_daily_observations`: todas las observaciones diarias SENAMHI disponibles,
con estacion, fecha, cantidad y calidad. El bloque completo se conserva en
`chat-data.json`, que lee Render. Cuando `DASHBOARD_CHAT_ENDPOINT` esta configurado,
el HTML publico omite esos registros exclusivos del chat para evitar retrasar
la inicializacion de filtros y graficos. El HTML local conserva el bloque para
el servidor local. Ambas salidas comparten la misma fecha de generacion; las
formulas y los datos utilizados por los graficos se mantienen.

En GitHub Pages, la primera vista carga los datos de lluvia y la edicion Basic
de Plotly 3.5.0, que incluye los graficos de dispersion usados por el dashboard.
Los datos de Subsuperficial, ATSM Global y Caudales se descargan al abrir esas
vistas. Excel se carga al pedir la primera descarga. Los recursos se publican
en dashboard-assets junto al HTML, con nombres que permiten reutilizar la cache
cuando el contenido coincide. El HTML local mantiene su funcionamiento sin red.

El servidor selecciona fechas, zonas y estaciones segun la pregunta antes de
preparar el contexto. Puede comparar dias, recuperar el ultimo dia de cada zona,
resolver seguimientos y calcular sumas observadas con su cobertura. Distingue
precipitacion observada en mm, medias de estaciones y anomalias de los graficos
en mm/dia. No suma estaciones para llamarlo total de una ciudad ni convierte
trazas o faltantes en cero. Los acumulados completos se distinguen de las sumas
parciales de dias observados. Las consultas extensas conservan resumenes y extremos,
y explicitan cuando el detalle diario requiere acotar la consulta.

Las explicaciones climaticas generales se distinguen de las mediciones del
observatorio. El bot no consulta datos meteorologicos en vivo ni estima cifras
leyendo colores de mapas. La informacion no publicada sigue identificandose
como no disponible; no se inventa para completar una respuesta.

Verificacion de esta mejora (28/12/2026): la suite completa del chat ejecuto
117 pruebas, con 116 aprobadas y una prueba opcional de credenciales nativas
omitida; cobertura conjunta 94 %. Despues de ampliar expresiones de fechas y
refactorizar los selectores, pasaron 21 pruebas de consultas, 24 regresiones de
contexto y 9 del exportador. La exportacion real se mantuvo identica byte por byte
tras el refactor. Las cuatro pruebas del paquete completo tambien pasaron,
incluida la reconstruccion en carpeta limpia y el arranque de la API. El limite
de esa reconstruccion en frio se amplio de 60 a 120 segundos para la base completa.

Evidencia TDD: los modulos nuevos fallaron inicialmente por ausencia de
implementacion; la prueba del generador detecto que faltaban las observaciones
diarias en el HTML. Las regresiones de fechas/seguimientos reprodujeron sus
casos antes de corregirlos. Piura 27/12/2026 se verifico ademas directamente contra
el CSV: media 11,80 mm, seis cantidades numericas y 22 estaciones en el inventario.
El JSON publico local mide 6,36 MB, por debajo del limite de lectura de Render.
Las pruebas no consultaron OpenAI ni alteraron los archivos de observaciones.

## Publicación y actualización automática en GitHub

El workflow `.github/workflows/actualizar-dashboard.yml` consulta NOAA y SENAMHI,
valida los indicadores, genera `_site/index.html` y publica ese archivo en GitHub
Pages. Se ejecuta diariamente a las **08:17 de Nueva York**, al subir cambios a
`main` y manualmente desde Actions. No necesita que la computadora local esté
encendida. La caché de respuestas SENAMHI se reutiliza entre corridas; el mes
abierto y el último cerrado se vuelven a consultar. El mes abierto se proyecta
con los días numéricos disponibles por estación, desde el primer día reportado.

Preparar los archivos para subir: `python preparar_github.py`. Extraer
`publicacion_github.zip` y subir **su contenido**, conservando las carpetas, a
la raíz de `MartinFMP/observatorio-climatico` en `main`. Incluye código, logo,
referencias JSON PISCO/ATSM y observaciones SENAMHI iniciales. No incluye
NetCDF, logs, respuestas crudas ni la carpeta Windows portable.

Después de subir los archivos:

1. En **Settings → Pages → Build and deployment → Source**, elegir **GitHub Actions**.
2. Confirmar que existe `.github/workflows/actualizar-dashboard.yml` en el repositorio.
3. En **Actions → Actualizar Observatorio Climatico → Run workflow**, elegir `main` y ejecutar.
4. Esperar que los trabajos `build` y `deploy` terminen en verde; abrir la página publicada.

La web se publica directamente desde el resultado de cada corrida. El
`index.html` del repositorio no recibe commits diarios: no hace falta seguir
subiéndolo a mano. El dominio se administra en Settings → Pages y se conserva
al cambiar la fuente de publicación. Si una consulta global o la generación
falla, no se ejecuta `deploy` y permanece la última página publicada. Fallos
individuales de estaciones quedan registrados en `ultima_consulta.json`; se
conservan observaciones anteriores y la fecha visible sigue siendo la de los
datos disponibles. La primera corrida puede tardar más porque aún no existe
la caché de GitHub.

GitHub puede demorar una corrida programada y desactiva las programaciones de
repositorios públicos tras 60 días sin actividad. Revisar Actions y reactivar
el workflow si ocurre. Referencias: [publicación con Actions](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
y [corridas programadas](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

La automatización queda activa cuando estos archivos están en GitHub y se
selecciona la fuente GitHub Actions; crear el ZIP local no la activa. La carpeta
`Dashboard_portable` se actualizará al finalizar el proyecto.

Abrir `Dashboard.html` para visualizar el dashboard. Ese HTML contiene los datos, el logo y Plotly: puede moverse por sí solo y abrirse sin internet.

Los gráficos de ATSM, nivel TSM y Subsuperficial tienen un ancho máximo de
780 px y quedan centrados; en pantallas más pequeñas se adaptan al ancho
disponible. ATSM usa una columna hasta 1100 px. Subsuperficial mantiene gráfico
y tabla en la columna izquierda, con animación y mapa en la derecha; hasta
900 px estas columnas se apilan. Las leyendas oceánicas ajustan sus filas para evitar rótulos cortados
en celulares de 320 px. El botón móvil muestra «Filtros» debajo del icono para
descubrir el cambio de indicador, zona y variables sin abrir el panel de forma
automática. Conserva el mismo espacio en la cabecera y un área táctil de 44 px,
igual que el botón para cerrar filtros.

### Fallos temporales al consultar SENAMHI

En GitHub Actions la consulta de lluvias usa `--keep-cache-on-error`. Si el
inventario de estaciones falla por un timeout o error transitorio de red, el
proceso solo continua cuando el CSV, el inventario y las series guardadas son
validos y consistentes. No realiza nuevas consultas mensuales ni cambia los
archivos de observaciones; avisa del ultimo dia realmente observado. El dashboard
y MM-Bot conservan ese corte de lluvias, aunque se publique una pagina nueva.
Actions conserva tambien los archivos procesados para reutilizar el ultimo corte validado entre corridas. Sin esa opcion el comando mantiene el fallo estricto. Los errores de datos,
configuracion o archivos locales no se ocultan con esta reserva.

Pruebas de esta correccion: 19 aprobadas, cobertura del modulo 93 %. Una prueba con la cache real y timeout simulado confirmo corte 27/12/2026 y archivos procesados sin modificaciones. Revision final sin bloqueos HIGH.

## Desplegar MM-Bot en Render

El dashboard permanece en GitHub Pages; Render aloja únicamente la API del chat.
El código preparado se ejecuta desde la raíz del repositorio, donde está `Chatbot/`.
No necesita Gunicorn ni paquetes adicionales para el servidor.

1. Si no se ha confirmado que GitHub contiene el generador y sus datos, preparar
   el paquete completo con `python preparar_github.py`: `publicacion_github.zip`.
   Contiene miles de archivos; usar **GitHub Desktop** para copiarlos sobre el
   clon local, revisar cambios, hacer commit y push. Para un repositorio que
   ya contiene todo el generador, `python preparar_github.py --render-update`
   crea la actualizacion acotada `artifacts/render-github-update.zip` (14 archivos).
   Esa actualizacion se puede subir por la web respetando sus carpetas.
2. Extraer y subir **el contenido** del ZIP a la raíz de
   `MartinFMP/observatorio-climatico`, rama `main`, conservando las rutas. Combinar
   con los archivos existentes y conservar los videos y `assets/video/`.
   No subir el ZIP como único archivo: Render necesita ver `Chatbot/render.py`.
   Verificar expresamente `.github/workflows/actualizar-dashboard.yml` porque
   algunas herramientas ocultan `.github`. No subir claves, `.env`, credenciales
   de Windows ni carpetas privadas.
3. En Render, crear **Web Service**, repositorio anterior, `main`, **Python 3**,
   **Root Directory vacío**, región Virginia y **Free** para las pruebas.
   **Build Command:** `python -m compileall -q Chatbot`.
   **Start Command:** `python -m Chatbot.render --port $PORT`.
   El comando anterior `python -m Chatbot --port $PORT` es para uso local y no
   inicia el servidor público. **Health Check Path:** `/healthz`.
4. En **Environment Variables**, añadir `OPENAI_API_KEY` solo en Render.
   `OPENAI_MODEL` es opcional: elegir un modelo disponible para la cuenta si se
   cambia el predeterminado. Render proporciona `RENDER_EXTERNAL_HOSTNAME`.
   Los valores predeterminados son
   `CHAT_PUBLIC_ORIGIN=https://www.martin-martinez.com` y
   `CHAT_DATA_URL=https://www.martin-martinez.com/observatorio-climatico/chat-data.json`.
   Si cambia el dominio, configurar ambos expresamente. La URL de datos debe
   ser HTTPS y publicar JSON; no apunta a un archivo local ni a la vista de GitHub.
5. Publicar en Pages `index.html` y `chat-data.json` juntos mediante el workflow
   existente. El generador exporta ambos desde los mismos datos y fecha. La
   API consulta el JSON publicado, con caché breve; no depende de que el
   `index.html` de la rama `main` se actualice diariamente. Si cambió el corte,
   una consulta con la página anterior se rechaza sin consumir una llamada a
   OpenAI; recargar y reintentar. Un fallo al actualizar datos no se oculta
   respondiendo con una copia antigua.
6. Desplegar en Render y copiar la URL HTTPS **real** del servicio. Todavía no
   hay una URL confirmada en este proyecto; no asumirla a partir del nombre.
   Verificar `/healthz` y `/api/chat/status`: este último debe informar
   `configured: true` y el corte publicado. Un `configured: true` comprueba que
   hay una clave configurada, no su saldo ni que el proveedor acepte el modelo.
7. En GitHub, **Settings → Secrets and variables → Actions → Variables**, crear
   `DASHBOARD_CHAT_ENDPOINT` con la URL real terminada en `/api/chat`.
   Ejecutar **Actions → Actualizar Observatorio Climatico → Run workflow**.
   Si Pages publica directamente desde una rama en vez de Actions, regenerar
   el HTML con esa variable y publicar ambos archivos juntos.
8. Probar una pregunta desde el dominio público y comparar la fecha y las cifras
   con el tablero. No introducir la API key en el chat ni en la variable pública.

La API permite únicamente el dominio configurado en CORS, valida las solicitudes,
limita la concurrencia y admite como máximo 6 consultas por minuto y 100 por
proceso de forma predeterminada. Estos contadores se reinician con el proceso;
**CORS no autentica clientes y estos límites no son un presupuesto mensual**.
Revisar el consumo y los controles de la cuenta del proveedor antes de compartir
ampliamente el enlace. La clave solo se utiliza en el servidor.

El servicio web Free de Render no publica una fecha fija de vencimiento. Se
suspende tras 15 minutos sin tráfico, suele tardar alrededor de un minuto en
reactivarse y comparte 750 horas por mes y espacio de trabajo. Si se agotan, se
suspende hasta el siguiente mes. Los límites de ancho de banda y construcción
son adicionales; con método de pago pueden generarse cargos por excedentes.
La API de OpenAI se factura por separado. El vencimiento de 30 días de Render
corresponde a **Postgres gratuito**, no a este servicio web, que no necesita
Postgres. Referencia: https://render.com/docs/free.

### Verificacion de la preparacion Render (28/12/2026)

Historias verificadas: publicar el mismo corte en HTML y JSON; abrir y usar MM-Bot
con un endpoint HTTPS; arrancar una API publica sin exponer archivos ni claves;
rechazar origen, host, datos incompletos o versiones distintas; limitar conexiones
y llamadas al proveedor. Las pruebas simulan OpenAI y no consumen la API.

Evidencia TDD: antes de implementar, fallaron la inyeccion de snapshot (argumento
no admitido), la exportacion `write_publication` (funcion ausente), la espera de
activacion (mensaje ausente) y el manifiesto Render (simbolos ausentes). Tras los
cambios, `python -m unittest discover -s tests -p "test_chat*.py"` registra
87 pruebas: 86 aprobadas y 1 omitida de credenciales nativas, que requiere
activacion explicita para no modificar el almacen personal de Windows.

Cobertura: `python -m coverage run --data-file=artifacts/.coverage_render --source=Chatbot -m unittest discover -s tests -p "test_chat*.py"` y
`python -m coverage report --data-file=artifacts/.coverage_render --include="*/Chatbot/server.py,*/Chatbot/context.py,*/Chatbot/render.py"`:
servidor 92 %, contexto 95 %, arranque Render 93 %, total 94 % (647 sentencias).
Las pruebas de navegador se ejecutaron en Edge; cubren endpoint HTTPS, consulta,
texto seguro, filtros, espera de activacion y errores. La revision final no
identifico bloqueos de despliegue. No se crearon commits porque esta carpeta
no es un checkout Git. La prueba del servicio real con su clave y URL sigue
pendiente del despliegue y no se sustituye por estas pruebas locales.

## Carpeta portable

Para conservar el código y la actualización, mover la carpeta `Dashboard_portable` completa. Todos los archivos que necesita están dentro; no requiere las carpetas originales de PISCO, ATSM ni del paper.

Estructura: `Dashboard.py`, `actualizar_dashboard.py`, la plantilla, `assets/`, `data/pisco_v3/`, `data/atsm/`, `requirements.txt` y `activar_actualizacion.ps1`. Los JSON PISCO son copias de los indicadores ya preparados; su procesamiento original sigue en la carpeta PISCO V3.

En otro equipo, instalar Python y ejecutar `python -m pip install -r requirements.txt`. Regenerar el HTML: `python Dashboard.py`. Actualizar NOAA manualmente: `python actualizar_dashboard.py`.

## Actualización automática

La tarea Windows `ObservatorioClimatico_ATSM` consulta NOAA cada hora mientras el equipo está encendido y la sesión del usuario está abierta. Regenera el HTML solo cuando cambia el monitoreo. Recargar la página del navegador para ver los cambios.

Después de mover la carpeta o instalarla en otro equipo, ejecutar desde la carpeta nueva:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\activar_actualizacion.ps1
```

Esto registra nuevamente la tarea con la ubicación nueva. Windows guarda una ruta absoluta para la tarea; no puede seguir automáticamente una carpeta movida.

Meses cerrados: publicación mensual NOAA. Mes corriente: promedio simple de las semanas publicadas y cerradas cuya fecha central NOAA pertenece al mes. Sin datos disponibles: `—`. La publicación mensual oficial reemplaza al avance semanal. La actualización conserva el último HTML y la caché si ocurre un error; `actualizacion_atsm.log` registra los resultados. Requiere internet solo para consultar NOAA.

## Verificación

Al cambiar de mes, si NOAA aún no publica el mensual del mes anterior, se
conserva su promedio de semanas cerradas como avance provisional, con asterisco
y fecha de corte. El mensual oficial lo reemplaza cuando se publica. Paita
conserva el último mes con observaciones IMARPE y su cobertura; un mes con días
faltantes sigue siendo provisional. No se trasladan observaciones a un nuevo
mes sin datos.

El indicador **Subsuperficial** utiliza la región **Niño 1+2**
(10°S-0°, 90°O-80°O) y un selector de **Profundidad** en seis
capas de 50 m, desde 0-50 hasta 250-300 m. Las anomalías en °C se
construyen con temperatura potencial tridimensional NOAA GODAS y referencia
1991-2020. Es un índice calculado para el observatorio, no un nuevo índice
oficial publicado directamente por NOAA. Reemplaza en la interfaz el anterior
promedio ecuatorial de 180°-100°O; las fuentes antiguas se conservan como archivo.

La historia mensual, el código y la metodología están en [`SST`](SST/METODOLOGIA.md).
El preparador integra el perfil vertical por cada capa y pondera espacialmente
con una máscara oceánica fija por capa. Las pentadas disponibles se conservan
en el archivo de datos; no se muestran como avance del índice ni se utilizan para inventar un
promedio de un mes abierto. El gráfico y la tabla mensual terminan en el último
mes publicado, con históricos seleccionables y descarga Excel. El mapa muestra
Niño 1+2 y la profundidad elegida. Se conservan los fondos **Caliente** y
**Frío**, sin una serie adicional de promedio. Paita mantiene sus series
superficiales en ATSM y TSM.

Consulta semanal: `python SST/actualizar.py --dashboard`, después de instalar
`python -m pip install -r SST/requirements.txt`. El adaptador usado al generar
el HTML no accede a red. Las consultas fallidas conservan la base anterior;
las notas muestran las fechas reales de fuente y consulta. La documentación
explica la distribución mensual, pentadas, archivos de caché y las limitaciones.

El adelanto calculado a partir de colores del PPT se retiró de la interfaz y
de la actualización: no aparece en tablas, líneas, imágenes ni descargas.
Sus archivos se conservan para trazabilidad. Encima del mapa se incorpora una
secuencia de imágenes originales NOAA desde enero, con fechas y frecuencias
reales, independiente de la serie mensual de Niño 1+2. Se reproduce una vez
y permite reiniciarla con Play; funciona sin conexión. La procedencia y el
procedimiento de actualización están en [SST/ANIMACION.md](SST/ANIMACION.md).
«Datos Mensuales: NOAA GODAS *» abre las visualizaciones mensuales oficiales;
su nota identifica el cálculo propio y ofrece el archivo numérico original.

Validación del nuevo cálculo: `tests/test_sst_index.py`,
`SST/test_descargar_godas.py`, `tests/test_subsurface_layers.cjs` y
`tests/test_subsurface.py`. Los tests antiguos de `subsurface.py` se conservan
para el lector del producto anterior, que ya no alimenta la interfaz.

Al seleccionar **ATSM**, el desplegable **Zona de monitoreo** permite elegir
**Niño 1+2** (inicial), **Niño 3.4** o **Paita**. La selección cambia ambos gráficos,
las anomalías y niveles actuales, los históricos, el promedio y sus tablas.
Los controles de episodios se conservan. Cada región utiliza sus propias
columnas mensuales y semanales de NOAA; las actualizaciones automáticas
descargan ambas desde los mismos archivos oficiales.

Paita usa TSM y ATSM diarias publicadas directamente por IMARPE SIOFEN para
el año actual, desde los mismos archivos oficiales usados en ATSM Global.
La ATSM diaria no se recalcula como TSM menos una referencia mensual. Los
promedios de semana y mes se obtienen de las anomalías oficiales disponibles;
los días sin ATSM no se imputan. Las medias de TSM y ATSM comparten los días
con ambas observaciones válidas para conservar una cobertura comparable.
Por ejemplo, el 22/10/2026 ambas vistas muestran la ATSM publicada de
**+7,61 °C**, junto con la TSM de **25,10 °C**.

La curva independiente de Promedio Histórico del gráfico de nivel conserva
las doce referencias mensuales IMARPE archivadas en
`Paita/referencia_mensual.json` y `Paita/referencia_mensual/`. Octubre tiene
**17,32 °C**. Esa curva no sustituye la referencia utilizada por el producto
diario oficial ni se resta a sus observaciones para generar la ATSM.

Las comparaciones 1982/83 y 1997/98 de anomalía y nivel son valores mensuales
copiados del Excel original a `Paita/historicos.json`, con su procedencia,
hoja, celdas y hash. Se conservan sus valores originales. El dashboard lee
solo ese JSON para los históricos: no abre ni necesita el Excel para generar
la página o actualizar los datos actuales. Los pies de ambas tablas indican
que los históricos se tomaron del Excel de Paita (anomalías y nivel).
El actualizador mantiene la descarga diaria IMARPE, con faltantes sin imputar.
La metodología está en `SST/costa_imarpe/METODOLOGIA.md` y el procedimiento
para la referencia mensual en `Paita/referencia_mensual/README.md`.

En niveles de Paita, el sombreado rojo comienza en **26,5 C** y se intensifica
hasta **28 C**, con el rotulo **Riesgo de lluvias**.
Las tablas de Nino 1+2 y Nino 3.4 muestran el avance actual una sola vez,
como **Al XX**, sin duplicarlo con una columna Prom.

Pruebas del selector: `tests/test_nino34.py` verificó RED antes de incorporar
la región y GREEN después, incluidas columnas y negativos unidos. El test
de filtros también verificó RED al faltar el selector y GREEN al incorporar
el cambio de gráficos/tablas. `tests/test_sst_validation.py` comprueba cortes,
ventanas, históricos y niveles inválidos de Niño 3.4. La prueba de navegador
`test_ocean_region_dropdown_switches_charts_and_tables` comprueba el selector
y los datos de ambas regiones.

El gráfico de TSM Niño 1+2 muestra en verde continuo el **Promedio Histórico 1991–2020**,
con marcas del eje Y cada 2 °C y cuadrícula tenue.
Las tablas horizontales debajo de cada gráfico usan el mismo estilo blanco de Lluvias,
con columnas de ancho natural y la tabla centrada, sin estirarla al ancho de la tarjeta.
La tabla de niveles compara solo ese promedio con 2026/27, en °C,
para los mismos meses de la tabla ATSM superior. Las tablas terminan en el mes actual
y muestran como máximo 12 meses: al avanzar el calendario se retira el más antiguo.
El mes actual agrupa Prom* y las semanas NOAA cerradas, con sus rangos reales.
La SST semanal se conserva directamente; la referencia semanal es SST menos
anomalía de esa semana y no se sustituye por el promedio mensual. Las tablas muestran solo 2026/27 y, en los niveles, su promedio histórico.
Los episodios 1982/83 y 1997/98 permanecen disponibles en los gráficos.
El mes actual lleva asterisco en Oct* y Prom*, tanto en las tablas oceánicas como en Lluvias y Sequías. Los valores numéricos no llevan asterisco. Las columnas de promedio, semanas y días bajo el mes actual tienen el mismo ancho de 60 px. Paita conserva
sus promedios disponibles y agrega el detalle IMARPE del mes actual: semanas
cerradas de lunes a domingo (incluido el tramo inicial del mes) y los días
con datos en la semana en curso. Temperatura, anomalía y referencia usan
las mismas fechas con observaciones numéricas emparejadas; no se imputan
días faltantes ni se atribuyen semanas NOAA a Paita. Los valores de 26/27 superiores al
promedio histórico mensual aparecen en rojo. El avance semanal del mes actual
se identifica con el asterisco del mes y una nota con el último cierre; los meses
sin datos quedan como «-». La tabla superior de ATSM conserva las anomalías.
ATSM, TSM y Subsuperficial muestran mapas completos del Pacífico al costado
de cada gráfico de líneas, alineados con el centro vertical del área de datos.
Las tablas permanecen debajo del conjunto y no se incluyen notas que expliquen el color rojo. Los
encabezados muestran solo el mes (Ene, Feb, etc.). En pantallas pequeñas
el mapa se acomoda debajo del gráfico y antes de la tabla. Subsuperficial termina en el último
mes publicado; se omite octubre mientras no tenga dato, sin inventar un avance semanal. Las notas de referencia, avance y fuente aparecen una sola
vez por tabla, debajo de cada una. En ATSM y Subsuperficial se ocultan los campos
Región y Departamento; reaparecen en Lluvias y Sequías. Los guiones de textos
y signos negativos de los gráficos usan el carácter ASCII -.

Validación de esta comparación: `node --test tests/test_filters.cjs` falló
primero por el color anterior (`#8494a7`) y pasó tras el cambio. Comprueba
el color verde, las columnas, los valores alineados con las series, el
asterisco y los casos por encima, iguales, inferiores o sin dato respecto
al promedio. La cobertura porcentual de JavaScript no se ha medido.
La prueba de tamaños de pantalla pasó en 320, 375, 768, 1024 y 1366 px
tras acortar la leyenda; la descarga Excel también pasó al repetirla.
El ajuste de pantalla conserva los gráficos existentes, los filtros, el rango
seleccionado y la posición de lectura. Los cambios de altura de la barra del
navegador móvil no reconstruyen la página. Al girar el dispositivo se ajustan
las dimensiones sin deshacer interacciones posteriores del usuario; un control
de generación descarta los ajustes asíncronos anteriores. La regresión se cubre
en `tests/test_mobile_view_state.py`, incluidos cambios de altura, orientación,
filtros y nuevas interacciones mientras termina el ajuste.

`python -m unittest discover -s tests -v` y `node --test tests/test_filters.cjs`. El dashboard usa la referencia PISCO 1981–2025 y mantiene las fuentes originales intactas.

Las pruebas de exportación Excel requieren Node.js y `openpyxl`
(`python -m pip install openpyxl`). Las pruebas de navegador usan opcionalmente
Playwright y Microsoft Edge. Estas herramientas son de verificación: la descarga
Excel del dashboard no necesita Python ni esas instalaciones.

## Lluvias actuales y fuentes alternativas

`scraping_lluvias_senamhi.py` consulta la API pública oficial del [Observatorio SENAMHI](https://observatorio.senamhi.gob.pe/investigadores/interoperabilidad/apis). Por defecto, descarga las estaciones meteorológicas convencionales con recepción en tiempo real, desde enero de 2026 hasta ayer. Las estaciones automáticas horarias quedan fuera de esta primera versión.

```powershell
python scraping_lluvias_senamhi.py
python scraping_lluvias_senamhi.py --estaciones 106057 --hasta 2026-10-05
python scraping_lluvias_senamhi.py --fuente csv --archivo otra_fuente.csv --nombre-fuente alternativa
```

El historial diario normalizado, el inventario de estaciones, las incidencias y `series_lluvias_actuales.json` se guardan separados por fuente en `data/lluvias_actuales/<fuente>/`. El mes actual y el último mes cerrado se consultan de nuevo para incorporar reportes tardíos. Los meses anteriores descargados se reutilizan; `--refrescar` permite consultar revisiones de todo el historial. `--solo-cache` regenera las series únicamente desde respuestas ya descargadas, sin consultas a la web.

Para una fuente alternativa, el CSV requiere `station_id,department,date,precipitation_mm`; fecha ISO `YYYY-MM-DD`, lluvia diaria en mm, celda vacía para faltantes. Opcionales: `station_name,latitude,longitude,source_url,quality,raw_value`. No usar `senamhi` como nombre de otra fuente. Cada fuente conserva su propio historial y exporta el mismo contrato JSON. El adaptador `fuentes_lluvias/monitoreo.py` recibe rutas e identificador de fuente para construir la comparación; el dashboard está conectado inicialmente a SENAMHI.

La marca `T` se conserva como traza (`quality=trace`, `raw_value=T`) sin asignar una cantidad numérica. No se descarta el resto del mes ni se imputa cero. `trace_days` y `reported_coverage_ratio` permiten distinguir las trazas reportadas de los días sin reporte; los acumulados numéricos excluyen cantidades no cuantificadas. [Referencia oficial SENAMHI: T = traza menor a 0,1 mm](https://cdn.www.gob.pe/uploads/document/file/4435588/Compendio%20Estad%C3%ADstico%2C%20Cajamarca%202022.pdf?v=1681509388).

El acumulado mensual se calcula por estación y el valor departamental es el promedio simple de esos acumulados. `station_count` muestra las estaciones con datos válidos; `eligible_station_count`, las seleccionadas; `station_days` y `coverage_ratio`, la cobertura de días-estación hasta el corte. `status=partial` identifica cobertura incompleta; `period_status=partial` identifica un mes que todavía no está cerrado o cuya ventana solicitada es incompleta. Las ausencias no se interpretan como cero y los acumulados incompletos no se extrapolan a un mes entero. Son lluvias observadas brutas: todavía no se calculan anomalías respecto a PISCO ni se equiparan pesos de estaciones con pesos de grilla.

No se ha actualizado la carpeta portable; se preparará la copia final cuando termine el trabajo.

## Lluvias conectadas y actualización diaria

El dashboard incorpora la temporada actual de julio a junio en los gráficos regionales y departamentales de LLUVIAS y SEQUÍAS, expresados como **promedios diarios en mm/día**. El eje horizontal conserva los meses. En históricos y meses completos, el acumulado se divide por los días calendario del mes y año del episodio, incluidos los años bisiestos. El exceso y el déficit se calculan frente a la referencia histórica dividida por esos mismos días. Negro continuo: meses cerrados. Negro con guiones y un círculo abierto en el último punto: avance del mes en curso, sin entrada adicional en la leyenda. Meses futuros o sin datos quedan vacíos. La barra horizontal ajusta el intervalo del eje X. Cada gráfico conserva la nota con fecha de corte y el asterisco de la temporada actual.

El mes abierto muestra el **promedio diario de todos los días numéricos disponibles por estación**, desde el primer día reportado; después se promedian las medias de las estaciones con igual peso. Los ceros cuentan; faltantes y trazas no cuantificadas no cuentan. Cada fecha se cuenta una sola vez. No se estima lluvia para días futuros. La referencia es el promedio diario del mes completo derivado de la climatología mensual, no una climatología de las mismas fechas del avance. Sin días numéricos, el valor queda vacío. El regional conserva los pesos originales y requiere todos sus departamentos con valor disponible.

La comparación usa PISCO 1981–2025 extraído en las coordenadas de las estaciones SENAMHI. Para cada mes con datos actuales, se promedian las lluvias y referencias de los mismos identificadores de estación; las tres líneas históricas se recalculan con ese mismo conjunto. Cuando todavía no hay datos actuales para un mes, el histórico usa todas las estaciones del inventario con referencia válida. El regional conserva los pesos físicos originales y no se calcula cuando falta un departamento.

Para los meses cerrados, la comparación incluye solo estaciones con cantidades numéricas en todos los días; las estaciones con faltantes o trazas no cuantificadas conservan su registro bruto, pero se excluyen del indicador. Los archivos originales y `fuentes_lluvias/monitoreo.py` conservan su contrato mensual. `rain_daily.to_daily_rainfall` convierte únicamente el payload de presentación antes de generar el HTML; no divide dos veces objetos compartidos ni modifica los datos oceánicos, coberturas o pesos. Sus claves internas heredadas `_mm` contienen mm/día en el HTML y quedan identificadas mediante `metadata.unit`, `metadata.units` y `temporal_aggregation=daily_mean`.

TDD diario: seis pruebas de `tests/test_rain_daily.py` cubren calendario, bisiestos, faltantes/cero, inmutabilidad, alias, metadatos y medias de estaciones con distinto número de días. Se confirmó RED antes de implementar. Las dos pruebas de `tests/test_daily_rain_ui.py` pasaron de RED a GREEN y verifican lluvia/sequía en 375, 768 y 1366 px, históricos y datos actuales frente a los acumulados originales, estado AVANCE y Excel con valores y unidades mm/día. También pasaron las 18 pruebas de generación, dos Node de filtros/niveles y dos de empaquetado.

Cada gráfico regional y departamental incluye una tabla horizontal en mm/día:
solo 2026/27. Las temporadas históricas siguen disponibles en los gráficos.
Es una sola tabla blanca, sin fondos alternos
ni líneas verticales, con encabezados y valores centrados y reglas horizontales superior, bajo el mes agrupado,
bajo los encabezados y bajo la fila 2026/27. Muestra solo los meses hasta el actual,
con dos decimales; ceros y valores que redondean a cero se ven como `0,00`,
y los datos faltantes como `-`. Las ayudas de las líneas usan
dos decimales. Los títulos dicen «Promedio Diario por Región y Departamento».
Los encabezados de las dos filas usan 13 px y negrita. Los valores mensuales,
semanales o diarios estrictamente mayores que 0,50, antes del redondeo, se
resaltan en rojo y negrita; 0,50 exacto, ceros y faltantes no se resaltan.
En pantallas pequeñas, la tabla se reparte en bloques visibles sin desplazamiento horizontal.

En Lluvias y Sequías, la tabla principal conserva el último período y su
indicador de exceso/déficit con límite inferior cero. El cuadro adicional
mantiene exactamente tres columnas: **Anomalía, Máx y Mín**, pero muestra
los valores originales **con signo** del mismo período y grupo de estaciones.
Su título identifica el período completo y la unidad mm/día.

Primero se netean los días del período por estación frente a su propia
referencia y se promedian las diferencias positivas y negativas por
departamento. Lluvias utiliza observada - referencia; Sequías utiliza
referencia - observada. El indicador principal aplica después el límite
cero al neto del ámbito seleccionado: al neto departamental para un
departamento, o al promedio ponderado de los netos departamentales con signo
para una región. Los pesos originales no cambian. No se agregan indicadores
departamentales previamente limitados a cero.
El cuadro muestra la media neta firmada y los extremos firmados por estación;
para la media regional conserva los pesos departamentales originales.

Corrección del 25/10/2026: se aplica el mismo neteo antes de cero en meses,
días, semanas y episodios históricos. Así, cuando la anomalía del cuadro es
positiva, coincide con el último dato principal. Si es negativa, el principal
muestra 0,00 y el cuadro conserva el signo. En Costa Norte el 24/10/2026,
el agregado previo de excesos departamentales daba 1,14; al conservar los
déficits departamentales hasta el neteo regional corresponde 0,94 mm/día.

Por eso el cuadro puede mostrar una anomalía negativa aunque el indicador
principal de Lluvias muestre 0,00. Ejemplo real: Junín, 21/10/2026, 14
estaciones; anomalía media -1,26, Máx +3,27 y Mín -5,64 mm/día. La tabla
principal muestra exceso 0,00 y el indicador de Sequías muestra déficit 1,26.
No hay compensación exactamente a cero: el neto es negativo y el indicador
lo limita a cero por su definición. Un cero en Lluvias no indica ausencia
de lluvia observada, sino ausencia de exceso respecto a la referencia.

El pie visible contiene solo una aclaración breve sobre esa definición, junto
con fecha, consulta y estaciones comparables. Se retiró el párrafo largo
que empezaba con «Cuadro adicional: anomalías por estación». El detalle del
método queda en este documento. Para semanas agrupadas se netea todo el
período por estación antes de calcular indicadores y extremos; faltantes no
se convierten en cero. Las tres columnas permanecen juntas en celulares.
Debajo de cada título de gráfico de Sequías se muestra «(Lluvias Promedio - Lluvias Actuales)».

El detalle semanal del mes actual usa semanas de lunes a domingo,
restringidas a las fechas del mes, dentro del mismo encabezado agrupado:
**Oct** tiene debajo **Prom***, **1-4**, **5-11**, **12-18**, y una columna por
fecha con datos en la semana abierta (por ejemplo, **19**). No se agrega un
promedio semanal de la semana abierta ni se inventan columnas de días sin
observaciones numéricas. Una nota bajo la tabla muestra «* Datos disponibles hasta DD/MM/AA.
Consulta realizada el DD/MM/AA, hh:mm am/pm». La fecha y hora
provienen de `metadata.retrieved_at` del archivo original
`series_lluvias_actuales.json`, convertidas a hora de Nueva York; se distinguen
del corte diario y no se infieren de la generación del HTML ni del mtime.
Si falta ese metadato, se indica que la hora de consulta no está disponible.
La misma nota incluye «Estaciones comparables: N estaciones», usando el
recuento del promedio mensual de cada departamento; en regiones se suman
los recuentos mensuales de sus departamentos. Un cero se conserva como
cero y un recuento desconocido se declara no disponible. Las cantidades
de estaciones de cada semana o día permanecen en los tooltips.
En los gráficos regionales, «1/ Departamentos incluidos…» aparece después
de la tabla y de su nota con asterisco, sin repetirse encima.
Los tooltips distinguen ceros de datos faltantes y muestran lluvia observada,
referencia diaria, exceso o déficit, estaciones, días y cobertura regional. Los días son
fechas con cantidades numéricas en alguna estación, no cobertura completa
de todas. Ceros cuentan; trazas sin cuantificar y faltantes no se imputan.

`rain_weekly.py` utiliza la media de las medias diarias de las estaciones
que aportan datos en cada semana y su misma referencia PISCO mensual
dividida por los días del mes. La cohorte puede variar entre semanas y
respecto del mensual, por lo que sus indicadores no se deben sumar ni
promediar para reproducir el mes. El regional conserva los pesos originales
y queda sin valor si falta algún departamento. Los datos fuente permanecen
intactos; los valores semanales ya están en mm/día y no se vuelven a convertir.

TDD de tablas: diez pruebas de `tests/test_rain_weekly.py` pasaron después
de RED y cubren semanas abiertas, cruces del mes, cortes, duplicados,
faltantes, estaciones y pesos (100 % de cobertura de líneas del módulo).
Siete pruebas Node de `tests/test_rain_tables.cjs` verifican encabezados
agrupados, dos decimales, ceros y faltantes, truncamiento de meses,
días disponibles, fecha/hora de consulta y faltantes sin mutaciones. Las cuatro de navegador en
`tests/test_rain_tables_ui.py` pasaron de RED a GREEN: tablas bajo cada
gráfico, valores contra sus series, cortes semanales, cambios de filtros y
375/768/1366 px sin duplicados ni desbordamiento de la página.

La referencia local está en `data/pisco_v3/pisco_referencia_estaciones.json`: 327 estaciones con una celda PISCO válida, de 328 seleccionadas. Se utiliza el centro de celda más cercano dentro de media separación de grilla por eje; no se sustituye una celda sin datos por otra lejana. PISCO sigue siendo una estimación de grilla, no un historial observado de cada estación.

La extracción y sus pruebas permanecen en `1. Code/Datos Lluvias Pisco/1981-2025 PISCO V3/preparar_referencia_estaciones.py`. El dashboard solo utiliza la copia JSON local; no depende del NetCDF ni de esa carpeta para actualizarse diariamente. Las estaciones nuevas o que cambien de ubicación requieren regenerar la referencia; mientras tanto quedan excluidas y registradas. Los archivos originales de PISCO no se modifican.

Actualizar datos y HTML manualmente: `python actualizar_lluvias.py`. La tarea Windows independiente `ObservatorioClimatico_Lluvias` ejecuta esa actualización diariamente a las **08:00, hora local de Windows**, mientras el equipo está encendido y la sesión abierta; una ejecución pendiente se recupera cuando sea posible. Los errores quedan en `actualizacion_lluvias.log` y se conserva el último HTML disponible.

Después de mover la carpeta, registrar nuevamente la tarea diaria desde la ubicación nueva:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\activar_actualizacion_lluvias.ps1
```

La tarea horaria de ATSM continúa independiente. Recargar la página para ver el HTML actualizado.

## Auditoría de la sequía del paper

`Comparacion_sequias.html` es un archivo independiente de auditoría, sin enlace en el dashboard. Reproduce primero la curva regional del paper y separa el efecto de la fórmula del efecto de las estaciones. Regenerar: `python auditar_sequias.py`, después de generar el dashboard. Los datos de réplica se verificaron contra las bases originales del paper y están en `tests/fixtures/auditoria_sequia_paper_vs_red_estaciones.csv`.

El paper multiplica el déficit positivo en mm por la participación del mes en la lluvia anual habitual antes de aplicar los pesos físicos regionales. Su unidad es mm ponderados, no porcentaje. La auditoría conserva ambas fórmulas mensuales; el dashboard principal muestra el déficit simple convertido a promedio diario en mm/día.

La auditoría inicial identificó que el salto de octubre de 2026 procedía de extrapolar pocos días por estación a un mes completo. Ahora el dashboard publica la media diaria disponible como AVANCE, separada de los meses cerrados. Su anomalía compara esa media con la referencia diaria del mes completo; no afirma cotejar exactamente las mismas fechas diarias del histórico.


## Tablas y navegación en pantallas pequeñas

Las tablas de las figuras se distribuyen en bloques consecutivos visibles según
el ancho disponible, sin ocultar meses ni necesitar desplazamiento horizontal.
La cabecera del mes actual incluye Prom*; si hay varias semanas cerradas, se
combinan en una sola columna de fechas. El valor conjunto conserva la unidad
original mediante un promedio ponderado por días disponibles (no se suman
mm/día ni temperaturas). Los días de la semana abierta siguen separados.

El ajuste de las tablas no vuelve a generar los gráficos. Los cambios de
altura producidos por las barras del navegador móvil conservan selección,
rango y posición de lectura. Pruebas: tests/test_table_fit.py y
tests/test_mobile_view_state.py, con interacciones táctiles reales.


## ATSM Global

En ATSM, la opción Global presenta el mapa original más reciente del PPT semanal
NOAA para 2026/27 y dos referencias históricas fijas, 1997/98 y 1982/83. Las fechas
se muestran en cada panel; las referencias históricas no cambian al actualizar
la imagen actual. Se construyeron con datos diarios NOAA OISST y climatología
1991-2020, mientras que el PPT no explicita la referencia de su imagen. La
comparación es visual. Fuentes, originales y cálculo reproducible están en
[SST/global/METODOLOGIA.md](SST/global/METODOLOGIA.md).
Los mapas históricos representan los 28 días terminados al cierre del mes de
máxima anomalía mensual Niño 1+2 de cada episodio según NOAA ERSSTv5: noviembre
de 1997 y junio de 1983. Esa selección permanece fija durante las actualizaciones.

A la derecha del mapa actual se muestran solo las estaciones IMARPE con
algún dato disponible del año del corte (diez actualmente; el inventario conserva doce). La ficha seleccionable presenta ATSM, fecha de observación, TSM y una
evolución diaria de 90 días. Hay nueve estaciones con ATSM diaria publicada;
Huanchaco dispone de TSM y las ausencias no se convierten en ceros. La TSM
conserva su propia fecha si difiere de la anomalía. La metodología y la importación
de originales están en [SST/costa_imarpe/METODOLOGIA.md](SST/costa_imarpe/METODOLOGIA.md).

Actualizar con `python -m SST.global_sst --keep-cache-on-error` y
`python -m SST.costa_imarpe --keep-cache-on-error`, o con
`python actualizar_dashboard.py`. Para obtener mapas nuevos se requieren las
dependencias de `SST/global_requirements.txt` y el ejecutable Tesseract para
leer y validar la fecha del mapa. GitHub Actions instala esas dependencias y
consulta ambas fuentes antes de generar la página; ante fallos conserva los
datos verificados con sus fechas originales.
Si IMARPE rechaza la descarga directa, el actualizador intenta una consulta
normal con navegador. Para habilitarla localmente, instalar también el navegador
con `python -m playwright install chromium` después de las dependencias.

## Caudales de la Costa Peruana

El indicador Caudales muestra el último caudal horario disponible, su relación
con el umbral rojo oficial de la misma estación, un mapa geográfico y una ficha seleccionable.
La base normalizada, fuentes originales con hashes, código y documentación
para continuar en otra sesión están en `Caudales/`. La metodología y comandos
de reproducción están en [Caudales/METODOLOGIA.md](Caudales/METODOLOGIA.md).
Actualizar con `python -m Caudales.actualizar --keep-cache-on-error` antes de
generar el dashboard. El porcentaje puede superar 100; no es llenado del río
ni una garantía de desborde. Los datos faltantes permanecen explícitos.

La vista de Caudales incluye 22 estaciones desde Tumbes hasta Sama y usa una imagen cartográfica del Perú con límites Natural Earth, límites departamentales oficiales MINAM y cursos reales ANA, sin fondo satelital. El desplegable Región, debajo de Indicador en el panel de filtros, muestra Costa Norte, Costa Centro o Costa Sur y conserva la selección al cambiar de indicador. Cada mapa aprovecha un encuadre regional, con una miniatura del Perú que señala el área mostrada. Los nombres departamentales y números de estación no usan líneas de referencia; los puntos conservan las coordenadas verificadas y las burbujas son etiquetas próximas. Cada vista incluye solo sus estaciones y señala los nombres de sus departamentos, que se enumeran también debajo del mapa. Seleccionar una estación
abre su ficha, con caudal y capacidad sin decimales, hora de Perú y botón SENAMHI.
«Capacidad» es el umbral rojo publicado de referencia. El catálogo ampliado conserva las referencias oficiales de antecedentes de desborde; Ñácara aparece con coordenadas verificadas para el mismo código 47E0415A y muestra Sin Información Disponible si falta caudal. Los faltantes
se muestran como datos no disponibles y los promedios diarios se identifican explícitamente.

Los históricos horarios y mensuales se conservan en `Caudales/` fuera de la vista.
Recalcular el archivo mensual con `python -m Caudales.mensual` o actualizar sus
fuentes con `python -m Caudales.mensual --actualizar --keep-cache-on-error`.
La metodología documenta cobertura, faltantes y normalización por umbral.
