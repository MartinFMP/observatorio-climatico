"""Download daily SENAMHI rain from 2026 and export source-neutral monthly series.

python scraping_lluvias_senamhi.py
python scraping_lluvias_senamhi.py --estaciones 106057 --hasta 2026-10-05
python scraping_lluvias_senamhi.py --fuente csv --archivo otra_fuente.csv --nombre-fuente alternativa

Historical processing, the dashboard and the portable package are not modified.
"""
import argparse
import calendar
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

from fuentes_lluvias.cliente import JsonClient, write_json
from fuentes_lluvias.modelo import build_series, load_csv, merge_observations, normalize_department, save_csv
from fuentes_lluvias.senamhi import SenamhiSource

HERE = Path(__file__).resolve().parent
DATA_DIRECTORY = HERE / 'data' / 'lluvias_actuales'


def periods_between(start, end):
    cursor = date.fromisoformat(start).replace(day=1)
    last = date.fromisoformat(end)
    while cursor <= last:
        yield cursor.strftime('%Y%m')
        cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)


def run(args):
    first, last = date.fromisoformat(args.desde), date.fromisoformat(args.hasta)
    today = datetime.now(ZoneInfo('America/New_York')).date()
    if first > last or last >= today:
        raise ValueError('Use un rango válido hasta el último día cerrado; no se incluyen días futuros ni el día corriente')
    if not 1 <= args.workers <= 8 or args.espera < 0.1:
        raise ValueError('workers debe estar entre 1 y 8; espera debe ser al menos 0.1 segundos')
    configuration = json.loads((DATA_DIRECTORY / 'configuracion.json').read_text(encoding='utf-8'))
    departments = configuration['department_regions']
    if args.departamentos:
        requested = {normalize_department(name) for name in args.departamentos.split(',')}
        unknown = requested - departments.keys()
        if unknown:
            raise ValueError(f'Departamentos desconocidos: {sorted(unknown)}')
        departments = {name: region for name, region in departments.items() if name in requested}
    source_name = 'senamhi' if args.fuente == 'senamhi' else args.nombre_fuente
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', source_name or ''):
        raise ValueError('nombre-fuente debe contener solo letras sin tildes, números, guion o guion bajo')
    if args.fuente == 'csv' and source_name.casefold() == 'senamhi':
        raise ValueError('Use un nombre distinto de senamhi para mantener separadas las fuentes alternativas')
    directory = DATA_DIRECTORY / source_name
    offline = getattr(args, 'solo_cache', False)
    prior_failures = {}
    prior_report = directory / 'ultima_consulta.json'
    if offline and prior_report.exists():
        report = json.loads(prior_report.read_text(encoding='utf-8'))
        prior_failures = {(item['station_id'], item['period']): item for item in report.get('failures', [])}
    cache = directory / 'observaciones_diarias.csv'
    previous = load_csv(cache, source_name) if cache.exists() else []
    failures, stations, fresh = [], None, []
    if args.fuente == 'csv':
        if not args.archivo:
            raise ValueError('La fuente CSV requiere --archivo')
        fresh = load_csv(args.archivo, source_name)
        unknown = {record.department for record in fresh} - configuration['department_regions'].keys()
        if unknown:
            raise ValueError(f'Departamentos desconocidos en el CSV: {sorted(unknown)}')
    else:
        client = JsonClient(directory / 'raw', today.strftime('%Y%m'), delay=args.espera,
                            refresh=args.refrescar, offline=offline,
                            refresh_periods={(today.replace(day=1) - timedelta(days=1)).strftime('%Y%m')})
        provider = SenamhiSource(client.get_json)
        requested_ids = args.estaciones.split(',') if args.estaciones else None
        stations = provider.get_stations(include_delayed=args.incluir_diferidas, station_ids=requested_ids)
        stations = [station for station in stations if station['department'] in departments]
        if not stations:
            raise ValueError('No hay estaciones convencionales para la selección')
        jobs = [(station, period) for station in stations for period in periods_between(args.desde, args.hasta)]
        print(f'SENAMHI: {len(stations)} estaciones; {len(jobs)} consultas mensuales', flush=True)
        write_json(directory / 'estaciones.json', stations)
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {executor.submit(provider.fetch_month, station, period, args.desde, args.hasta): (station, period)
                       for station, period in jobs}
            for count, future in enumerate(as_completed(futures), 1):
                station, period = futures[future]
                try:
                    fresh.extend(future.result())
                except Exception as error:
                    prior = prior_failures.get((station['station_id'], period)) if isinstance(error, FileNotFoundError) else None
                    failures.append(prior or {'station_id': station['station_id'], 'period': period,
                                              'error': str(error), 'error_type': type(error).__name__})
                if count % 25 == 0 or count == len(jobs):
                    print(f'Consultas: {count}/{len(jobs)}; incidencias: {len(failures)}', flush=True)
    observations = merge_observations(previous, fresh)
    if stations is not None:
        selected = {station['station_id'] for station in stations}
        export_records = [record for record in observations if record.station_id in selected]
    else:
        export_records = observations
    export_records = [record for record in export_records if record.department in departments]
    payload = build_series(export_records, args.desde, args.hasta, departments, station_inventory=stations)
    for month in payload['months']:
        month_last = date(month['year'], month['month'], calendar.monthrange(month['year'], month['month'])[1])
        month['period_status'] = 'closed' if month_last <= last and month['start'].endswith('-01') else 'partial'
    payload['source'] = source_name
    payload['metadata'].update({'retrieved_at': datetime.now(ZoneInfo('America/New_York')).isoformat(),
        'source_label': 'SENAMHI · estaciones convencionales' if args.fuente == 'senamhi' else source_name,
        'selected_station_count': len(stations) if stations is not None else len({r.station_id for r in export_records}),
        'access_mode': 'cached_only' if offline else 'imported_csv' if args.fuente == 'csv' else 'public_api',
        'request_failures': failures, 'request_failure_count': len(failures),
        'historical_comparison': 'Raw rain only. No PISCO anomaly, spatial reweighting or historical baseline is applied.',
        'current_month': 'Sum of available closed days; coverage identifies incomplete observations.'})
    if not any(record.precipitation_mm is not None and args.desde <= record.date <= args.hasta for record in export_records):
        write_json(directory / 'ultima_consulta.json', {'source': source_name, 'start': args.desde, 'end': args.hasta,
                                                     'error': 'No valid rainfall observations', 'failures': failures})
        raise ValueError('No hay observaciones de lluvia válidas. Se conservan la caché y las series anteriores')
    save_csv(cache, observations)
    output = directory / 'series_lluvias_actuales.json'
    write_json(output, payload)
    write_json(directory / 'ultima_consulta.json', {'source': source_name, 'start': args.desde, 'end': args.hasta,
        'selected_stations': payload['metadata']['selected_station_count'],
        'daily_records': len([r for r in export_records if args.desde <= r.date <= args.hasta]), 'failures': failures})
    print(f'Series: {output}', flush=True)
    return output


def argument_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fuente', choices=('senamhi', 'csv'), default='senamhi')
    parser.add_argument('--desde', default='2026-01-01')
    parser.add_argument('--hasta', default=(datetime.now(ZoneInfo('America/New_York')).date() - timedelta(days=1)).isoformat())
    parser.add_argument('--estaciones', help='Códigos separados por coma; por defecto, todas las convencionales en tiempo real')
    parser.add_argument('--departamentos', help='Nombres separados por coma')
    parser.add_argument('--incluir-diferidas', action='store_true')
    parser.add_argument('--archivo', type=Path, help='CSV de una fuente alternativa con el contrato diario común')
    parser.add_argument('--nombre-fuente', default='alternativa')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--espera', type=float, default=0.15)
    parser.add_argument('--refrescar', action='store_true', help='Reconsultar también los meses cerrados ya descargados')
    parser.add_argument('--solo-cache', action='store_true', help='Reprocesar solo copias descargadas, sin conexión a SENAMHI')
    return parser


if __name__ == '__main__':
    try:
        run(argument_parser().parse_args())
    except (ValueError, OSError) as error:
        print(f'No se pudo actualizar SENAMHI: {error}', file=sys.stderr)
        sys.exit(1)
