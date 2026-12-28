# Geografía del Panel de Caudales

El mapa visible es una imagen vectorial local y limpia del contorno de Perú y sus vecinos, tomada de Natural Earth, con trayectorias de ríos ANA y estaciones SENAMHI. No utiliza Google ni muestra el relieve NASA. Sus vistas Costa Norte, Costa Centro y Costa Sur permiten ubicar las estaciones y resaltar el río seleccionado sin consultar mapas en vivo.

Se conserva el raster NASA GIBS Blue Marble con relieve y batimetría como fuente opcional de compatibilidad, fuera del mapa visible. Su extensión WGS84 es oeste -82°, sur -19°, este -68°, norte 1°, en un JPEG 700 × 1000. Es una composición histórica de orientación geográfica y no representa condiciones actuales ni inundaciones.

Los límites de Perú y sus cinco vecinos son Natural Earth 5.1.2, escala 1:50 millones y dominio público; no son límites catastrales. Los cursos de agua son geometrías ANA DCERH de 2018, capa «Ríos», conservadas en su réplica ArcGIS. Se seleccionan por nombre y cuenca para distinguir Chancay-Lambayeque de Chancay-Huaral. Se incluyen los tramos publicados con ese nombre; no se inventan conexiones ni se garantiza que incluyan cada brazo o tramo ecuatoriano.

La consulta aplica maxAllowableOffset=0.0003 grados y redondeo a seis decimales para reducir peso. Las estaciones conservan sus coordenadas SENAMHI; este archivo no desplaza puntos para hacerlos coincidir con las líneas. La coordenada complementaria de Puente Ñácara se obtiene de metadatos SENAMHI distribuidos por EMODnet/+ATLANTIC, con coincidencia explícita del código actual 47E0415A; no se infiere de los códigos históricos distintos.

## Reproducir

Desde la raíz del proyecto:

    python -m Caudales.geografia.construir
    python -m unittest Caudales.geografia.test_geografia -v

La reconstrucción requiere requests y red. El dashboard usa load_geography() sin dependencias externas y funciona desconectado. Antes de incorporar el mapa, el cargador valida el esquema, Perú y sus cinco vecinos, los 22 ríos costeros y sus coordenadas dentro de Perú (-82 a -68 grados de longitud, -19 a 1 de latitud), el nombre local y SHA-256 de cada original, la firma JPEG y la extensión exacta de la imagen. Rechaza rutas que salgan de esta carpeta y archivos alterados o ausentes. El cargador conserva el JPEG como data_url por compatibilidad, con sus límites geográficos; el componente del mapa actual no lo renderiza. datos.json registra consulta UTC, URL exacta y SHA-256 de cada original. Los originales se conservan aquí. No contienen mediciones hidrológicas ni requieren descarga diaria.

## Fuentes

- ANA DCERH 2018, capa nacional: https://services1.arcgis.com/RTK5Unh1Z71JKIiR/ArcGIS/rest/services/R%C3%ADos/FeatureServer/2
- Servicio ANA consultado para comprobar autoría y estructura (regional, no usado como cobertura nacional): https://geosnirh.ana.gob.pe/server/rest/services/ONRH/Rios_Quebradas_AAVI/MapServer/0
- Natural Earth 5.1.2: https://github.com/nvkelso/natural-earth-vector/tree/v5.1.2
- NASA, Blue Marble y relieve: https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/topography-bathymetry-maps/
- NASA GIBS, servicios públicos: https://nasa-gibs.github.io/gibs-api-docs/access-basics/

Atribución del mapa visible: «Ríos: ANA; límites: Natural Earth». La referencia NASA corresponde solo al raster archivado y no a una capa visible del panel actual.


## Cobertura Costera Ampliada (22/10/2026)

El panel utiliza el contorno geográfico de Perú como imagen vectorial local, sin Google ni mapas de terceros en vivo. El raster NASA queda conservado como fuente opcional, no es necesario mostrarlo. Se preservan los cursos ANA de los siete ríos originales: Tumbes, Chira, Piura, La Leche, Chancay-Lambayeque, Jequetepeque y Chicama. Se agregan Santa, Huaura, Chancay-Huaral, Chillón, Rímac, Lurín, Mala, Cañete, Pisco, Ica, Ocoña, Majes, Tambo, Locumba y Sama, siguiendo los identificadores de estaciones del catálogo SENAMHI.

Cada trayecto se selecciona por coincidencia exacta del nombre del río y de la cuenca ANA. Majes corresponde a «Río Majes» dentro de «Cuenca Camaná»: no se sustituye por el tramo llamado Camaná. Chancay-Huaral y Chancay-Lambayeque permanecen separados por cuenca. Los fragmentos oficiales se conservan como MultiLineString, sin unir discontinuidades ni dibujar cursos supuestos. Cada archivo original conserva URL, FID y SHA-256; el cargador comprueba que los FID y los nombres/cuencas correspondan a la propiedad station_id del mapa.

