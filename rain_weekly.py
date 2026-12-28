"""Available-day rainfall averages for calendar weeks in the current month."""
from __future__ import annotations

import calendar
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean

from fuentes_lluvias.modelo import DailyObservation, load_csv, normalize_department
from fuentes_lluvias.monitoreo import _reference_stations


FIELDS = ('rain', 'baseline', 'anomaly', 'precip_excess_mm', 'drought_mm')


def _weeks(today, cutoff):
    first = today.replace(day=1)
    last = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    start, result = first, []
    while start <= min(cutoff, last):
        sunday = start + timedelta(days=6-start.weekday())
        end = min(sunday, last)
        result.append({'start': start.isoformat(), 'end': end.isoformat(),
                       'status': 'closed' if sunday <= cutoff else 'open'})
        start = end + timedelta(days=1)
    return result


def _validated_records(observations, cutoff, month):
    unique = {}
    for item in observations:
        if not isinstance(item, DailyObservation):
            raise ValueError('Se requieren observaciones DailyObservation')
        if not item.date.startswith(month) or item.date > cutoff:
            continue
        key = (item.station_id, item.date)
        previous = unique.get(key)
        if (previous is not None and previous.precipitation_mm is not None
                and item.precipitation_mm is not None
                and previous.precipitation_mm != item.precipitation_mm):
            raise ValueError('Cantidades contradictorias para estación y día')
        if previous is None or item.precipitation_mm is not None:
            unique[key] = item
    if len({item.source for item in unique.values()}) > 1:
        raise ValueError('Las fuentes alternativas deben mantenerse separadas')
    return list(unique.values())


def _department_week(records, references, week, days_in_month, month):
    selected = [item for item in records if week['start'] <= item.date <= week['end']
                and item.precipitation_mm is not None]
    stations = {key: [item.precipitation_mm for item in selected if item.station_id == key]
                for key in sorted({item.station_id for item in selected})}
    rain = mean(mean(values) for values in stations.values()) if stations else None
    baseline = (mean(float(references[key]['monthly_climatology'][month-1]) / days_in_month
                     for key in stations) if stations else None)
    anomaly = rain-baseline if rain is not None else None
    dates = sorted({item.date for item in selected})
    counts = [len(values) for values in stations.values()]
    station_values = [dict(
        station_id=key,
        department=next(item.department for item in selected if item.station_id == key),
        rain=mean(values),
        baseline=float(references[key]['monthly_climatology'][month-1]) / days_in_month,
        day_count=len(values),
        through=max(item.date for item in selected if item.station_id == key))
        for key, values in stations.items()]
    return dict(rain=rain, baseline=baseline, anomaly=anomaly,
                precip_excess_mm=max(anomaly, 0.) if anomaly is not None else None,
                drought_mm=max(-anomaly, 0.) if anomaly is not None else None,
                through=max(dates, default=None), day_count=len(dates),
                station_count=len(stations), station_ids=sorted(stations),
                station_day_min=min(counts, default=0), station_day_max=max(counts, default=0),
                station_values=station_values, _dates=dates)


def _regional_week(rows, members, weights):
    available = [name for name in members if rows[name]['rain'] is not None]
    signed = (math.fsum(float(weights[name])*rows[name]['anomaly'] for name in members)
              if len(available) == len(members) else None)
    values = {field: (math.fsum(float(weights[name])*rows[name][field] for name in members)
                      if len(available) == len(members) else None) for field in ('rain', 'baseline')}
    indicators = dict(anomaly=signed,
                      precip_excess_mm=max(signed, 0.) if signed is not None else None,
                      drought_mm=max(-signed, 0.) if signed is not None else None)
    dates = sorted({day for name in members for day in rows[name]['_dates']})
    return {**values, **indicators, 'through': max(dates, default=None), 'day_count': len(dates),
            'station_count': sum(rows[name]['station_count'] for name in members),
            'station_day_min': min((rows[name]['station_day_min'] for name in available), default=0),
            'station_day_max': max((rows[name]['station_day_max'] for name in available), default=0),
            'station_values': [dict(value, department_weight=float(weights[name])) for name in members
                               for value in rows[name]['station_values']],
            'reporting_departments': available, 'expected_departments': members,
            'weight_coverage': math.fsum(float(weights[name]) for name in available)}


def _validate_weights(departments, weights):
    if set(weights) != set(departments) or any(
            not math.isfinite(float(value)) or float(value) <= 0 for value in weights.values()):
        raise ValueError('Pesos espaciales históricos no válidos')
    for region in set(departments.values()):
        total = math.fsum(float(weights[name]) for name in departments if departments[name] == region)
        if not math.isclose(total, 1., abs_tol=1e-8):
            raise ValueError('Los pesos regionales históricos deben sumar uno')


