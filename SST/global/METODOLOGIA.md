# ATSM Global: mapa original actual y comparación histórica

## Fuentes y resultado vigente

El selector **ATSM > Zona de Monitoreo > Global** usa el PPT semanal oficial
[ENSO Evolution, Status and Predictions de NOAA CPC](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt),
enlazado desde la [página ENSO de CPC](https://www.cpc.ncep.noaa.gov/products/precip/CWlink/MJO/enso.shtml).

La consulta del 22 de octubre de 2026 devuelve el informe del **19 de octubre**.
Su diapositiva 7, *Global SST Departures During the Last Four Weeks
(Traditional SST Anomalies)*, contiene un raster cuyo período explícito es
**20 de septiembre - 17 de octubre de 2026**. El archivo descargado tiene
SHA-256 `497e7acf30502aa4463a23a20b1e9fe25d2f3a76ca551ac0f96b1c5382f9163d`.
El raster original tiene SHA-256
`c74d33657d1fdbce2e2f8f76259de3295e975eed3cfde7fa618c367f4bfeea68`.
Las fechas de este raster se leyeron visualmente y están asociadas a ese hash,
no inferidas de la fecha de publicación del informe.

`current_original.png` es el PNG embebido sin cambios. `current.png` elimina
solamente el espacio blanco inferior. Conserva los píxeles originales del
título, fechas, mapa, ejes y escala. No se modifica ningún color ni valor.
El recorte exacto figura en `metadata.json` y se verifica con una prueba que
compara los píxeles y comprueba que toda la zona descartada es blanca.

## Mapas de 1997/98 y 1982/83

Estos dos mapas son **imágenes fijas de cada evento**, elaboradas con datos
NOAA, no supuestas capturas de PPT de esas épocas. Se selecciona el **mes de
máxima anomalía mensual Niño 1+2** dentro de julio-junio de cada episodio,
según [NOAA CPC ERSSTv5, referencia 1991-2020](https://www.cpc.ncep.noaa.gov/data/indices/ersst5.nino.mth.91-20.ascii).
Los máximos son **noviembre de 1997 (+4,47°C)** y **junio de 1983 (+4,24°C)**.
Cada imagen representa los últimos 28 días del mes seleccionado: **3-30 de
noviembre de 1997** y **3-30 de junio de 1983**. En un empate se usa el primer
mes del máximo. Se exigen los 12 meses completos del episodio.
**No cambian cuando se actualiza la imagen actual 2026/27 ni la costa IMARPE.**
Las fechas permanecen visibles en cada panel y sus pruebas numéricas.

“Máxima intensidad” se refiere a este criterio oceánico ecuatorial de ENSO,
no al mayor daño o lluvia en Perú, ni al máximo de Niño 3.4 o de la temperatura
media mundial. El índice que selecciona el mes es ERSSTv5; el mapa de ese
período se elabora con OISST. No se afirma que esa ventana sea el máximo de
cada punto del planeta. `ersst5_nino_mth_91_20.txt` conserva la tabla NOAA
original con SHA-256; los paneles indican el valor, mes y criterio seleccionado.
`historical_selection_criterion`, `historical_images_static` y
`static_event_reference` documentan su selección y carácter fijo.

La fuente es [NOAA Daily OISST, servida por NOAA PSL](https://psl.noaa.gov/data/gridded/data.noaa.oisst.v2.highres.html).
Se consultan por OPeNDAP los campos **TSM observada**, no el producto de
anomalías precomputadas que mantiene otra referencia:

- [TSM diaria de 1997](https://psl.noaa.gov/thredds/dodsC/Datasets/noaa.oisst.v2.highres/sst.day.mean.1997.nc.html).
- [TSM diaria de 1983](https://psl.noaa.gov/thredds/dodsC/Datasets/noaa.oisst.v2.highres/sst.day.mean.1983.nc.html).
- [Normal diaria 1991-2020](https://psl.noaa.gov/thredds/dodsC/Datasets/noaa.oisst.v2.highres/sst.day.mean.ltm.1991-2020.nc.html).

La referencia se verifica con el atributo de la coordenada temporal
`climo_period = 1991/01/01 - 2020/12/31`. El comentario general del NetCDF
conserva texto heredado sobre el producto original 1971-2000; ese comentario
no se usa para elegir la referencia. Una referencia temporal distinta hace
fallar la actualización.

Para cada punto marino:

`anomalía = media de los 28 valores [TSM(día) - normal 1991-2020(día calendario)]`.

Se exige información válida en los 28 días tanto de TSM como de su normal.
Un punto incompleto permanece ausente. No se interpola sobre tierra ni se
calcula un dato costero de una estación a partir de este mapa global.

Se selecciona un punto de cada cuatro en ambas coordenadas de la malla
original de 0,25°, entre 60°S y 60°N: el mapa es un **muestreo de 1°**,
no una media espacial de celdas de 1°. El recorte temporal y espacial evita
descargar los archivos globales anuales completos. Los campos diarios
utilizados, sus coordenadas, fechas, normales y resultado se conservan en
`oisst_subset_1997.npz` y `oisst_subset_1982.npz`.

El contorno terrestre es [Natural Earth 1:110m Land](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_land.geojson),
de dominio público, con copia original y hash. Los dos mapas históricos
comparten límites y escala cromática (-3, -2, -1, -0,5, 0, 0,5, 1, 2 y 3°C,
con extensiones). No se fuerza que coincidan numéricamente con el mapa actual:
**el PPT no explicita la referencia climatológica de ese mapa**. La interfaz
omite esta explicación en los rótulos por preferencia de presentación;
se conserva aquí como límite de la comparación entre productos.

## Actualización y reconstrucción

Desde la raíz del proyecto:

```powershell
python -m SST.global_sst --keep-cache-on-error
python Dashboard.py
```

El actualizador descarga siempre la URL oficial vigente. Para un raster
nuevo lee sus fechas con **Tesseract OCR** (ejecutable del sistema; en Windows
también busca `C:/Program Files/Tesseract-OCR/tesseract.exe` o `TESSERACT_CMD`).
No añade una dependencia Python de OCR. El flujo automático instala el
ejecutable; el lector del dashboard no requiere OCR ni dependencias científicas.
La fecha extraída debe identificar exactamente 28 días y no ser posterior al
informe ni a la fecha de consulta. Un cambio de plantilla, OCR ambiguo,
respuesta antigua o fallo de red conserva la caché previa y emite una
advertencia; nunca cambia la etiqueta para aparentar datos más nuevos.

Si NOAA cambia la tipografía y falla OCR, un operador puede revisar el raster
original y ejecutar `--period-start AAAA-MM-DD --period-end AAAA-MM-DD`.
Esa opción declara una verificación manual; no debe usarse para adivinar fechas.
`--as-of AAAA-MM-DD` permite comprobar una fecha de corte reproducible.

Las pruebas e imágenes históricas verificadas se reutilizan por temporada,
independientemente de las fechas de la nueva imagen actual. Nunca se descargan
ni se regeneran automáticamente los mapas de 1997/98 y 1982/83 existentes.
Solo cuando falta una temporada, o procede del diseño anterior que no usaba
el máximo Niño 1+2, se construye una vez su imagen de referencia en el máximo.
Después no se recalcula ni siquiera si NOAA revisa su tabla de índices.
No se deben borrar estas pruebas para actualizar el
mapa actual. Una corrección histórica deliberada requiere revisar sus datos,
regenerar el panel explícitamente y conservar la nueva procedencia.
El comando explícito para esa revisión es
`python -m SST.global_sst --rebuild-historical-peaks`: descarga la tabla de
índices y reemplaza las dos imágenes/proofs históricos atómicamente, conservando
sin cambios el mapa actual, su PNG original y el PPT vigente.
Todos los archivos se preparan antes del reemplazo atómico con restauración
de la versión anterior ante un error. `metadata.json` contiene archivos,
SHA-256, URLs, fecha de consulta con zona horaria y métodos por panel.

`load_global_sst()` valida todos los hashes y embebe los tres PNG en el HTML.
No realiza consultas de red al abrir el dashboard ni requiere acceso al PPT.
Los NPZ permiten reconstruir los históricos con `render_historical()` sin
repetir la descarga; `current_original.png` permite reconstruir el recorte.

Pruebas: `python -m unittest tests.test_global_sst`. Incluyen preservación de
píxeles, fechas, OCR, reconstrucción numérica de ambos históricos, recorte
OPeNDAP, referencia climatológica, cache íntegra/alterada y fallo de red.
