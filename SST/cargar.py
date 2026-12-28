"""Small standard-library adapter; dashboard rendering never downloads NOAA."""
from calendar import monthrange
import csv
from datetime import date
import json
import logging
from math import isfinite
from pathlib import Path
from SST.presentacion import load_presentation
from SST.consulta import load_consultation

EVENTS = {'1982/83': 1982, '1997/98': 1997, '2023/24': 2023, '2016/17': 2016}


def _attach_validation(presentation, directory):
    path = directory / 'calibracion' / 'validacion.json'
    if not presentation or not path.is_file():
        return presentation
    try:
        report = json.loads(path.read_text(encoding='utf-8'))
        if report.get('reference_ppt_sha256') != presentation['sha256']:
            return presentation
        with (directory / 'calibracion' / 'comparacion.csv').open(encoding='utf-8', newline='') as handle:
            rows = list(csv.DictReader(handle))
        chosen = [row for row in rows if row['split'] == 'held_out' and row['latitude_support'] == 'equator_0deg_conditional']
        if len(chosen) != 6:
            raise ValueError('Se esperan seis capas de validacion independiente.')
        numeric = ('depth_from_m','depth_to_m','reference','estimate','matched_reference','matched_point_error')
        comparison = [{**row, **{key: float(row[key]) if row[key] else None for key in numeric}} for row in chosen]
        return {**presentation, 'validation': {**report, 'comparison': comparison}}
    except (OSError, ValueError, KeyError) as error:
        logging.warning('No se pudo leer el contraste del avance: %s', error)
        return presentation


def _attach_estimate(presentation, directory):
    path = directory / 'ppt' / 'estimacion_corte.json'
    if not presentation or not path.is_file() or presentation.get('date_verification_pending'):
        return presentation
    try:
        estimate = json.loads(path.read_text(encoding='utf-8'))
        if (estimate.get('source_image_sha256') != presentation['image_sha256']
                or estimate.get('pentad_center') != presentation['pentad_center']
                or estimate.get('region_type') != 'equatorial_section_estimate'
                or set(estimate.get('layers', {})) != {f'{i}-{i+50}' for i in range(0,300,50)}):
            raise ValueError('La estimacion no corresponde a la figura verificada.')
        for row in estimate['layers'].values():
            if row['estimate_kind'] not in ('midpoint','lower_bound','upper_bound','unbounded'):
                raise ValueError('Tipo de estimacion no reconocido.')
            for key in ('value','lower_bound','upper_bound'):
                if row[key] is not None and not isfinite(row[key]):
                    raise ValueError('Limite cromatico invalido.')
            if not 0 <= row['coverage_requested'] <= 1:
                raise ValueError('Cobertura de digitalizacion invalida.')
            if row['lower_bound'] is not None and row['upper_bound'] is not None:
                if not row['lower_bound'] <= row['value'] <= row['upper_bound']:
                    raise ValueError('Estimacion fuera de su intervalo cromatico.')
        return {**presentation, 'estimate': estimate}
    except (OSError, ValueError, KeyError, TypeError) as error:
        logging.warning('Se omite la estimacion del corte ecuatorial: %s', error)
        return presentation


def load_index(path, as_of):
    cutoff = date.fromisoformat(as_of)
    database = json.loads(Path(path).read_text(encoding='utf-8'))
    expected = {f'{top}-{top + 50}' for top in range(0, 300, 50)}
    if database.get('schema_version') != 1 or set(database.get('layers', {})) != expected:
        raise ValueError('SST: invalid schema or depth layers.')
    root = {key: value for key, value in database.items() if key != 'layers'}
    layers = {}
    for key, layer in database['layers'].items():
        records = {}
        for row in layer['records']:
            month = row['month']
            observed = date.fromisoformat(month + '-01')
            value = row['value']
            if month in records or (value is not None and (not isfinite(value) or abs(value) > 30)):
                raise ValueError('SST: duplicate date or invalid anomaly.')
            if month >= cutoff.strftime('%Y-%m'):
                continue
            through = date(observed.year, observed.month, monthrange(observed.year, observed.month)[1]).isoformat()
            records[month] = {**row, 'through': through if value is not None else None,
                              'status': 'monthly' if value is not None else 'missing'}
        valid = [month for month, row in records.items() if row['value'] is not None]
        layers[key] = {**root, 'as_of': as_of, 'depth': layer['depth'],
                       'latest_month': max(valid) if valid else None,
                       'monthly_data_url': ('https://downloads.psl.noaa.gov/Datasets/godas/pottmp.'
                                            + max(valid)[:4] + '.nc') if valid else None,
                       'monthly_visual_url': 'https://www.cpc.ncep.noaa.gov/products/GODAS/ocean_briefing.shtml',
                       'ocean_cells': layer['ocean_cells'],
                       'rows': list(records.values()),
                       'calendar': {name: [records.get(f'{year + i // 12}-{i % 12 + 1:02}', {}).get('value')
                                           for i in range(21)] for name, year in EVENTS.items()},
                       'chart_rows': [row for month, row in records.items() if month >= '2026-01'],
                       'pentads': [row for row in layer.get('pentads', []) if row['end'] < as_of]}
    try:
        presentation = _attach_validation(_attach_estimate(load_presentation(Path(path).parent, as_of), Path(path).parent), Path(path).parent)
    except (OSError, ValueError, KeyError) as error:
        logging.warning('El avance visual del PPT no esta disponible: %s', error)
        presentation = None
    consultation_at = load_consultation(path, presentation.get('sha256') if presentation else None)
    return {**root, 'as_of': as_of, 'consultation_at': consultation_at,
            'layers': {key: {**layer, 'consultation_at': consultation_at} for key, layer in layers.items()},
            'presentation': presentation}
