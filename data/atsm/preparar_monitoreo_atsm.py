"""NOAA Niño 1+2 monitoring: closed months and completed current-month weeks.

Update to today's cutoff: python preparar_monitoreo_atsm.py
Explicit cutoff: python preparar_monitoreo_atsm.py --as-of 2026-10-06
"""
from datetime import date, datetime, timedelta, timezone
import argparse
import json
import math
import os
from pathlib import Path
import re
import tempfile
from urllib.request import urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HERE = Path(__file__).resolve().parent
MONTHLY_URL = 'https://www.cpc.ncep.noaa.gov/data/indices/sstoi.indices'
WEEKLY_URL = 'https://www.cpc.ncep.noaa.gov/data/indices/wksst9120.for'
REFERENCE_URL = 'https://www.cpc.ncep.noaa.gov/data/indices/'
EVENT_STARTS = {'1982/83': 1982, '1997/98': 1997, '2023/24': 2023, '2016/17': 2016}
MONTHS = dict(zip(('JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC'), range(1,13)))


def region_columns(index):
    """Monthly and weekly NOAA products order the regions differently."""
    regions = {'nino12': (2, 0), 'nino34': (8, 4)}
    if index not in regions:
        raise ValueError('Región NOAA no admitida')
    return regions[index]


def parse_monthly(text, index='nino12'):
    sst_column, _ = region_columns(index)
    result = {}
    for line in text.splitlines():
        fields = line.split()
        if not fields or not fields[0].isdigit():
            continue
        if len(fields) < sst_column + 2:
            raise ValueError('Fila mensual NOAA incompleta')
        year, month = int(fields[0]), int(fields[1])
        date(year, month, 1)
        key, value = f'{year:04d}-{month:02d}', float(fields[sst_column + 1])
        if key in result or not math.isfinite(value):
            raise ValueError('Fecha NOAA duplicada o anomalía no finita')
        result[key] = value
    return result


def weekly_source_rows(text, index='nino12'):
    """Tokenize every numeric field, including SST joined to negative SSTA."""
    _, sst_column = region_columns(index)
    if 'week centered' not in text.lower():
        raise ValueError('NOAA debe confirmar semanas centradas')
    result = []
    seen = set()
    pattern = re.compile(r'^\s*(\d{2})([A-Z]{3})(\d{4})\s+(.+)$')
    for line in text.splitlines():
        match = pattern.match(line)
        if not match:
            if re.match(r'^\s*\d{2}[A-Z]{3}\d{4}', line):
                raise ValueError('Fila semanal NOAA inválida')
            continue
        day, month, year, raw_values = match.groups()
        fields = re.findall(r'[+-]?\d+\.\d+', raw_values)
        invalid_tokens = re.sub(r'[+-]?\d+\.\d+', '', raw_values).strip()
        required_fields = 8 if index == 'nino34' else 2
        if len(fields) < required_fields or invalid_tokens:
            raise ValueError('Fila semanal NOAA incompleta')
        center = date(int(year), MONTHS[month], int(day))
        closing = (center + timedelta(days=3)).isoformat()
        sst, value = float(fields[sst_column]), float(fields[sst_column + 1])
        if closing in seen or not math.isfinite(value):
            raise ValueError('Semana NOAA duplicada o anomalía no finita')
        seen.add(closing)
        result.append((closing, sst, value))
    return sorted(result)


def parse_weekly(text, index='nino12'):
    return [(closing, anomaly) for closing, _, anomaly in weekly_source_rows(text, index)]


def parse_monthly_levels(text, index='nino12'):
    """Read NOAA's absolute SST column and its own implied monthly climatology."""
    anomalies = parse_monthly(text, index)
    sst_column, _ = region_columns(index)
    result = {}
    for line in text.splitlines():
        fields = line.split()
        if not fields or not fields[0].isdigit():
            continue
        key = f'{int(fields[0]):04d}-{int(fields[1]):02d}'
        sst = float(fields[sst_column])
        if not math.isfinite(sst) or not 0 < sst < 40:
            raise ValueError('Temperatura mensual NOAA inválida')
        result[key] = {'sst': sst, 'baseline': round(sst - anomalies[key], 2)}
    return result


