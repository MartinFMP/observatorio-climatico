# Fuentes de GODAS

El indicador se calcula con campos numéricos de temperatura potencial de NOAA/NCEP GODAS, no con los colores de las imágenes. La sección ecuatorial del [portal ENSO de CPC](https://www.cpc.ncep.noaa.gov/products/precip/CWlink/MJO/enso.shtml) no representa por sí sola toda la región Niño 1+2. Se extrae el volumen de 10°S a 0° y 90°O a 80°O.

## Historia mensual

- [Descripción oficial de GODAS en PSL](https://psl.noaa.gov/data/gridded/data.godas.html).
- OPeNDAP anual: `https://psl.noaa.gov/thredds/dodsC/Datasets/godas/pottmp.AAAA.nc`.
- Se consulta `.dds` para conocer los meses publicados y `.ascii?pottmp[0:1:ULTIMO][0:1:25][194:1:223][270:1:279]` para descargar únicamente el volumen necesario. Las coordenadas se verifican después de descargar; los índices corresponden a centros de celdas dentro de Niño 1+2.
- Variable `pottmp`: temperatura potencial en kelvin; se convierte a °C restando 273.15. Los valores faltantes se conservan como `NaN`.
- La fecha mensual identifica el primer día del período medio. No es una observación diaria.
- Caché comprimida en `data/monthly/AAAA.npz`; metadatos y hashes en `AAAA.json`. No se descargan volúmenes globales completos.

## Actualización entre meses

- [Archivo oficial de pentadas](https://ftp.cpc.ncep.noaa.gov/godas/pentad/).
- [Descripción del período de promediado](https://ftp.cpc.ncep.noaa.gov/godas/pentad/ReadMe).
- Directorio anual `https://ftp.cpc.ncep.noaa.gov/godas/pentad/AAAA/`.
- Inventario `godas.P.AAAAMMDD.grb.inv`: se identifican los registros `POT` desde 5 hasta 303 m. HTTP `Range` descarga solamente esos registros GRIB1, y ecCodes decodifica los datos numéricos. La descarga parcial y sus límites se verifican.
- La fecha del archivo es el **último día** del promedio de cinco días. Por ejemplo, `20261002` representa del 28 de septiembre al 2 de octubre de 2026. Son pentadas, no semanas ni observaciones diarias; no se deben presentar con esos nombres.
- Caché en `data/pentad/AAAAMMDD.npz`, con coordenadas y fechas `start`/`end`; archivo JSON adjunto con procedencia y hash.
- Se validan también la fecha interna GRIB y el promedio de cinco días (`timeRangeIndicator=7`, `P1=4`, `P2=0`, unidad días y `NAve=5`). El incremento latitudinal de GRIB1 está redondeado a 0.333°. Para evitar el error acumulado de ese redondeo, la coordenada se reconstruye con sus extremos publicados (-74.5°, 64.499°) y sus 418 filas, como en PSL. Se comprueban las dimensiones, extremos y orden de barrido antes de hacerlo. Los valores permanecen en sus celdas originales; no se interpolan espacialmente.
- Las salidas de GODAS pueden tener retraso respecto de las figuras de CPC y revisarse. La descarga consulta las fechas realmente publicadas; no presume que la fecha de ejecución sea la del último dato.

## Reproducción

Desde la carpeta principal:

```powershell
python SST/descargar_godas.py
```

El primer uso descarga la historia **mensual** desde 1980 hasta el año actual, y las tres pentadas más recientes. Los años históricos quedan en caché; cada ejecución vuelve a consultar el año actual y el anterior, actualiza las últimas tres pentadas para incorporar revisiones y añade todas las pentadas nuevas del año desde la última fecha guardada. Así se conserva la historia de pentadas hacia adelante; no se presenta esa caché reciente como un archivo de pentadas completo desde 1980. `--download-only` descarga sin reconstruir índices. `--skip-pentads` permite actualizar sólo la historia mensual. Dependencias: `numpy`, `requests`, `eccodes`, `netCDF4`.

Si el servicio THREDDS de PSL está temporalmente fuera de servicio, el programa utiliza automáticamente los archivos oficiales `https://downloads.psl.noaa.gov/Datasets/godas/pottmp.AAAA.nc`; `--monthly-transport download` selecciona directamente esa alternativa. Transfiere el archivo anual completo a memoria, extrae el mismo volumen regional y conserva sólo la caché regional, con el hash de la descarga original. Consume bastante más transferencia en la primera construcción de la historia; no guarda archivos globales. El 21 de octubre de 2026 se utilizó esta alternativa tras respuestas HTTP 503 de THREDDS.

Si NOAA responde con errores, el programa informa el fallo sin fabricar datos. Los archivos de caché ya completos se mantienen. Las fórmulas del índice, climatología, interpolación vertical y limitaciones están en `METODOLOGIA.md`.
