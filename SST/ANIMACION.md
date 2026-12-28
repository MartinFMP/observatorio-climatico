# Animación de las Presentaciones Semanales NOAA

La película muestra exclusivamente capturas de la diapositiva **Sub-Surface Temperature Departures in the Equatorial Pacific** de los PPT semanales NOAA. No se mezclan figuras de las discusiones mensuales ni un promedio GODAS mensual para enero. Las tablas y las líneas numéricas de Niño 1+2 contienen solamente meses cerrados; estas imágenes no alimentan ningún adelanto numérico.

## Fuentes y Fechas

El [PPT semanal original NOAA](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt) se sobrescribe al actualizarse. Se recuperaron siete copias históricas de ese mismo archivo mediante Internet Archive, conservando los bytes originales del PPT. El manifiesto `SST/animacion/animation.json` guarda para cada fuente la URL original NOAA, la URL de recuperación, el sello del archivo y el SHA-256. Las copias del 19 y 26 de octubre se conservan con los bytes originales publicados por NOAA; la vigente procede de `SST/ppt`.

Los sellos de archivo son `20260216072745`, `20260426215506`, `20260520131739`, `20260716183505`, `20260810104655`, `20260903053800` y `20261004123828`. Ejemplo reproducible: [PPT del 9 de febrero, archivado el 16 de febrero](https://web.archive.org/web/20260216072745id_/https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt). La fecha del archivo es diferente de la fecha de edición y de la fecha del dato representado; las tres quedan separadas en los metadatos.

La selección tiene 17 cuadros desde **13/01/2026 hasta 25/10/2026**. Las fechas se leyeron directamente de los PNG incrustados y se vincularon a los PPT verificados por hash. Enero, marzo, junio y el 10 de octubre se recuperan de los paneles históricos de las propias diapositivas: son **promedios de tres pentadas**, identificados en el título original y en el control de fecha. Los demás cuadros son pentadas. No es una secuencia semanal continua, ni se interpolan fechas ausentes.

## Captura y Formato

Se extraen los PNG originales de los PPT binarios usando `olefile`. Cada cuadro mide **618 x 250 píxeles**. Los paneles recientes se recortan únicamente para quitar el espacio blanco inferior. Los históricos reubican los píxeles originales de título, fecha, ejes y gráfico en el mismo lienzo, conservando el gráfico completo, sin recalcular colores ni dibujar ejes sustitutos. La leyenda original completa se conserva; en el cuadro histórico del 10 de octubre se reduce verticalmente para que entre completa, registrado como `legend_resized: true`.

El estilo original de NOAA es uniforme, pero sus propias escalas de color cambian en los PPT más recientes. No se modifica esa escala para aparentar equivalencia. La referencia climatológica no está certificada en estos rasters y queda `null`; no se asigna por analogía con otros productos. Son cortes ecuatoriales cualitativos, diferentes del promedio espacial numérico de Niño 1+2.

## Reproducción y Actualización

```powershell
python -m unittest SST.test_animacion -v
python -m SST.animacion --keep-cache-on-error
```

El segundo comando reconstruye la película sin Internet a partir de los diez PPT `enso_*.ppt` guardados en `SST/animacion`. Requiere Pillow y olefile para construirla. Mostrar el caché en el dashboard solamente requiere la biblioteca estándar de Python. El cargador comprueba los hashes de todos los originales antes de incorporar las imágenes.

Para incorporar un nuevo PPT: conservar primero los bytes originales, extraer y revisar visualmente la diapositiva, comprobar la fecha del dato en el raster y añadir el archivo, su hash y su selección a `SST/animacion_archivo.py`. Las listas son explícitas: un archivo o una plantilla nuevos requieren revisión y no se incorporan por inferencia de fecha. Un cambio sin verificar falla y conserva el caché anterior. El procedimiento general de descarga del PPT vigente está en `SST.presentacion`.

La opción `--native-gif` sigue disponible para diagnosticar el GIF reciente NOAA, pero sustituye el caché y no es la actualización normal de esta película histórica. El reproductor recorre la selección una vez, se detiene en el último cuadro y permite reiniciar con Play.

## Globo Geográfico Complementario

El localizador de Subsuperficial usa el contorno terrestre **Natural Earth 1:110m Land**, de dominio público: [GeoJSON original del repositorio de Natural Earth](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_land.geojson), [condiciones de uso](https://www.naturalearthdata.com/about/terms-of-use/). La copia sin cambios está en `assets/world_land.json`; su URL, fecha de descarga y SHA-256 están en `assets/world_land.source.json`. No es una imagen NOAA ni una fuente de temperatura.

`assets/subsurface_globe.js` rasteriza esos polígonos y muestra una proyección ortográfica de la esfera con iluminación ilustrativa. La geometría es geográfica; la sombra da volumen y no representa relieve ni iluminación solar observada. La región Niño 1+2 se dibuja en sus coordenadas reales (90°O-80°O, 10°S-0°); la etiqueta conserva la profundidad seleccionada. El mismo localizador se usa en ATSM y nivel de TSM: Niño 3.4 ocupa 170°O-120°O, 5°S-5°N; Paita se marca como punto aproximado en 81.1°O, 5.1°S. Los títulos y coordenadas se muestran debajo del globo. Se puede girar con arrastre o flechas y restablecer con el botón correspondiente a cada región. No tiene giro automático, red ni temporizadores persistentes. La interacción táctil se limita al lienzo y permite desplazar la página por fuera del globo.

Actualizaci?n del 26/10/2026: pentada centrada en el 20/10/2026, le?da directamente en el raster del PPT del 26/10. La plantilla conserva dos paneles hist?ricos y la pentada vigente al final; el extractor admite las plantillas verificadas con tres o cuatro referencias de imagen y rechaza otras. El cuadro a?adido conserva el lienzo 618 x 250 y no modifica el ?ndice mensual num?rico. GODAS sigue publicado hasta septiembre de 2026 (metadatos HTTP sin cambios desde el 16/10).

PPT 02/11/2026: pentada centrada en 25/10/2026 verificada en el raster original; SHA-256 2809b6775a80a4281c00c11f41c8a607cd40315cffd388bc7db3caf03a50c212. Se conserva el formato 618 x 250 y el archivo original en enso_20261102.ppt.