def parse_weekly_levels(text, index='nino12'):
    """Keep weekly SST directly; monthly climatology must not offset weekly SSTA."""
    result = {}
    for closing, sst, anomaly in weekly_source_rows(text, index):
        if not math.isfinite(sst) or not 0 < sst < 40:
            raise ValueError('Temperatura semanal NOAA inválida')
        result[closing] = {'sst': sst, 'baseline': round(sst - anomaly, 2)}
    return result


def build_sst_payload(monthly, weekly, as_of, start_month):
    """SST levels and source reference, preserving anomaly monitoring completion rules.

    CPC identifies both source products as OISST.v2.1, 1991–2020. Monthly
    references are SST minus the published monthly anomaly. Weekly references
    vary seasonally within a month; their means stay separate from monthly ones.
    No historical snapshot anomaly is used to reconstruct absolute temperature.
    """
    today = date.fromisoformat(as_of)
    closed_months = {key: value for key, value in monthly.items()
                     if key < as_of[:7]}
    def level_rows(start):
        columns = {}
        for field in ('sst', 'baseline'):
            months = {key: value[field] for key, value in closed_months.items()}
            weeks = [(closing, value[field]) for closing, value in weekly.items()
                     if closing <= as_of]
            columns[field] = build_rows(months, weeks, today, start)
        return [{**row, 'sst_value': row['value'],
                 'baseline_value': columns['baseline'][index]['value']}
                for index, row in enumerate(columns['sst'])]
    reference = {}
    for month in range(1, 13):
        available = [key for key in closed_months if int(key[5:]) == month]
        if not available:
            raise ValueError('Climatología mensual NOAA incompleta')
        reference[month] = closed_months[max(available)]['baseline']
    offsets = list(range(21))
    series = {event: [monthly.get(f'{year + offset // 12:04d}-{offset % 12 + 1:02d}', {}).get('sst')
                      for offset in offsets] for event, year in EVENT_STARTS.items()}
    labels = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
    return {'calendar_nino12': {'months': [labels[offset % 12] for offset in offsets], 'series': series},
            'climatology': [reference[offset % 12 + 1] for offset in offsets],
            'reference_period': '1991–2020', 'reference_label': 'PROMEDIO NOAA 1991–2020',
            'source_url': MONTHLY_URL, 'reference_url': REFERENCE_URL,
            'reference_method': 'SST mensual menos ANOM de NOAA; último dato cerrado por mes calendario.',
            'frequency_note': 'Mes cerrado: SST mensual NOAA. Mes abierto: promedio simple de SST de semanas cerradas; avance, no pronóstico. La climatología semanal varía dentro del mes.',
            'rows': level_rows(start_month), 'chart_rows': level_rows(start_month[:4] + '-01')}


def build_rows(monthly, closed_weeks, today, start_month):
    """Use identical source and completion rules for charts and tables."""
    current = date.fromisoformat(start_month + '-01')
    if current > today:
        raise ValueError('Inicio posterior a fecha de corte')
    rows = []
    while current <= today:
        month = current.strftime('%Y-%m')
        next_month = date(current.year + (current.month == 12), current.month % 12 + 1, 1)
        if next_month <= today and monthly.get(month) is not None:
            value = monthly.get(month)
            row = {'month': month, 'value': value,
                   'status': 'monthly' if value is not None else 'missing',
                   'week_count': 0, 'through': (next_month - timedelta(days=1)).isoformat() if value is not None else None}
        else:
            available = [(closing, value) for closing, value in closed_weeks
                         if closing <= today.isoformat() and
                         (date.fromisoformat(closing) - timedelta(days=3)).strftime('%Y-%m') == month]
            row = {'month': month,
                   'value': sum(value for _, value in available) / len(available) if available else None,
                   'status': 'weekly' if available else 'missing',
                   'week_count': len(available), 'through': max(closing for closing, _ in available) if available else None}
        rows.append(row)
        current = next_month
    return rows