La reconstrucción descarga en un directorio temporal y valida el conjunto completo antes de reemplazar los originales y, por último, datos.json. Un error de descarga o validación mantiene el conjunto anterior. La prueba de reproducción utiliza los archivos originales guardados, sin acceso de red; también se verifican cobertura central/sur, rechazo de coordenadas fuera de Perú, hashes alterados y FID que no correspondan al río.


## Límites Departamentales Costeros

La capa local `departments` es una FeatureCollection de 11 unidades costeras obtenidas del servicio oficial MINAM, «ServicioCFOI / Límite Departamental», capa 15. Incluye diez departamentos y la Provincia Constitucional del Callao, agrupada con la costa central para orientación. No se confunde Callao con un departamento. El servicio publica polígonos con los campos IDDPTO (código de dos dígitos) y NOMBDEP. Se conserva la respuesta completa de metadatos y la consulta GeoJSON en WGS84, con URL y SHA-256, en `minam_departamentos_metadata.json` y `minam_departamentos_original.json`.

La consulta selecciona IDDPTO 24, 20, 14, 13, 02, 15, 07, 11, 04, 18 y 23. Aplica `maxAllowableOffset=0.003` grados para un dibujo de orientación de tamaño moderado; los límites son referenciales y no sirven para demarcación legal. Se guardan los polígonos o multipolígonos reales y sus huecos, sin cajas inventadas. Cada feature mantiene `properties.code`, `properties.name`, `properties.source_name` y `properties.label_point` [longitud, latitud].

El punto de etiqueta se calcula dentro del polígono de mayor área: se toma la línea horizontal a media latitud y el punto medio del intervalo interior más ancho, descontando los huecos por paridad de intersecciones. No es la coordenada de una capital ni de una estación. El cargador verifica códigos, número de unidades, tipo de geometría, anillos cerrados, coordenadas dentro de Perú, correspondencia exacta con el original y reproducción del punto de etiqueta.

Agrupación del selector: Costa Norte = Tumbes, Piura, Lambayeque y La Libertad; Costa Centro = Áncash, Lima, Callao e Ica; Costa Sur = Arequipa, Moquegua y Tacna. La capa no representa departamentos interiores. Los 30 archivos fuente del conjunto geográfico se verifican antes de su uso. Si la sustitución de un archivo falla después de promover otros, se restauran los archivos anteriores y se eliminan los nuevos antes de devolver el error.

Fuente verificable: https://geoservidorperu.minam.gob.pe/arcgis/rest/services/ServicioCFOI/MapServer/15

La reconstrucción sigue usando solo `requests` como dependencia adicional; etiquetas y validación se calculan con la biblioteca estándar, sin Shapely ni servicios de mapas en vivo.


## Continuidad Aguas Abajo y Puente Ñácara

El nombre del cauce puede cambiar: el sistema Chancay-Lambayeque llega al mar por el Reque y el Majes toma el nombre Camaná aguas abajo. Esto explica dos cortes aparentes del dibujo limitado al nombre de la estación. Se añade `continuations`, una FeatureCollection separada con los tramos oficiales ANA denominados Reque (FID 916 y 1089, cuenca Chancay-Lambayeque) y Camaná (FID 91, 95, 100, 962, 979 y 981, cuenca Camaná). `properties.station_id` vincula cada trayecto complementario a `chancay-lambayeque` o `majes`; `properties.name` conserva el nombre aguas abajo. Las líneas se muestran más tenues y no unen huecos por interpolación. El cargador exige FID, nombre y cuenca correctos y que cada coordenada coincida con el original redondeado a seis decimales.

La continuidad está documentada por ANA en el Plan de Gestión de Recursos Hídricos de Chancay-Lambayeque y en el resumen ejecutivo de las obras de control del valle Camaná. La incorporación no supone que todos los ríos terminen en una desembocadura directa ni completa tramos de La Leche o Piura sin geometría oficial verificada.

- ANA, Plan Chancay-Lambayeque: https://www.ana.gob.pe/sites/default/files/archivos/paginas/PLAN-CHLAMB-Ed2A-FINAL-Versi%C3%B3n18Nov013.pdf
- ANA, resumen del valle Camaná: https://www.ana.gob.pe/sites/default/files/normatividad/files/resumen_ejecutivo_camana_0.pdf

La ubicación complementaria `station_locations.piura` usa latitude -5.112894 y longitude -80.17297. El original `nacara_erddap_metadata.json` declara autor SENAMHI, `site_code=47E0415A`, `last_latitude_observation` y `last_longitude_observation`. Se utiliza el último par de coordenadas válidas, sin usar `geospatial_lon_max`, cuyo valor de relleno es inválido. La interfaz solo aplica esta ubicación cuando el código de la estación coincide exactamente. Se conserva la referencia SENAMHI, vía EMODnet/+ATLANTIC, y la fecha de actualización de esos metadatos. No se importa caudal antiguo ni se completa el caudal actual; si falta sigue Sin Información.

Fuente estructurada: https://erddap.colabatlantic.com/erddap/info/RS_PE_Piura_PuenteNacara/index.json

Consulta legible: https://erddap.colabatlantic.com/erddap/info/RS_PE_Piura_PuenteNacara/index.htmlTable
