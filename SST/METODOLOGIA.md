# Índice Subsuperficial de Niño 1+2

## Presentación Vigente

La serie de líneas, la tabla y la descarga Excel contienen únicamente meses
cerrados. El adelanto numérico digitalizado del PPT se retiró de la interfaz
y de `actualizar.py`; sus archivos y las pruebas se conservan como archivo.
No se incluye el valor estimado del mes abierto ni su imagen o desplegable.

El panel izquierdo reúne el gráfico de líneas y su tabla; el panel derecho
muestra primero la animación y después un localizador compacto con la zona,
las coordenadas y la profundidad como información complementaria. La secuencia usa
capturas originales de PPT NOAA desde enero. Es una comparación visual de cortes ecuatoriales, con fechas,
frecuencias, latitudes y escalas propias de cada fuente; no extiende el índice
mensual por capas. La reproducción termina en el último cuadro y ofrece Play;
el botón de descarga guarda un GIF con los mismos quince cuadros y duraciones.
Play aparece centrado sobre la imagen al detenerse y permanece oculto durante
la reproducción, incluso al pasar el cursor sobre la animación.
Ver [Animación: Fuentes y Reproducción](ANIMACION.md).

## Qué mide

Anomalía de temperatura potencial del océano, en °C, promediada en la región
Niño 1+2: 10°S-0° y 90°O-80°O. Se calculan seis capas independientes:
0-50, 50-100, 100-150, 150-200, 200-250 y 250-300 m.
Es un índice construido para este observatorio con datos NOAA GODAS;
NOAA no publica directamente esta serie por capas como un índice oficial Niño 1+2.
Temperatura potencial y temperatura in situ no son idénticas; aquí se conserva
la variable `pottmp` que distribuye GODAS.

El producto reemplaza en la interfaz el índice anterior de 0-300 m entre
180° y 100°O. Ambos índices cubren áreas diferentes y sus valores no son
intercambiables. El archivo anterior se conserva para trazabilidad.

## Fuente y cobertura

