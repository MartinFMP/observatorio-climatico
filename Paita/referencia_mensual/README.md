# Referencia Mensual de Paita para el Nivel de TSM

## Qué representa

Cada día del calendario se compara con la **misma referencia histórica del mes completo**, no con una referencia diaria ni con el promedio de los días transcurridos del mes actual. Por ejemplo, todos los días de octubre se comparan con **17,32 °C**.

La referencia corresponde a la climatología **1991-2020**, identificada expresamente en el encabezado de la serie mensual oficial ATSM de IMARPE. Los valores se recuperan de las dos series mensuales oficiales emparejadas:

**Referencia del mes = TSM mensual publicada - ATSM mensual publicada.**

Fuentes originales:

- [TSM mensual de Paita](https://siofen-admin.imarpe.gob.pe/img/menuNivel5/SIOFEN_MON_COM_EC_TSM_M_2.txt).
- [ATSM mensual de Paita](https://siofen-admin.imarpe.gob.pe/img/menuNivel5/SIOFEN_MON_COM_EC_ATSM_M_2.txt).

Los archivos de esta carpeta conservan los bytes de las descargas archivadas en `Paita/validacion_imarpe`, obtenidas el 20/10/2026. Su procedencia está registrada en `Paita/validacion_imarpe/comparacion_excel_imarpe.json`. El cálculo de la referencia **no usa el Excel**, ni sus valores ni sus fórmulas.

## Valores congelados

Para cada mes del calendario se seleccionó el último par mensual cerrado disponible al 23/10/2026. Se excluyó octubre de 2026 por ser un mes en curso. El archivo `Paita/referencia_mensual.json` guarda los valores, el mes de cada par fuente y los SHA-256 de ambos archivos originales.

| Mes | Referencia (°C) | Par mensual fuente |
|---|---:|---|
| Enero | 20,74 | 2026-01 |
| Febrero | 23,19 | 2026-02 |
| Marzo | 22,90 | 2026-03 |
| Abril | 20,50 | 2026-04 |
| Mayo | 19,28 | 2026-05 |
| Junio | 18,15 | 2026-06 |
| Julio | 17,53 | 2026-07 |
| Agosto | 17,13 | 2026-08 |
| Septiembre | 16,85 | 2026-09 |
| Octubre | 17,32 | 2025-10 |
| Noviembre | 18,12 | 2025-11 |
| Diciembre | 18,90 | 2025-12 |

La diferencia TSM - ATSM se comprobó en todos los años con pares válidos (26 o 27 valores por mes). Octubre y septiembre dan exactamente la misma referencia en todos los pares; los otros meses pueden variar hasta **0,01 °C**, compatible con que ambas columnas se publican redondeadas por separado a dos decimales. Se guarda la diferencia del último par cerrado, sin inventar precisión adicional. Una discrepancia histórica mayor de 0,01 °C detiene la construcción y requiere revisión.

## Uso actual: curva de referencia del nivel de TSM

La referencia mensual se conserva solo como curva de **Promedio Histórico**
en el gráfico del nivel de TSM. No genera la ATSM de Paita del dashboard.
La ATSM diaria de Paita se lee directamente del archivo oficial IMARPE
`SIOFEN_MON_COM_EC_ATSM_D_2.txt`, igual que en la vista Global. Los promedios
semanales y mensuales usan esas ATSM publicadas, sin rellenar faltantes.
TSM y ATSM se promedian sobre los mismos días con ambas variables disponibles.

Esta distinción reemplaza el cálculo anterior de TSM diaria menos referencia
mensual. Ejemplo de la corrección: el 22/10/2026 la TSM es **25,10 °C** y
la ATSM oficial es **+7,61 °C**. La operación 25,10 - 17,32 = 7,78 no es
la anomalía publicada y ya no se utiliza para el indicador.

Las comparaciones históricas 1982/83 y 1997/98 se conservan en un archivo independiente de valores extraídos del Excel de Paita, con su propia procedencia; esta referencia mensual no los sustituye ni recalcula.

## Actualización y reproducción

Las actualizaciones diarias cambian las observaciones actuales de IMARPE, **no estas doce referencias congeladas**. El módulo estándar `paita_referencia.py` valida los hashes, vuelve a derivar los valores y verifica que cada par fuente estaba cerrado en la fecha solicitada. No requiere Excel, dependencias externas ni red al mostrar el dashboard.

Desde la raíz del proyecto:

```powershell
python paita_referencia.py --as-of 2026-10-23
python -m unittest tests.test_paita_referencia
```

Solo si se decide explícitamente reconstruir la referencia a partir de los archivos oficiales archivados:

```powershell
python paita_referencia.py --build --as-of 2026-10-23
```

Este comando copia los originales desde `Paita/validacion_imarpe` y regenera el JSON. No descarga fuentes nuevas ni debe ejecutarse como parte de la actualización diaria. Antes de adoptar una climatología nueva debe revisarse su período de referencia y la coherencia histórica.
