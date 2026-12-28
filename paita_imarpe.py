"""Read-only overlay of paired IMARPE daily Paita observations."""
from calendar import monthrange
from copy import deepcopy
from datetime import date, timedelta
from math import fsum, isfinite
from pathlib import Path
import re


SOURCE_ROOT = 'https://siofen-admin.imarpe.gob.pe/img/menuNivel5/'
TEMPERATURE_URL = SOURCE_ROOT + 'SIOFEN_MON_COM_EC_TSM_D_2.txt'
ANOMALY_URL = SOURCE_ROOT + 'SIOFEN_MON_COM_EC_ATSM_D_2.txt'


def load_paita_web(as_of, path=None, *, history_path=None, reference_path=None):
    """Build current Paita from the daily TSM and ATSM published by IMARPE.

    The two historical episodes are loaded from a read-only Excel snapshot.
    This runtime path never imports or opens a workbook. Current anomaly and
    SST use the same paired observed days; no missing anomaly is recalculated.
    """
    from SST.costa_imarpe import ROOT, load_coastal_imarpe, _source_history
    from paita_historicos import load_history
    from paita_referencia import load_paita_reference
    cutoff = date.fromisoformat(as_of)
    cache = Path(path) if path else ROOT / 'datos.json'
    payload = load_coastal_imarpe(cache)
    historical = load_history(history_path)
    reference_payload = load_paita_reference(reference_path, as_of=as_of)
    fixed_reference = reference_payload['monthly_values']
    station = next(item for item in payload['stations'] if item['id'] == 'paita')
    history = _source_history(payload, cache.parent / 'proofs').get('paita', {'ATSM': {}, 'TSM': {}})
    temperatures = history['TSM']
    anomalies = history['ATSM']
    paired = sorted(day for day, value in temperatures.items()
                    if day <= cutoff and value is not None and anomalies.get(day) is not None)
    records = {}
    for month in sorted({day.strftime('%Y-%m') for day in paired}):
        days = [day for day in paired if day.strftime('%Y-%m') == month]
        row = _period_row('month', days[0], days[-1], days, temperatures, anomalies)
        records[month] = {**row, 'month': month, 'source': 'IMARPE SIOFEN',
                          'source_day_count': len(days), 'week_count': 0,
                          'status': 'monthly' if month < as_of[:7] and
                          len(days) == monthrange(days[0].year, days[0].month)[1] else 'provisional'}
    def rows(start):
        current = date.fromisoformat(start + '-01')
        result = []
        while current <= cutoff:
            month = current.strftime('%Y-%m')
            result.append(records.get(month, {'month': month, 'value': None,
                'sst_value': None, 'baseline_value': None, 'status': 'missing', 'through': None, 'week_count': 0}))
            current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)
        return result
    labels = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
    def calendar(field):
        series = {
            event: [records.get(f'{year + offset // 12:04d}-{offset % 12 + 1:02d}', {}).get(field)
                    for offset in range(21)] for event, year in
            {'2023/24': 2023, '2016/17': 2016}.items()}
        return {'months': [labels[offset % 12] for offset in range(21)], 'series': {
            **series, **{event: [row[field] for row in event_rows]
                         for event, event_rows in historical['events'].items()}}}
    latest = max(records, default=None)
    current = records.get(latest)
    return {'as_of': as_of, 'start_month': '2026-04', 'index': 'Paita', 'units': '°C',
            'source_kind': 'imarpe', 'source_label': 'IMARPE SIOFEN',
            'source_file': '', 'monthly_url': station['anomaly_url'],
            'weekly_url': station['anomaly_url'], 'latest_month': latest,
            'last_week_center': None, 'last_week_close': None, 'excluded_months': [],
            'rows': rows('2026-04'), 'chart_rows': rows('2026-01'),
            'period_rows': _period_rows(paired, cutoff, temperatures, anomalies),
            'calendar': calendar('value'),
            'historical_source': historical['source'],
            'monthly_reference': reference_payload,
            'anomaly_method': 'Promedio de las ATSM diarias publicadas por IMARPE; sin recalcular anomalías.',
            'anomaly_method_note': 'Promedio de las ATSM diarias publicadas por IMARPE; sin recalcular anomalías.',
            'official_daily_anomaly_url': station['anomaly_url'],
            'retrieved_at': payload.get('consulted_at'),
            'imarpe': {'month': latest, 'through': current['through'],
                       'day_count': current['source_day_count'], 'temperature_url': station['temperature_url'],
                       'anomaly_url': station['anomaly_url'], 'station': 'Paita', 'baseline': station['baseline']}
                      if current else None,
            'sst': {'calendar_nino12': calendar('sst_value'),
                    'climatology': [fixed_reference[f'{offset % 12 + 1:02d}'] for offset in range(21)],
                    'reference_period': station['baseline'], 'reference_label': 'Promedio Histórico',
                    'source_url': station['temperature_url'],
                    'reference_url': next(item['url'] for item in reference_payload['sources'] if item['kind'] == 'anomaly'),
                    'reference_method': 'Referencia mensual fija derivada de los productos mensuales IMARPE, solo para la curva de Promedio Histórico de TSM. No se usa para recalcular la ATSM diaria.',
                    'frequency_note': 'Promedios de observaciones diarias disponibles publicadas por IMARPE.'}}