- [Página ENSO indicada por el usuario](https://www.cpc.ncep.noaa.gov/products/precip/CWlink/MJO/enso.shtml).
- [NOAA CPC GODAS](https://www.cpc.ncep.noaa.gov/products/GODAS/).
- [Distribución mensual NOAA PSL](https://psl.noaa.gov/data/gridded/data.godas.html).
- [Archivos alternativos NOAA PSL](https://downloads.psl.noaa.gov/Datasets/godas/).
- [Pentadas NOAA CPC](https://ftp.cpc.ncep.noaa.gov/godas/pentad/).

La historia mensual comienza en enero de 1980 y termina en el último mes
publicado. La sección ecuatorial de la presentación ENSO no cubre todo Niño 1+2;
por eso se utiliza el campo tridimensional, no los colores de la imagen.
La fecha interna del producto mensual representa el primer día del mes.
En las pentadas, el nombre y la fecha interna representan el último día de
un promedio de cinco días. Se conserva el intervalo completo, incluso cuando
cruza dos meses. Una pentada no se etiqueta como una semana.

## Cálculo reproducible

1. Extraer `pottmp` en las celdas con centros dentro del rectángulo Niño 1+2.
   La grilla disponible tiene 30 latitudes y 10 longitudes. Conservar los
   primeros 26 niveles: 5, 15, 25, 35, 45, 55, 65, 75, 85, 95, 105, 115,
   125, 135, 145, 155, 165, 175, 185, 195, 205, 215, 225, 238, 262 y 303 m.
2. Convertir kelvin a °C restando 273,15. Los valores ausentes y la tierra
   permanecen ausentes, nunca se convierten en cero.
3. Construir un perfil lineal entre los niveles. Entre 0 y 5 m se mantiene
   el valor de 5 m, una aproximación explícita por falta de un nodo superficial.
   Integrar exactamente este perfil por cada intervalo de 50 m y dividir por
   50 m. El nodo de 303 m permite interpolar hasta 300 m sin extrapolación inferior.
   No se utiliza la media simple de niveles, porque su separación no es uniforme.
4. Para cada capa fijar la máscara oceánica a las celdas con todos los nodos
   necesarios válidos durante los 360 meses de 1991-2020. La costa y el fondo
   pueden reducir el área válida de las capas profundas. El número de celdas
   queda registrado por capa. Esta máscara se mantiene igual para toda la serie.
5. Promediar espacialmente con pesos proporcionales a cos(latitud), adecuados
   a la grilla regular de la región. Si falta una celda activa en un período,
   ese período queda sin índice; no se cambia silenciosamente el área de comparación.
6. Para cada mes calendario calcular la media de sus 30 valores de 1991-2020.
   Exigir los 30 años completos. Anomalía = temperatura de la capa - referencia
   del mismo mes. Las referencias se calculan por separado para cada capa.
7. Las pentadas utilizan la misma máscara y ponderación. Su referencia se
   interpola linealmente entre los puntos medios de los meses de la climatología
   1991-2020. Por ello no reproduce exactamente las anomalías de la figura CPC,
   que puede usar otra región, otra climatología y otro procesamiento.

Los meses cerrados y las pentadas se guardan separados. Una pentada de octubre
no se utiliza para inventar un promedio mensual de octubre. Tampoco se infieren
observaciones diarias ni semanas de estos datos.

## Archivos

- `descargar_godas.py`: descarga, validación, recorte y procedencia.
- `indice.py`: integración vertical, máscara fija, climatología e índices.
- `cargar.py`: adaptador sin acceso a red para generar el dashboard.
- `actualizar.py`: consulta semanal y regeneración opcional del HTML.
- `data/monthly/*.npz`: recortes numéricos mensuales por año, en °C.
- `data/pentad/*.npz`: recortes numéricos de las pentadas descargadas.
- `data/**/*.json`: URL, consulta real y hashes del archivo fuente y del recorte.
- `historia_subsuperficial.csv`: tabla larga mensual con temperatura, referencia,
  anomalía, límites de profundidad y número de celdas oceánicas.
- `historia_subsuperficial.dta`: la misma historia para Stata, con fecha mensual
  `month` en formato `%tm`, valores sin redondear y faltantes nativos de Stata.
- `indice_subsuperficial.json`: base lista para el dashboard, con las seis capas.

La fecha de consulta procede de las descargas efectivas, no de la generación
del HTML. GODAS es un análisis que asimila observaciones, no una medición directa
continua de toda la región. Los archivos operativos pueden revisarse.

## Actualizar cada semana

Desde la carpeta principal, instalar una vez las dependencias del preparador:

```powershell
python -m pip install -r SST/requirements.txt
```

Primera construcción o recuperación completa:

```powershell
python SST/descargar_godas.py
```

Consulta semanal y actualización de ambas páginas locales:

```powershell
python SST/actualizar.py --dashboard
```

Se reutilizan los años históricos descargados y se revisan los años actual
y anterior. Se incorporan nuevas pentadas publicadas; consultar cada semana
no garantiza que NOAA publique una nueva pentada esa semana. Para recuperar
una revisión antigua, volver a descargar el año correspondiente con la opción
de actualización del descargador o retirar únicamente su recorte de la caché.
No se deben mezclar versiones de la grilla ni cambiar la climatología sin
regenerar toda la base.

Si NOAA falla, la base validada anterior y el HTML anterior permanecen disponibles.
En una ejecución automatizada, `--keep-cache-on-error` permite continuar con
esa base; el error queda registrado y no se cambia su fecha de consulta.
La preparación del archivo no publica cambios en GitHub por sí sola.

## Verificación

```powershell
python -m unittest discover -s tests -p test_sst_index.py -v
python -m unittest discover -s tests -p test_sst_update.py -v
python -m unittest discover -s SST -p test_descargar_godas.py -v
node --test tests/test_subsurface_layers.cjs
```

Las pruebas comprueban la integral de un perfil conocido, pesos espaciales,
datos ausentes, máscara fija, referencias de 30 años, fechas únicas, generación
CSV/JSON, adaptación al dashboard y selección de las seis profundidades.
La construcción de la primera versión siguió pruebas RED antes del cálculo
y del descargador. Cobertura de líneas medida: cálculo 96 %, adaptador 86 %,
actualización 98 % y descargador 82 %. La prueba de una caché alterada confirma
que se rechaza el origen y se conserva el índice validado anterior.

Construcción inicial verificada el 21/10/2026: 47 archivos anuales, 561 meses
desde enero de 1980 hasta septiembre de 2026, 3.366 filas mensuales en la tabla
larga y 282 celdas oceánicas válidas en cada capa. La media de las anomalías
de cada mes calendario dentro de 1991-2020 es cero dentro de 1e-10 °C.
La última pentada disponible en esa consulta fue 28/09-02/10/2026. Estas son
las características de la construcción inicial; las fechas vigentes se leen
del JSON y de los metadatos de las nuevas consultas.

## Avance Aproximado del Corte Ecuatorial a Partir del PPT

Por elección expresa del usuario se añade una estimación numérica independiente
del corte ecuatorial del [PPT semanal de NOAA](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt).
No se incorpora a la historia mensual regional de Niño 1+2 ni a su descarga Excel.
El enlace «Datos Mensuales: NOAA GODAS *» abre las visualizaciones mensuales de
NOAA con referencia 1991-2020. Su nota identifica el índice como un cálculo
propio y conserva un enlace secundario al archivo numérico anual `pottmp.AAAA.nc`
de NOAA PSL. El avance tiene su propio enlace al PPT.

La primera figura verificada es la diapositiva 12 de la edición del 19/10/2026,
con una pentada centrada el 15/10/2026. El PPT contiene un raster, sin una tabla
de valores subsuperficiales. Se preservan el PPT y su PNG original sin modificar,
junto con hashes y la fecha real de consulta, en `ppt/`. El valor numérico es
una digitalización aproximada del tramo 90°O-80°O, por las mismas seis capas
de 50 m. El corte no cubre el área 10°S-0° del índice regional. Tampoco se
homologa su climatología a 1991-2020: la diapositiva no especifica esa referencia.

`digitalizar.py` calibra los límites del gráfico y su leyenda RGB. Pondera
los píxeles por su área, incluyendo fracciones en los bordes de cada capa y
del recorte longitudinal. Para colores con dos límites finitos se emplea
el punto medio del intervalo; también se guardan las medias ponderadas de
sus límites inferior y superior. Los intervalos cromáticos no son intervalos
de confianza ni incluyen el error de digitalización.

El blanco interior es el intervalo central -0,5 a +0,5 °C. Se excluyen el margen
blanco exterior, el marco y los píxeles cuyo color no puede clasificarse con
la tolerancia documentada. No se les asigna cero. La cobertura resultante es
aproximadamente 77-84 % del rectángulo solicitado. El valor y sus límites se
refieren únicamente a esos píxeles clasificados; no son límites del recorte
completo ni de la región Niño 1+2.

Un color saturado por encima de 8 °C deja sin cota superior finita la media
del tramo clasificado: se publica su límite inferior, con `≥`. La saturación
negativa produce una cota superior, con `≤`; si hay ambos extremos abiertos,
el valor queda no identificable. No se inventa un punto medio para una escala
abierta. En la primera figura, las capas 0-50, 50-100 y 100-150 m tienen
cotas inferiores; las tres capas profundas tienen estimaciones por puntos medios.

Archivos reproducibles: `ppt/estimacion_corte.json` incluye paleta, calibración,
cobertura, saturación y procedencia; `ppt/estimacion_corte.csv` contiene las seis
capas. La interfaz muestra la capa elegida en un panel separado, con el símbolo
de aproximación o cota y la figura original desplegable.

La consulta semanal descarga de nuevo el PPT e intenta reconstruir el avance.
Una imagen nueva requiere verificar su fecha y revisar ejes, márgenes y paleta
antes de actualizar la calibración de `digitalizar.py`; no se aplica a ciegas
la calibración anterior. La fecha leída visualmente se proporciona mediante
`python SST/actualizar.py --dashboard --ppt-pentad-center YYYY-MM-DD`.
Si la imagen o fecha no coincide con la estimación almacenada, esa estimación
no se muestra. Un fallo del PPT se registra sin descartar los datos numéricos
mensuales válidos.

Pruebas adicionales: `SST/test_presentacion.py`, `SST/test_digitalizar.py` y
`tests/test_sst_ppt_adapter.py`. Verifican extracción y procedencia del raster,
rollback de archivos, medias analíticas de colores, intervalos abiertos,
cobertura y rechazo de estimaciones pertenecientes a otra imagen o fecha.
La cobertura medida de los módulos de presentación y digitalización es 89 %
y 94 %, respectivamente. Nueve pruebas de navegador y cinco móviles verifican
el avance separado, las seis capas, los enlaces y los cambios de pantalla.
Las cotas se muestran a dos decimales redondeando hacia fuera: hacia abajo
para un límite inferior y hacia arriba para un límite superior.

## Contraste con Períodos Numéricos Coincidentes

`calibrar_avance.py` compara dos paneles históricos del mismo PPT contra
anomalías ecuatoriales numéricas de NOAA: 26/08/2026 para proponer un ajuste
y 10/09/2026 como fecha reservada de validación. Cada panel corresponde a
tres pentadas; no se compara una pentada con un mes ni Niño 1+2 con otro corte.
Se informan por separado el nodo 0° como hipótesis condicional y la sensibilidad
a promediar 5°S-5°N. La geometría exacta y la climatología del NetCDF no están
certificadas por sus atributos; por eso no se impone una corrección al avance.

El contraste principal interpola el campo numérico a los mismos píxeles
clasificados, con sus pesos fraccionarios. En septiembre, cuatro capas sin
saturación presentan MAE 0,132 °C y RMSE 0,139 °C; las seis referencias están
dentro de los intervalos de color. Un desplazamiento entrenado solo con agosto,
-0,123 °C, reduce el MAE reservado a 0,078 °C. Es un resultado exploratorio con
solo dos fechas, no una calibración validada para octubre.

El detalle reproducible y sus limitaciones están en
[`calibracion/METODOLOGIA.md`](calibracion/METODOLOGIA.md), junto con
`comparacion.csv`, `validacion.json` y las fuentes conservadas. El dashboard
muestra una tabla desplegable «Ver Contraste con Datos Numéricos» para revisar
las seis capas, los valores coincidentes y los errores, conservando el avance
original y sus cotas.

## Hora de Consulta Conjunta

`python -m SST.consulta` comprueba por HTTP HEAD los tres enlaces publicados:
los análisis mensuales visuales GODAS, el NetCDF mensual del último año de la
base y el PPT oficial. Solo después de tres respuestas 200 guarda
`ppt/consulta_conjunta.json`, con una hora común en UTC, las horas individuales,
URLs, estado y cabeceras HTTP disponibles. La interfaz convierte esa hora a
America/New_York. Es una consulta de disponibilidad y metadatos de los enlaces;
no equivale a descargar nuevamente sus datos ni certifica que su contenido
haya permanecido idéntico.

El manifiesto incluye los SHA-256 de la base mensual y del PPT conservados.
Si cambia cualquiera de esos insumos, el adaptador deja de mostrar la hora
conjunta hasta repetir la comprobación. Nunca sustituye los `retrieved_at`
originales de las descargas. Un fallo de red conserva el manifiesto anterior,
cuya fecha sigue siendo la de su comprobación real, y no altera la base.
La actualización semanal ejecuta la comprobación después de construir la base
y antes de generar HTML: `python SST/actualizar.py --dashboard`. Si falla esta
consulta opcional, registra una advertencia y conserva la actualización mensual
válida. `python -m SST.consulta` permite repetir solo la comprobación.


### Archivo: Adelanto Retirado de la Tabla y el Gráfico

El comportamiento siguiente corresponde a una versión anterior y ya no se muestra.

La columna del mes con asterisco (por ejemplo, Oct*) contiene la aproximación
del corte ecuatorial del PPT. El gráfico la conecta mediante un tramo
discontinuo y un marcador, con una sola leyenda para la temporada. No se
incorpora a los registros mensuales de Niño 1+2. Las cotas conservan el signo
≥ o ≤ y se redondean hacia fuera. En Excel se exporta como una serie
separada identificada como aproximación. Ver Imagen abre la figura original
en una ventana superpuesta, junto con el contraste metodológico.