def _table_periods(weeks, records):
    """Closed weeks remain aggregated; available dates replace the open week."""
    dates = sorted({item.date for item in records if item.precipitation_mm is not None})
    return [period for week in weeks for period in (
        [{'start': week['start'], 'end': week['end'], 'kind': 'week'}]
        if week['status'] == 'closed' else
        [{'start': day, 'end': day, 'kind': 'day'} for day in dates
         if week['start'] <= day <= week['end']])]


def _period_series(records, references, departments, weights, periods, today):
    days = calendar.monthrange(today.year, today.month)[1]
    series = {name: [_department_week([item for item in records if item.department == name],
                                     references, period, days, today.month) for period in periods]
              for name in departments}
    regions = {region: [_regional_week({name: series[name][index] for name in departments},
                                      [name for name in departments if departments[name] == region], weights)
                        for index in range(len(periods))] for region in sorted(set(departments.values()))}
    clean = {name: [{key: value for key, value in row.items() if key != '_dates'}
                    for row in rows] for name, rows in series.items()}
    return clean, regions


def build_rain_weekly(observations, inventory, reference, monitoring, weights, department_regions):
    """Average station daily means; never fill gaps or reweight missing departments.

    A week begins on Monday and is clipped to the current calendar month. Only
    numeric observations on or before cutoff count; zero is a numeric observation.
    Historical comparison uses each week's same reporting stations, with their
    PISCO calendar-month climatology divided by that month's calendar-day count.
    """
    today = date.fromisoformat(monitoring['today'])
    cutoff = date.fromisoformat(monitoring['cutoff_date'])
    if cutoff >= today:
        raise ValueError('El corte debe excluir el día actual y días futuros')
    departments = {normalize_department(name): str(region) for name, region in department_regions.items()}
    _validate_weights(departments, weights)
    month = today.strftime('%Y-%m')
    records = _validated_records(observations, cutoff.isoformat(), month)
    if any(item.source != monitoring.get('source', 'senamhi') for item in records):
        raise ValueError('La fuente diaria no coincide con el monitoreo')
    references, records, excluded = _reference_stations(reference, inventory, records)
    records = [item for item in records if item.department in departments]
    weeks = _weeks(today, cutoff)
    series, regions = _period_series(records, references, departments, weights, weeks, today)
    periods = _table_periods(weeks, records)
    period_departments, period_regions = _period_series(records, references, departments, weights, periods, today)
    return {'month': month, 'unit': 'mm/día', 'weeks': weeks, 'cutoff_date': cutoff.isoformat(),
            'departments': series, 'periods': periods, 'period_departments': period_departments,
            'period_regions': period_regions,
            'regions': regions, 'reference_station_count': len(references),
            'unmatched_station_ids': excluded,
            'method': ('Semanas de lunes a domingo dentro del mes actual; promedio de los promedios diarios '
                       'por estación con datos numéricos disponibles. Ceros cuentan; faltantes y trazas no '
                       'cuantificadas se excluyen. Referencia mensual PISCO del mismo grupo de estaciones '
                       'dividida por los días calendario del mes. Anomalías departamentales con signo '
                       'ponderadas antes de aplicar el límite cero regional. Pesos regionales originales sin '
                       'renormalización; sin agregado si falta un departamento. En la tabla, semanas '
                       'cerradas agrupadas y días disponibles de la semana abierta por separado.')}


def _retrieval_timestamp(csv_path):
    """Use the source retrieval metadata, never observation dates or file times."""
    snapshot = Path(csv_path).parent / 'series_lluvias_actuales.json'
    if not snapshot.exists():
        return None
    payload = json.loads(snapshot.read_text(encoding='utf-8'))
    if not isinstance(payload, dict):
        raise ValueError('Metadatos de retrieved_at deben ser un objeto')
    metadata = payload.get('metadata')
    if metadata is None:
        return None
    if not isinstance(metadata, dict):
        raise ValueError('Metadatos de retrieved_at deben ser un objeto')
    timestamp = metadata.get('retrieved_at')
    if timestamp is None:
        return None
    try:
        parsed = datetime.fromisoformat(timestamp)
        if parsed.utcoffset() is None:
            raise ValueError('Falta zona horaria')
    except (TypeError, ValueError) as exc:
        raise ValueError('retrieved_at debe ser una fecha ISO con zona horaria') from exc
    return timestamp


def load_rain_weekly(csv_path, inventory_path, station_reference_path, monitoring, weights, department_regions):
    """Read normalized source snapshots without modifying any input files."""
    inventory = json.loads(Path(inventory_path).read_text(encoding='utf-8'))
    if isinstance(inventory, dict):
        inventory = inventory.get('stations', inventory.get('station_inventory', []))
    reference = json.loads(Path(station_reference_path).read_text(encoding='utf-8'))
    result = build_rain_weekly(load_csv(csv_path, monitoring.get('source', 'senamhi')),
                              inventory, reference, monitoring, weights, department_regions)
    return {**result, 'retrieved_at': _retrieval_timestamp(csv_path)}
