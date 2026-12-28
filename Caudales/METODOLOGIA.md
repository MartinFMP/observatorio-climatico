# Caudales y % del Umbral Rojo

Este directorio contiene la base local que consume el dashboard y el código para repetir la consulta entre sesiones. Las fuentes son públicas y oficiales de SENAMHI PHISIS. La cobertura comprende 22 estaciones de los ríos de la costa peruana, desde Tumbes hasta Sama. El catálogo ampliado y las referencias oficiales de antecedentes de desborde están en `catalogo_costero.json`. Una fila sin caudal no significa caudal cero.

## Vista de Actualidad

El dashboard muestra un mapa vectorial local del Perú con límites Natural Earth, departamentos de una fuente oficial y trayectorias de los 22 ríos de ANA DCERH. El selector Región ofrece Costa Norte (Tumbes, Piura, Lambayeque y La Libertad), Costa Centro (Áncash, Lima, Callao e Ica) y Costa Sur (Arequipa, Moquegua y Tacna); la vista inicial es Costa Norte. Cada zona muestra solo sus estaciones, con los mismos números globales 1-22. Al cambiar de zona se conserva la ficha si pertenece a ella o se abre la primera estación de la zona. Los números y el selector de ríos abren una ficha con dona, caudal, capacidad de referencia, departamento, estación y fecha efectiva. Se muestran caudales y capacidades redondeados a enteros; el porcentaje se presenta con un decimal, conservando la precisión original en la base. El botón SENAMHI abre la fuente. Capacidad identifica el umbral rojo oficial de referencia; no es la capacidad física del río. La hora de Caudal a las XX hrs. corresponde a Perú. No se inventa una coordenada ni un caudal ausente; Ñácara dispone de un marcador con coordenadas de metadatos atribuidos a SENAMHI y el mismo código 47E0415A, conservados y validados en Geografía. Las fuentes cartográficas y su reproducción están en [Geografía](geografia/METODOLOGIA.md).

Los promedios diarios, cuando son el único dato disponible, se identifican como tales. Las series horarias, los archivos mensuales y sus fuentes permanecen en este directorio para reproducción; ya no se muestran ni se consultan mensualmente en el flujo automático. El HTML incorpora solo las últimas observaciones, sin las series históricas.

## Repetir la actualización

Desde la raíz del proyecto, con Python 3 y `requests` instalado:

```powershell
python -m Caudales.actualizar
python Dashboard.py
```

Para una actualización automatizada que conserve una base válida si el servidor falla:

```powershell
python -m Caudales.actualizar --keep-cache-on-error
```

No se cambia la fecha de una base conservada. El constructor del dashboard solo llama a `load_caudales()` y lee el archivo local; no consulta internet. No requiere credenciales.

## Archivos

- `datos.json`: base normalizada, coordenadas, caudal, umbral, porcentaje, fecha efectiva de cada dato, tipo de medida y advertencias.
- `actualizar.py`: consulta, extracción de JSON sin ejecutar JavaScript, validación y escritura atómica de la base.
- `fuentes/`: respuestas originales del reporte diario, catálogo del mapa y páginas de gráficos horarios. Cada archivo está identificado con URL, parámetros, SHA-256 y fecha real de consulta en `datos.json`.
- `test_actualizar.py`: validación de unidades, faltantes, fechas futuras, porcentaje y conservación de la base ante fallos.

## Fuentes verificables

1. Portal de monitoreo: https://www.senamhi.gob.pe/?p=monitoreo-hidrologico
2. Reporte diario visible: https://www.senamhi.gob.pe/servicios/main.php?p=monitoreo-informacion-diaria
3. La página anterior usa `POST https://www.senamhi.gob.pe/servicios/include/ajax-informacion-diaria.php`, con `fecha=AAAA-MM-DD` y `hora=HH:00`. Devuelve estación, río, unidad, dato del día, tendencia y umbral rojo. La consulta usa la fecha/hora de Perú, UTC-5.
4. El mapa https://www.senamhi.gob.pe/mapas/mapa-monitoreohidro/mapa-monitoreo.php contiene `listaMonitoreo`: códigos y coordenadas de las estaciones.
5. Al abrir una estación, el mapa usa `https://www.senamhi.gob.pe/mapas/mapa-monitoreohidro/include/mnt-grafica-new.php?id=CODIGO&fecha_hora=AAAA-MM-DD+HH:00:00&variable=CAUDAL&variable_opcion=C`. El objeto JSON `var data` contiene pares fecha/caudal y umbrales amarillo, naranja y rojo. Se conserva esa página, sin modificar los datos originales.