def _daily_records(path: Path, field: str):
    records = {}
    headers = []
    for line_number, line in enumerate(Path(path).read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if line.startswith('%'):
            headers.append(line)
            continue
        parts = line.split()
        try:
            if len(parts) != 4 or not all(re.fullmatch(r'\d+', part) for part in parts[:3]):
                raise ValueError('expected year month day value')
            observed = date(*(int(part) for part in parts[:3]))
            value = None if parts[3].lower() == 'nan' else float(parts[3])
            if value is not None and not isfinite(value):
                raise ValueError('expected finite value or NaN')
            if field == 'TSM' and value is not None and not 0 <= value <= 40:
                raise ValueError('temperature outside 0 to 40 Celsius')
            if observed in records:
                raise ValueError('duplicate date')
        except ValueError as error:
            raise ValueError(f'IMARPE {field}: invalid row {line_number}: {error}') from error
        records[observed] = value
    if not any(re.search(r'\bPaita\b', header, re.IGNORECASE) for header in headers):
        raise ValueError(f'IMARPE {field}: expected Paita station header.')
    if not any(re.fullmatch(r'%\s*yyyy\s+mm\s+dd\s+' + field, header, re.IGNORECASE)
               for header in headers):
        raise ValueError(f'IMARPE {field}: missing or incorrect field header.')
    if not records:
        raise ValueError(f'IMARPE {field}: no daily records.')
    return records


def _replace_month(rows, replacement):
    retained = [row for row in rows if row['month'] != replacement['month']]
    return sorted([*retained, deepcopy(replacement)], key=lambda row: row['month'])


def _period_row(kind, start, end, days, temperatures, anomalies):
    temperature = fsum(temperatures[day] for day in days) / len(days)
    anomaly = fsum(anomalies[day] for day in days) / len(days)
    return {'kind': kind, 'start': start.isoformat(), 'end': end.isoformat(),
            'through': days[-1].isoformat(), 'day_count': len(days),
            'value': anomaly, 'sst_value': temperature,
            'baseline_value': temperature - anomaly}


def _period_rows(paired, cutoff, temperatures, anomalies):
    """Closed Monday-Sunday periods followed by available current-week days."""
    current_month = cutoff.strftime('%Y-%m')
    days = [day for day in paired if day.strftime('%Y-%m') == current_month]
    if not days:
        return []
    monday = cutoff - timedelta(days=cutoff.weekday())
    start = cutoff.replace(day=1)
    weeks = []
    while start < monday:
        end = start + timedelta(days=6 - start.weekday())
        observed = [day for day in days if start <= day <= end]
        if observed:
            weeks.append(_period_row('week', start, end, observed, temperatures, anomalies))
        start = end + timedelta(days=1)
    daily = [_period_row('day', day, day, [day], temperatures, anomalies)
             for day in days if day >= monday]
    return [*weeks, *daily]


def apply_imarpe_daily(monitor, temperature_path: Path, anomaly_path: Path):
    """Overlay only the latest source month, never changing Excel historical data.

    Missing observations and unpaired dates are omitted from both means. The
    station's published daily anomalies retain their 1991-2020 baseline.
    """
    temperatures = _daily_records(temperature_path, 'TSM')
    anomalies = _daily_records(anomaly_path, 'ATSM')
    output = deepcopy(monitor)
    output['period_rows'] = []
    cutoff = date.fromisoformat(monitor['as_of'])
    # Choose before cutoff filtering: future source months must never cause an
    # older month to be substituted for the intended latest source month.
    latest_month = max(*temperatures, *anomalies).strftime('%Y-%m')
    paired = sorted(day for day, value in temperatures.items()
                    if day.strftime('%Y-%m') == latest_month and day <= cutoff
                    and value is not None and anomalies.get(day) is not None)
    if not paired:
        return output
    output['period_rows'] = _period_rows(paired, cutoff, temperatures, anomalies)
    temperature = fsum(temperatures[day] for day in paired) / len(paired)
    anomaly = fsum(anomalies[day] for day in paired) / len(paired)
    complete = len(paired) == monthrange(paired[0].year, paired[0].month)[1]
    through = paired[-1].isoformat()
    replacement = {'month': latest_month, 'value': anomaly, 'sst_value': temperature,
                   'baseline_value': temperature - anomaly, 'source_day_count': len(paired),
                   'through': through, 'source': 'IMARPE SIOFEN',
                   'status': 'monthly' if complete else 'provisional', 'week_count': 0}
    for key in ('rows', 'chart_rows'):
        output[key] = _replace_month(output[key], replacement)
    output['latest_month'] = max(latest_month, output.get('latest_month') or latest_month)
    output['source_label'] = 'Excel de Paita - avance IMARPE'
    output['imarpe'] = {'month': latest_month, 'through': through, 'day_count': len(paired),
                        'temperature_url': TEMPERATURE_URL, 'anomaly_url': ANOMALY_URL,
                        'station': 'Paita', 'baseline': '1991-2020',
                        'method': 'Promedio de observaciones diarias disponibles'}
    return output
