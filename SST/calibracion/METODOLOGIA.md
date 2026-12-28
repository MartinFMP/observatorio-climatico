# Validación del Avance Subsuperficial del PPT

Consulta del 21/10/2026. La estimación de octubre continúa siendo una aproximación obtenida de colores del PPT, separada del índice regional Niño 1+2. Esta comparación no convierte una imagen en una observación mensual regional.

## Fuentes Conservadas

- [Anomalías ecuatoriales numéricas de NOAA CPC](https://ftp.cpc.ncep.noaa.gov/godas/pentad_PacEQ/GODAS_pentad_EQ_anom_2026.nc), conservadas en `fuentes/GODAS_pentad_EQ_anom_2026.nc`, con URL, fecha y hash en el JSON adjunto.
- Figura original `fuentes/ppt_subsurface_17.png`, extraída sin modificación de la misma diapositiva del [PPT semanal de NOAA](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt). El PPT original sigue en `../ppt/`.
- El [diagnóstico ENSO de agosto de 2024, figura 4](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_disc_aug2024/ensodisc.pdf) documenta referencia 1991-2020 de las pentadas para este tipo de sección. La figura 3 de ese documento es otro producto, el calor integrado 5°S-5°N; no debe atribuirse automáticamente esa banda a la figura 4.

El archivo numérico contiene 53 fechas de pentadas del 03/01 al 20/09/2026, aunque la fecha de modificación del servidor es 20/10. Se utiliza la coordenada temporal interna, nunca la fecha del servidor como fecha de observación. No contiene todavía una referencia numérica para el 15/10. No se usa septiembre como valor ejecutado de octubre.

## Comparación Coincidente

Dos paneles de la figura original permiten comparación antes de octubre:

- Entrenamiento: media de las pentadas 21/08, 26/08 y 31/08, centrada el 26/08.
- Validación reservada: media de 05/09, 10/09 y 15/09, centrada el 10/09.

La longitud es 90°O-80°O: diez celdas centradas de 270.5°E a 279.5°E. Para cada capa de 50 m se integra linealmente el perfil vertical, manteniendo el primer nodo a la superficie; se promedian tiempos con igual peso. Se comparan por separado el nodo ecuatorial 0° y, como sensibilidad, la banda 5°S-5°N con pesos coseno de latitud y medios pesos en los extremos. Se conserva soporte oceánico completo fijo en todas las fechas numéricas para cada capa. No se elige una latitud buscando el ajuste más favorable.

Los marcos originales del raster son `(72,72,545,203)` y `(72,240,545,371)`. Se aplica la misma paleta y tolerancia RGB de `digitalizar.py`, con pesos fraccionarios para bordes de 50 m. Se excluyen marco, antialiasing exterior y margen blanco derecho; la cobertura se informa en cada fila del CSV. Estas exclusiones significan que el intervalo de color describe el soporte clasificado, no constituye un intervalo de confianza de toda la región.

Los colores saturados tienen extremo abierto. Sus cotas NO son estimaciones puntuales: quedan excluidos de sesgo, MAE y RMSE. Se informa por separado su distancia al intervalo y si el dato numérico cae dentro de él.

## Resultado y Decisión

Además del recorte numérico completo se evalúa **el mismo soporte interpretable
del raster**. El campo numérico se interpola bilinealmente a los centroides
de cada fracción de píxel y se utiliza exactamente la máscara de colores
clasificados y sus pesos. Así se separa la pérdida de cobertura del error
de cuantización de colores. `matched_reference` y los campos `matched_*`
del CSV, junto con las métricas `_matched_` del JSON, corresponden a este
contraste emparejado. Las métricas sin ese sufijo comparan el recorte completo.

En el soporte emparejado y bajo la hipótesis del nodo 0°, septiembre tiene
MAE **0,132 °C**, RMSE **0,139 °C** y seis de seis referencias dentro de los
intervalos. Solo cuatro capas no saturadas entran en MAE/RMSE. Un ajuste
global de **-0,123 °C**, entrenado exclusivamente en agosto, reduce el MAE
reservado a **0,078 °C** y el RMSE a **0,115 °C**. No se aplica al avance:
la identidad de geometría y climatología sigue siendo condicional y solo
se dispone de dos fechas independientes.

La tabla siguiente corresponde al **recorte completo**, como diagnóstico
adicional de representatividad; no sustituye al contraste de soporte emparejado.

| Referencia | Validación: MAE sin ajuste | RMSE | Referencias dentro de intervalos |
| --- | ---: | ---: | ---: |
| Nodo 0°, comparación condicional | 0.139 °C | 0.144 °C | 6/6 |
| Banda 5°S-5°N, sensibilidad | 0.595 °C | 0.637 °C | 5/6 |

Hay cuatro capas con intervalos finitos y dos saturadas en cada fecha. Estos errores puntuales corresponden únicamente a las cuatro capas finitas. Entrenar un único desplazamiento con agosto da -0.108 °C para el nodo ecuatorial y reduce el MAE reservado a 0.095 °C; se registra como candidato, **sin aplicarlo**.

El NetCDF no contiene atributos de climatología ni unidades de `tempanom`, y etiqueta sus niveles como `millibar` aunque sus nodos coinciden con las profundidades GODAS. La interpretación como grados Celsius y metros es, por ello, condicional al producto GODAS. La documentación del diagnóstico ENSO apoya la referencia del tipo de figura, pero no certifica por sí sola los metadatos ausentes de este archivo. Con dos fechas, geometría no certificada independientemente y saturación, aplicar un desplazamiento fijo a octubre supondría una precisión que la validación no demuestra. Se retienen la estimación sin corrección, sus intervalos y cotas; la comparación queda disponible para auditoría.

## Reproducir

Desde la carpeta principal y con los archivos conservados:

```powershell
python -m unittest SST.test_calibrar_avance -v
python -m SST.calibrar_avance
```

La versión portable conserva la fuente NetCDF. El ZIP para GitHub conserva
el código, la figura de referencia y los resultados; omite ese binario de
21 MB porque no es necesario para generar el dashboard. Para repetir allí
el cálculo, descargue el archivo del primer enlace a
`SST/calibracion/fuentes/GODAS_pentad_EQ_anom_2026.nc` y contraste su SHA-256
con `validacion.json`. La fecha de los datos se obtiene de su coordenada
temporal interna, no de la fecha de descarga o modificación del servidor.

`comparacion.csv` contiene cada fecha, capa, soporte latitudinal, dato numérico coincidente, estimación de colores, cotas, cobertura y error. `validacion.json` contiene metadatos originales, hashes, métricas separadas y la decisión de no aplicar corrección.

Para ampliar semanalmente: conservar la nueva versión del NetCDF oficial y el PPT con sus hashes; verificar fecha interna, geometría, paleta y período de promediado; añadir fechas históricas coincidentes de entrenamiento; reservar fechas posteriores como validación. No cambiar una calibración utilizando la propia fecha reservada ni reconstruir observaciones numéricas a partir de colores. Una nueva figura requiere revisar sus marcos antes de ejecutarla: el script actual valida las dos figuras identificadas, no adivina paneles nuevos.