Los endpoints se identificaron en los JavaScript públicos del mapa y del reporte diario. No son una API contractual: si SENAMHI cambia su estructura, se deben revisar el parser y las fuentes antes de actualizar.

## Fecha y tipo del dato

Se prioriza el **último caudal horario válido** publicado por el gráfico, no la media diaria del reporte. La consulta `fecha_hora` se envía en UTC, como hace el mapa oficial. PHISIS resta cinco horas y produce timestamps de gráfico que codifican la hora de pared peruana como si fuera UTC; su CSV incluso agrega el texto `GMT`. El parser restaura `-05:00` a esa hora de pared. Se comprobó con El Tigre: la capa oficial WFS tiene `2026-10-21T20:00:00Z` y el gráfico/entrada oculta muestran `2026-10-21 15:00:00`; representan el mismo instante. No se utiliza la etiqueta GMT del CSV para desplazar nuevamente la fecha. Se descartan puntos posteriores a la consulta real.

Si no hay gráfico horario pero sí valor válido en el reporte diario, se conserva como `aggregation=daily_mean`, `time_precision=day`, con el rótulo **Promedio Diario al Corte**. El reporte no proporciona el instante de la última medición que intervino en esa media: se guarda solo la fecha, sin inventar hora. La tendencia publicada es respecto a la media del día anterior, aunque la tarjeta muestre un último dato horario; `tendency_basis` lo indica explícitamente.

## Fórmula y categorías

`percent = 100 * flow / red_threshold`

Para repetir solamente el cálculo sin consultar internet, desde la raíz:

```powershell
python -c "import json; d=json.load(open('Caudales/datos.json',encoding='utf-8')); print(*[(s['river'], None if s['flow'] is None or not s['red_threshold'] else 100*s['flow']/s['red_threshold']) for s in d['stations']],sep='\n')"
```

Se conservan todos los decimales en la base; el dashboard presenta el porcentaje
con un decimal y el caudal y la capacidad con números enteros. `0` es una observación válida y `null` es
ausencia de información. La base incluye el último dato y una serie horaria
con toda la ventana realmente publicada, sin reconstruir meses no observados.

## Serie Temporal del % del Umbral Rojo

Cada estación contiene `series`, una lista ordenada por `observed_at` con
`flow`, `red_threshold` y `percent`. Cada porcentaje usa el caudal y el umbral
rojo publicados para **la misma hora de la misma estación**. No se aplica el
umbral actual a toda la historia ni se rellena un umbral ausente con otro día.
Los puntos con fecha válida pero caudal inválido conservan `flow=null` y
`percent=null`, para mostrar un corte de la serie. Si falta el umbral, se
conserva el caudal pero el porcentaje queda `null`. No se interpolan horas ni
se incorporan medias diarias de respaldo a la serie horaria.

La ventana inicial verificada va del **18/10/2026 a las 06:00 al 21/10/2026**,
hora peruana UTC-5: Tumbes, Chancay-Lambayeque y Chicama terminan a las 15:00
(82 puntos cada uno); Chira termina a las 16:00 (83 puntos) y Jequetepeque a
las 16:00 (77 puntos). Piura y La Leche no tienen una serie de caudal válida.
Esos conteos corresponden a puntos publicados y pueden incluir faltantes;
no representan una cobertura continua garantizada.

Cada actualización combina la ventana nueva con los puntos anteriores:
conserva las horas más antiguas y, si SENAMHI revisa una hora ya existente,
usa la versión nueva para ese instante. `series_sources` registra las fuentes
originales de cada estación; `sources` conserva también los lotes anteriores.
Los archivos originales no se sobrescriben: se guardan bajo un directorio
de lote con fecha UTC y su SHA-256. Así puede reconstruirse y auditarse la
historia conservada. No se inventa historia anterior a la publicación guardada.

Para recalcularla sin internet, verificando los hashes originales y
manteniendo la fecha real de consulta:

```powershell
python -m Caudales.actualizar --rebuild-cache
```

El comando no descarga nada ni adelanta `retrieved_at`. Falla ante un hash
incorrecto, una estación incompatible o una base inválida. `load_caudales`
comprueba orden único, fechas no futuras, valores finitos y la identidad
`percent=100*flow/red_threshold` de cada punto antes de entregar la base.

Numerador y denominador deben ser caudales en `m3/s` de la misma estación. El resultado puede superar 100%. No es porcentaje de llenado del río ni una predicción del momento de desborde. Un caudal sobre el promedio no implica peligro de desborde.