def build_payload(monthly, weekly, as_of='2026-10-06', start_month='2026-04',
                  monthly_levels=None, weekly_levels=None):
    today = date.fromisoformat(as_of)
    closed_weeks = [(closing, value) for closing, value in weekly if closing <= as_of]
    last_close = max((closing for closing, _ in closed_weeks), default=None)
    last_center = (date.fromisoformat(last_close) - timedelta(days=3)).isoformat() if last_close else None
    rows = build_rows(monthly, closed_weeks, today, start_month)
    chart_rows = build_rows(monthly, closed_weeks, today, start_month[:4] + '-01')
    weekly_rows = []
    for closing, value in sorted(closed_weeks):
        center = date.fromisoformat(closing) - timedelta(days=3)
        if center.strftime('%Y-%m') != as_of[:7]:
            continue
        levels = (weekly_levels or {}).get(closing, {})
        weekly_rows.append({'start': (center - timedelta(days=3)).isoformat(),
                            'center': center.isoformat(), 'end': closing, 'value': value,
                            'sst_value': levels.get('sst'),
                            'baseline_value': levels.get('baseline')})
    payload = {'as_of': as_of, 'start_month': start_month, 'index': 'Niño 1+2',
            'units': '°C', 'monthly_url': MONTHLY_URL, 'weekly_url': WEEKLY_URL,
            'last_week_center': last_center, 'last_week_close': last_close,
            'rows': rows, 'chart_rows': chart_rows, 'weekly_rows': weekly_rows}
    if monthly_levels is not None and weekly_levels is not None:
        sst = build_sst_payload(monthly_levels, weekly_levels, as_of, start_month)
        for key in ('rows', 'chart_rows'):
            level_rows = sst.pop(key)
            payload[key] = [{**row, 'sst_value': level_rows[index]['sst_value'],
                             'baseline_value': level_rows[index]['baseline_value']}
                            for index, row in enumerate(payload[key])]
        payload['sst'] = sst
    return payload


def current_cutoff():
    try:
        return datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    except ZoneInfoNotFoundError:
        # Zone database is optional on Windows; local date is the fallback.
        return date.today().isoformat()


def build_multi_payload(monthly_text, weekly_text, as_of='2026-10-06', start_month='2026-04'):
    """Build both regions from one pair of official sources, also usable offline."""
    regions = {}
    labels = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
    for index, label in (('nino12', 'Niño 1+2'), ('nino34', 'Niño 3.4')):
        monthly = parse_monthly(monthly_text, index)
        weekly = parse_weekly(weekly_text, index)
        if not monthly or not weekly:
            raise ValueError('Fuentes NOAA vacías; se conserva la última caché válida')
        payload = build_payload(monthly, weekly, as_of, start_month,
                                parse_monthly_levels(monthly_text, index),
                                parse_weekly_levels(weekly_text, index))
        calendar = {
            'months': [labels[offset % 12] for offset in range(21)],
            'series': {event: [monthly.get(f'{year + offset // 12:04d}-{offset % 12 + 1:02d}')
                               for offset in range(21)]
                       for event, year in EVENT_STARTS.items()},
        }
        if any(value is None for values in payload['sst']['calendar_nino12']['series'].values()
               for value in values):
            raise ValueError('Historia SST NOAA incompleta; se conserva la última caché válida')
        regions[index] = {**payload, 'index': label, 'calendar': calendar}
    return {**regions['nino12'], 'other_indices': {'nino34': regions['nino34']}}


def atomic_write(output, text):
    """Replace the complete cache atomically; clean temporary files on failure."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent,
                                         prefix=output.name + '.', suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def export_monitoring(as_of=None, start_month='2026-04'):
    as_of = as_of or current_cutoff()
    date.fromisoformat(as_of)
    texts = []
    for url in [MONTHLY_URL, WEEKLY_URL]:
        with urlopen(url, timeout=30) as response:
            text = response.read().decode('ascii')
        texts.append(text)
    payload = build_multi_payload(texts[0], texts[1], as_of, start_month)
    output = HERE / 'dashboard_atsm_actual.json'
    if output.exists():
        existing = json.loads(output.read_text(encoding='utf-8'))
        relevant = lambda value: {key: data for key, data in value.items() if key != 'as_of'}
        if relevant(existing) == relevant(payload):
            return existing
    serialized = json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2)
    snapshot_dir = HERE / 'monitoreo_noaa_snapshots'
    snapshot_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    for label, text in zip(('monthly', 'weekly'), texts):
        (snapshot_dir / f'{as_of}_{stamp}_{label}.txt').write_text(text, encoding='ascii')
    atomic_write(output, serialized)
    return payload


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', default=current_cutoff())
    parser.add_argument('--start-month', default='2026-04')
    args = parser.parse_args()
    print(json.dumps(export_monitoring(args.as_of, args.start_month), ensure_ascii=False, indent=2))
