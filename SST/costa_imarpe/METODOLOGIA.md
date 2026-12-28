# Estaciones Costeras IMARPE

## Qué se muestra

Observaciones diarias de anomalía de temperatura superficial del mar (ATSM, °C), publicadas por IMARPE. Se conserva la referencia 1991-2020 indicada en sus archivos; no se calcula una anomalía nueva ni se combina con NOAA. La evolución contiene los últimos 90 días calendario, incluidos vacíos explícitos (`null`). El último valor es el último día observado con ATSM válida, nunca la fecha de consulta.

Si no hay ATSM válida dentro de esa ventana, la vista con `as_of` recupera la última observación anterior desde los ASCII originales cuyo hash ya fue verificado, manteniendo su fecha real y `latest_is_historical`. Esto no añade puntos interpolados a la evolución de 90 días. `latest_sst` identifica por separado la última TSM válida, pues puede existir sin anomalía publicada. Al 22/10/2026, Huanchaco dispone de TSM de 24,40 °C del 21/10/2026, pero no ATSM en los productos guardados. Chala y Matarani no tienen observaciones de ninguna variable en esos originales; permanecen sin información disponible.

La red oficial tiene 12 ubicaciones: Tumbes, Paita, San José, Chicama, Huanchaco, Chimbote, Huacho, Callao, Pisco, Chala, Matarani e Ilo. A la consulta del 22/10/2026, el monitoreo enlaza nueve productos diarios ATSM y diez productos TSM. Las nueve ATSM disponibles llegan al 21/10/2026. Huanchaco tiene TSM sin serie ATSM publicada en esos enlaces. Chala no tiene climatología; Chala y Matarani no presentan productos diarios ATSM en esa sección. Se muestran sin información disponible, sin interpolación ni sustitución por otro lugar.

## Fuentes y ubicación