Los umbrales amarillo, naranja y rojo se leen de la misma serie oficial para la hora del caudal. Las categorías se calculan por comparación con esos umbrales, sin crear porcentajes propios para amarillo/naranja. No equivalen a un aviso hidrológico vigente emitido por SENAMHI. El gráfico registra la hora del dato, no la hora de inicio de un aviso.

`-999`, valores negativos, no finitos y umbrales nulos/cero se convierten a `null`. Los datos de nivel (`m` o `m.s.n.m`) nunca se convierten a caudal ni a porcentaje de umbral: las alturas usan referencias locales y una división simple no mide llenado.

## Cobertura y límites iniciales

### Auditoría de Identidad de las Estaciones (22/10/2026)

Se cotejaron los 22 códigos con las respuestas originales SENAMHI conservadas
en `fuentes/`: 21 aparecen en `listaMonitoreo`, con nombres coincidentes; Puente
Ñácara (47E0415A) aparece en el reporte diario y sus coordenadas están sustentadas
por los metadatos SENAMHI descritos en Geografía. Los 20 registros con caudal
tienen un gráfico original cuyo código, estación, río y unidad (`m3/s`, `CAUDAL`)
coinciden con la ficha. Condorcerro y La Pascana están en el mapa y el gráfico
aunque no aparezcan en el último reporte diario. Ausencia del reporte diario no
equivale a inexistencia de una estación.