- [Monitoreo y tabla oficial de ubicación de las estaciones](https://siofen.imarpe.gob.pe/nivel3/temperatura-superficial-del-mar).
- Productos ASCII enlazados por esa página: `https://siofen-admin.imarpe.gob.pe/img/menuNivel5/SIOFEN_MON_COM_EC_ATSM_D_N.txt` y `...TSM_D_N.txt`.
- [Base de datos y condiciones de uso de IMARPE](https://siofen.imarpe.gob.pe/nivel1/base-datos-estaciones-costeras-temperatura).

Las coordenadas en `estaciones.json` se transcribieron de la tabla actual de ubicación de la red oficial y se convirtieron de grados/minutos/segundos a grados decimales. El HTML original se conserva en `proofs/estaciones_monitoreo.html`. No se toman coordenadas de las cabeceras ASCII: algunas contienen ubicaciones antiguas o minutos inválidos, por ejemplo 03°64′. Tampoco se aproximan a centros de ciudades.

Los números `N` de los productos TSM y ATSM no tienen la misma correspondencia en todas las estaciones. El actualizador identifica cada estación por su nombre en la cabecera, no por el número del archivo.

## Actualización reproducible

Desde la raíz del proyecto:

```powershell
python -m SST.costa_imarpe --keep-cache-on-error
python Dashboard.py
```

La normalización y validación usan la biblioteca estándar. Rechazan fechas duplicadas, fechas inválidas, valores infinitos, columnas incorrectas y cabeceras de otra variable/estación. Conservan ceros reales y distinguen `NaN`. Excluyen fechas futuras. Como control de integridad admiten TSM de 0 a 40 °C y ATSM de -15 a 15 °C; un rechazo no implica una corrección automática del dato original.

La lectura de la base usa solo la biblioteca estándar. Para actualizar, si la mayoría de solicitudes directas recibe HTTP 403, se activa automáticamente una segunda descarga con un navegador Chromium normal mediante Playwright. Se abre la página pública oficial y se solicitan únicamente los productos ASCII de IMARPE, conservando sus bytes originales. No se resuelven desafíos ni se desactiva la seguridad del navegador. El navegador se importa solo cuando se necesita; si también está bloqueado, se conserva la base anterior. Este mecanismo no se usa con un `fetcher` explícito ni al importar un lote guardado. La etapa del navegador limita el inicio a 10 segundos, cada navegación a 5 y las solicitudes paralelas a 8 segundos.

Preparación local o en el flujo de actualización de GitHub:

```powershell
python -m pip install playwright
python -m playwright install chromium
python -m SST.costa_imarpe --keep-cache-on-error
```

En Windows puede usar la instalación normal de Google Chrome si existe en las rutas habituales; en otros casos usa Chromium instalado por Playwright. El contexto envía una cabecera de navegador de escritorio con la versión real de Chromium y el idioma `es-PE`; no aplica modificaciones de seguridad ni scripts de ocultación. La comprobación real del 22/10/2026 obtuvo HTTP 200 y los bytes originales del producto Paita, con última observación del 21/10/2026. Esto no garantiza acceso futuro: un bloqueo posterior conserva la base y sus fechas. En GitHub Actions debe ejecutarse `python -m playwright install --with-deps chromium` después de instalar las dependencias y antes del actualizador.

El 22/10/2026 las solicitudes de Python y del buscador recibían HTTP 403, mientras que abrir los mismos enlaces públicos en Chrome funcionaba sin autenticación ni interacción de desafío. Se descargaron los bytes originales mediante `fetch(...).arrayBuffer()` desde esa página pública. `browser_downloads.json` conserva ese lote de respuesta: `file`, `status` y `base64`. Para reproducir su normalización:

```powershell
python -m SST.costa_imarpe --import-downloads SST/costa_imarpe/browser_downloads.json
```

Para una actualización mediante navegador debe sustituirse ese lote por nuevas respuestas de los mismos enlaces oficiales. No debe cambiarse manualmente la fecha de observación. El uso del lote incluido reproduce la consulta guardada; no comprueba si el servidor tiene nuevos datos. El `consulted_at` describe la normalización/consulta del lote, y las fechas diarias siguen siendo las del archivo. Ante bloqueo de red, `--keep-cache-on-error` valida y mantiene la base anterior, sin modificar sus fechas.

Cada prueba ASCII conserva sus bytes y SHA-256 en `datos.json`. Las nuevas pruebas se escriben con nombre derivado de su hash antes de reemplazar atómicamente el JSON; una descarga incompleta no sobrescribe pruebas usadas por la base anterior. Una variable descargada cuya última observación válida sea anterior a la verificada se rechaza y conserva esa variable, con advertencia en `refresh_errors` y en la estación. Esto no bloquea la actualización de otra variable de la misma estación. Las descargas aceptadas corrigen fechas coincidentes y conservan fechas anteriores omitidas dentro de la ventana, evitando pérdidas por archivos truncados. Los errores de productos inexistentes también se conservan en `refresh_errors`. El cargador verifica inventario, orden temporal, números y hashes antes de entregar información al dashboard.

## Validación

### Paita sin Excel y último dato del año

`paita_imarpe.load_paita_web(as_of)` genera el año actual de Paita desde la
TSM diaria oficial de esta base, después de validar sus hashes. No abre
`Paita/Temperatura Paita.xlsx` ni `Paita/configuracion.json` al generar HTML.
La ATSM actual se calcula restando a cada temperatura diaria una referencia
mensual fija IMARPE, guardada en `Paita/referencia_mensual.json` y validada
por `paita_referencia.py` contra los archivos mensuales originales. Todos los
días de octubre usan **17,32 °C**; la referencia no cambia con los días
disponibles ni se estima con la temperatura de octubre. Por tanto la ATSM
calculada puede diferir de la ATSM diaria oficial, cuya referencia es diaria;
los productos originales de esta última se conservan como evidencia separada.
Los promedios de TSM y ATSM calculada comparten todos los días con TSM
numérica disponible, aunque falte la ATSM diaria publicada. Las semanas
siguen lunes-domingo y la semana abierta presenta los días disponibles.
Actualizar esta base actualiza Paita en la siguiente generación del dashboard.

Los episodios **1982/83** y **1997/98** conservan exactamente las anomalías y
temperaturas originales del Excel aportado, en una instantánea estática
`Paita/historicos.json`. Cada episodio contiene los 21 meses de enero a
septiembre del año siguiente. No se recalculan sus anomalías con la nueva
referencia mensual y no reemplazan el año actual. La instantánea conserva
nombre y SHA-256 del Excel, hoja, columnas, número de fila de cada mes y
fecha de extracción. Los faltantes siguen siendo `null`, distintos de cero.
La nota visible bajo las tablas atribuye estos dos históricos al Excel.
Para repetir una extracción expresamente solicitada, sin modificar el libro:

```powershell
python -m paita_historicos "Paita/Temperatura Paita.xlsx"
python -m unittest tests.test_paita_historicos tests.test_paita_imarpe
```

Solo esa extracción necesita `openpyxl`; `paita_historicos.load_history()`
y la generación diaria del dashboard usan JSON y biblioteca estándar. La
instantánea histórica no se vuelve a extraer durante actualizaciones diarias.

Cuando se solicita `load_coastal_imarpe(as_of=...)`, tanto `latest` como
`latest_sst` recuperan el último valor disponible del mismo año del corte,
aunque sea anterior a los 90 días del minigráfico. Un dato de un año anterior
no se presenta como registro del año actual. La interfaz puede ocultar las
estaciones sin ninguna de las dos variables en ese año, sin borrar el
inventario ni sus pruebas.

### Comprobación de Tumbes, 22/10/2026

Se volvieron a descargar mediante el navegador normal los productos públicos
`SIOFEN_MON_COM_EC_ATSM_D_1.txt` y `SIOFEN_MON_COM_EC_TSM_D_1.txt`.
Los bytes coincidieron con las pruebas ya verificadas: ATSM SHA-256
`f54fa6580f8e1e51471e230ef08e801427f7f5a649c0edeeef049fc428f91819`
y TSM SHA-256
`1fea60231c330fd37a08ea6e741e479df5efc0a3601b40de5822ab180a4715e1`.
La cabecera identifica explícitamente Tumbes y la climatología 1991-2020.
El último día, 21/10/2026, reporta TSM 29,33 °C y ATSM +3,35 °C:
su referencia local implícita es 25,98 °C. En Paita, el mismo día, TSM
24,80 °C y ATSM +7,34 °C implican una referencia local de 17,46 °C.
Tumbes es más cálido en temperatura absoluta, pero su anomalía publicada es
menor por su referencia local más cálida; no se altera el valor oficial.
Los enlaces completos están en `datos.json` y las pruebas ASCII en `proofs/`.

```powershell
python -m unittest tests.test_costa_imarpe
python -m coverage run --data-file=.coverage_costa -m unittest tests.test_costa_imarpe
python -m coverage report --data-file=.coverage_costa --include=*/SST/costa_imarpe.py
```

Diecisiete pruebas; cobertura del módulo: 93%. Incluyen cero/faltante, fechas futuras, duplicados, codificación Latin-1, ventana temporal, último dato histórico y TSM independiente, corte `as_of` como fecha ISO sin modificar la caché, asignación por cabecera, verificación de pruebas, importación del navegador, preservación de caché ante error, protección frente a descargas truncadas por variable y activación automática del navegador ante HTTP 403 sin modificar la base cuando falla.