**La Leche es el río; Puchaca es el nombre de la estación (106138).** Está en
el mapa original, en -6.37353, -79.46673. Además, el
[aviso oficial de SENAMHI para Puchaca](https://www.senamhi.gob.pe/servicios/?ca=58373&ce=106138&p=avisos-detalle-hidrologicos)
identifica expresamente río, estación y código. Ese aviso es histórico
(28/03/2025): verifica identidad y tipo de medición, pero no se reutiliza como
un dato actual. Publica **nivel de agua**, no caudal; la ficha conserva
«Sin Información Disponible» y no calcula porcentaje. El botón SENAMHI de esa
ficha abre la evidencia de la estación en lugar del reporte diario genérico
que no la incluye. No se ha eliminado una estación real ni convertido nivel
en caudal.

Puchaca (La Leche) publica nivel, por lo que se conserva en el catálogo/mapa como **Sin Información Disponible**. Puente Ñácara (Piura) puede no tener un caudal disponible en el reporte ni estar en el catálogo activo; se conserva la fila sin dato y no se inventan coordenadas. Los otros ríos muestran los datos efectivamente obtenidos, con su propia fecha. La vista mensual usa el archivo publicado y las ventanas históricas verificadas que se describen a continuación.

## Máximos Mensuales como % del Umbral Rojo

El archivo histórico se conserva fuera de la vista de actualidad. `mensual.py`
construye `mensuales.json` para análisis y reproducción, sin incorporarlo al HTML.
Las fuentes conservadas distinguen:

- **Máximo instantáneo mensual publicado:** El Tigre, 1979-2018, 480 meses y
  470 valores. La tabla está en el Anexo E, página 171, de la tesis de Prado
  Trujillano (2019), que reproduce información del Ministerio de Agricultura y
  Riego / Proyecto Especial Puyango Tumbes. El PDF original, la página renderizada,
  el texto y sus metadatos están en `fuentes/historicas/`; el CSV está en
  `historia/tumbes_maximos_mensuales.csv`. Se preservan diez faltantes:
  noviembre-diciembre de 1995 y enero-agosto de 1997. Los 40 máximos anuales
  publicados coinciden con el máximo de sus meses disponibles.
- **Máximo de observaciones horarias:** para Tumbes, Chira, Chancay-Lambayeque,
  Jequetepeque y Chicama, enero-octubre de 2026. Se consultaron 493 ventanas
  oficiales de aproximadamente 84 horas, con paso de 72 horas y solapamiento.
  `fuentes/mensuales/` conserva el HTML y los metadatos de cada consulta con SHA.
  Un pico entre lecturas puede no quedar registrado; esta métrica se identifica
  separadamente del máximo instantáneo publicado.

El enlace del archivo antiguo con El Tigre moderno se basa en río, nombre y
coordenadas históricas aproximadas. La fuente no informa código histórico ni
permite afirmar continuidad de instrumentos, datum, sección o curva de gasto.
No se agregó Puente Sánchez Cerro a Ñácara: son estaciones distintas y no se
dispone de un umbral rojo verificable para la primera.

La fórmula de la **vista mensual** es:

`porcentaje_mes = 100 * max_flow_mes / red_threshold_reference`

La referencia es el umbral actual documentado para la misma estación, con su
fecha y fuente explícitas. Se aplica como comparación común a todos los meses;
no se afirma que ese umbral estuviera vigente en 1983 o en los demás años.
Esta normalización mensual es distinta de la vista horaria, que conserva el
umbral que aparece asociado a cada lectura en su fuente.

Para registros horarios se usa calendario peruano UTC-5. Los meses cerrados
consideran todas las posiciones horarias del mes; en el mes en curso se
consideran las horas de observación hasta el corte real, incluida una lectura
HH:00 ya publicada aunque aún no haya transcurrido la hora siguiente.
`observations / expected_observations` documenta la cobertura. Solo una cobertura
horaria completa puede tener estado `complete`; las demás tienen `partial`,
el mes en curso `provisional`, y la ausencia total `missing`. El archivo impreso
usa `published` y no recibe un asterisco de cobertura parcial. Los faltantes
permanecen vacíos. En la vista, los parciales son discontinuos y llevan *.

Actualizar fuentes faltantes y reconstruir:

```powershell
python -m Caudales.actualizar --keep-cache-on-error
python -m Caudales.mensual --actualizar --keep-cache-on-error
python Dashboard.py
```

Recalcular sin internet desde las respuestas conservadas:

```powershell
python -m Caudales.mensual
```

El módulo reutiliza ventanas cerradas guardadas y verifica hashes. Las revisiones
guardan nuevas respuestas con nombres basados en el hash, conservando las
anteriores. La fecha de consulta corresponde a las fuentes, no al instante de
reconstrucción. La tabla derivada está en
`historia/maximos_horarios_mensuales.csv`. Para reproducir la transcripción del
PDF se necesita PyMuPDF y se ejecuta `python -m Caudales.archivo_tumbes`;
el constructor habitual solo lee el CSV y no requiere esa dependencia.

Pruebas adicionales:

```powershell
python -m unittest Caudales.test_mensual Caudales.test_archivo_tumbes -v
python -m unittest discover -s tests -p test_caudales_monthly_browser.py -v
```

Los caudales operativos de SENAMHI son información casi en tiempo real, sujeta a revisión y validación. El dashboard es de seguimiento; para decisiones de emergencia deben consultarse los avisos oficiales.

## Continuar en otra sesión

El constructor `Dashboard.py` importa `load_caudales` de `Caudales/actualizar.py`.
La interfaz está en `assets/caudales.js` y `assets/caudales.css`; incluye
Departamento, Río y Estación, tarjeta de porcentaje, mapa esquemático seleccionable
y tabla resumen adaptable. La actualización diaria del workflow consulta este
módulo y conserva la base y las fuentes anteriores en caché si falla SENAMHI.
La versión portable y `publicacion_github.zip` incluyen este directorio y las
respuestas originales `.json` y `.html`, que pueden cotejarse con sus hashes.

Validación local:

```powershell
python -m unittest Caudales.test_actualizar -v
node --test tests/test_caudales.cjs
python -m unittest discover -s tests -p test_caudales_browser.py -v
```

Para sincronizar los HTML y preparar los archivos para traslado después de construir:

```powershell
Copy-Item -LiteralPath Dashboard.html -Destination index.html
python preparar_carpeta_portable.py
python preparar_github.py
```

## Auditoría Viva del 27/10/2026 a las 14:03 h de Perú

Consulta de datos: `2026-10-27T19:03:40.491916+00:00` (27/10/2026 15:03 h de Nueva York). Evidencia por estación en `auditoria_estaciones.json`. Se verificaron los SHA-256 de las 203 respuestas originales. **20 estaciones con caudal, 1 con nivel de agua y 1 sin medición disponible**. Identidades (código/nombre/río), unidades, variables, últimos valores, fechas y umbrales cotejados contra los 21 gráficos originales con datos. Advertencias: [].

| Río | Estación | Código | Variable | Valor | Unidad | Umbral rojo | Fecha y hora de Perú | Estado |
| --- | --- | --- | --- | ---: | --- | ---: | --- | --- |
| Tumbes | El Tigre | 4724A3F6 | CAUDAL | 194.7006 | m³/s | 1000 | 2026-10-27 13:00:00 | Verificado |
| Chira | El Ciruelo | 47E9177A | CAUDAL | 73.2981 | m³/s | 1000 | 2026-10-27 13:00:00 | Verificado |
| Piura | Puente Ñácara | 47E0415A | - | - | - | 1100 | - | Sin dato |
| La Leche | Puchaca | 106138 | NIVEL | 2.38 | m | 3.7 | 2026-10-27 10:00:00 | Verificado |
| Chancay-Lambayeque | Cirato | 4724D566 | CAUDAL | 30.6128 | m³/s | 283.042 | 2026-10-27 13:00:00 | Verificado |
| Jequetepeque | Yonan Gore | 4726E508 | CAUDAL | 4.5911 | m³/s | 300 | 2026-10-27 14:00:00 | Verificado |
| Chicama | Salinar | 211001 | CAUDAL | 2.7134 | m³/s | 340 | 2026-10-27 13:00:00 | Verificado |
| Santa | Condorcerro | 211408 | CAUDAL | 91.0964 | m³/s | 635 | 2026-10-27 13:00:00 | Verificado |
| Huaura | Sayán | 4724966C | CAUDAL | 10.6546 | m³/s | 75 | 2026-10-27 13:00:00 | Verificado |
| Chancay-Huaral | Santo Domingo | 202701 | CAUDAL | 7.0917 | m³/s | 140 | 2026-10-27 10:00:00 | Verificado |
| Chillón | Obrajillo | 47E9F488 | CAUDAL | 2.0619 | m³/s | 27.45 | 2026-10-27 13:00:00 | Verificado |
| Rímac | Chosica | 47278214 | CAUDAL | 24.6191 | m³/s | 120 | 2026-10-27 13:00:00 | Verificado |
| Lurín | Antapucro | 212700 | CAUDAL | 0.5114 | m³/s | 70 | 2026-10-27 13:00:00 | Verificado |
| Mala | La Capilla | 203101 | CAUDAL | 2.242 | m³/s | 130 | 2026-10-27 10:00:00 | Verificado |
| Cañete | Socsi | 472191AC | CAUDAL | 15.106 | m³/s | 250 | 2026-10-27 13:00:00 | Verificado |
| Pisco | Letrayoc | 213403 | CAUDAL | 10.2174 | m³/s | 250 | 2026-10-27 12:00:00 | Verificado |
| Ica | Los Molinos | 213500 | CAUDAL | 15.139 | m³/s | 250 | 2026-10-27 10:00:00 | Verificado |
| Ocoña | Ocoña | 204504 | CAUDAL | 48.6725 | m³/s | 950 | 2026-10-27 14:00:00 | Verificado |
| Majes | Huatiapa | 204617 | CAUDAL | 24.6516 | m³/s | 400 | 2026-10-27 14:00:00 | Verificado |
| Tambo | La Pascana | 204905 | CAUDAL | 9.0051 | m³/s | 370 | 2026-10-27 10:00:00 | Verificado |
| Locumba | Puente Viejo | 47E186BE | CAUDAL | 3.0108 | m³/s | 40 | 2026-10-27 13:00:00 | Verificado |
| Sama | Coruca | 47E1A052 | CAUDAL | 0.9142 | m³/s | 60 | 2026-10-27 10:00:00 | Verificado |

Puchaca (La Leche, 106138) publica NIVEL en metros, separado de CAUDAL en m³/s. No se convierte altura a caudal ni se presenta el cociente como capacidad física del río. Gráfico oficial y SHA en el JSON de auditoría y en `datos.json`.

Las 21 estaciones distintas de Ñácara aparecen en el mapa activo. Ñácara aparece por su código exacto en el reporte diario; `dato=-999` significa faltante, no cero. Las fechas efectivas se preservan; una consulta reciente no cambia la fecha del dato. No hay respaldos de media diaria en los 20 caudales de esta auditoría.

### Página Histórica de Puchaca Aportada por el Usuario

La [URL del usuario](https://www.senamhi.gob.pe/servicios/?ca=58373&ce=106138&p=avisos-detalle-hidrologicos) selecciona el **Aviso 1531, emitido el 28/03/2025 a las 10:51 h**, con observación del **28/03/2025 a las 10:00 h**, nivel **3,48 m** y umbral rojo **3,70 m**. Acredita la estación y una medición histórica, pero no reemplaza el nivel actual de 2,38 m. La lista de otros avisos de la misma página no cambia la fecha del aviso seleccionado.

HTML exacto: `fuentes/auditoria_20261026T020414Z/puchaca_aviso.html`; URL, consulta y SHA-256: `metadata.json` adyacente. No se incorpora ese nivel de 2025 como observación actual.
