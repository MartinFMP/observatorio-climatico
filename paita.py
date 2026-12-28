"""Read monthly Paita observations without changing the supplied workbook."""
from calendar import monthrange
from collections.abc import Collection, Mapping
from datetime import date, datetime
from math import isfinite
from numbers import Real
from pathlib import Path
import unicodedata

from openpyxl import load_workbook


EVENT_STARTS = {'1982/83': 1982, '1997/98': 1997, '2023/24': 2023, '2016/17': 2016}
MONTHS = ('Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic')


def _header(value):
    normalized = unicodedata.normalize('NFKD', str(value or '').strip().lower())
    return ''.join(character for character in normalized if not unicodedata.combining(character))


def _number(cell, row_number, label):
    value = cell.value
    if value is None or isinstance(value, str) and value.strip().lower() == 'nan':
        return None
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError(f'Paita: {label} inválida en fila {row_number}; use un número finito.')
    if label == 'Temperatura' and not 0 <= value <= 40:
        raise ValueError(f'Paita: Temperatura fuera de 0 a 40 °C en fila {row_number}.')
    return float(value)


def _read_records(source):
    """Read cached cells, rejecting formulas whose cached values are unavailable."""
    records = {}
    with source.open('rb') as stream, source.open('rb') as formula_stream:
        values = load_workbook(stream, read_only=True, data_only=True)
        formulas = load_workbook(formula_stream, read_only=True, data_only=False)
        try:
            candidates = []
            for sheet in values:
                first = next(sheet.iter_rows(max_row=1, values_only=True), ())
                headers = [_header(value) for value in first]
                if all(name in headers for name in ('fecha', 'anomalia', 'temperatura')):
                    candidates.append((sheet, headers))
            if len(candidates) != 1:
                raise ValueError('Paita: debe existir una sola hoja con Fecha, Anomalía y Temperatura.')
            sheet, headers = candidates[0]
            indices = [headers.index(name) for name in ('fecha', 'anomalia', 'temperatura')]
            formula_rows = formulas[sheet.title].iter_rows(min_row=2)
            for row_number, (row, formula_row) in enumerate(zip(sheet.iter_rows(min_row=2), formula_rows), 2):
                selected = [row[index] for index in indices]
                selected_formulas = [formula_row[index] for index in indices]
                if all(cell.value is None for cell in selected_formulas):
                    continue
                for cached, formula in zip(selected, selected_formulas):
                    if formula.data_type == 'f' and cached.value is None:
                        raise ValueError(f'Paita: fórmula sin resultado calculado en fila {row_number}; recalcule y guarde el Excel.')
                observed = selected[0].value
                if not isinstance(observed, (date, datetime)):
                    raise ValueError(f'Paita: Fecha inválida en fila {row_number}; use una fecha de Excel.')
                month = observed.strftime('%Y-%m')
                if month in records:
                    raise ValueError(f'Paita: mes duplicado {month} en fila {row_number}.')
                anomaly = _number(selected[1], row_number, 'Anomalía')
                temperature = _number(selected[2], row_number, 'Temperatura')
                records[month] = {'value': anomaly, 'sst_value': temperature,
                                  'baseline_value': temperature - anomaly
                                  if temperature is not None and anomaly is not None else None}
        finally:
            values.close()
            formulas.close()
    if not records:
        raise ValueError('Paita: el Excel no contiene observaciones mensuales.')
    return records


def _rows(records, start, cutoff):
    current = date.fromisoformat(start + '-01')
    result = []
    while current <= cutoff:
        month = current.strftime('%Y-%m')
        source = records.get(month, {'value': None, 'sst_value': None, 'baseline_value': None})
        present = source['value'] is not None or source['sst_value'] is not None
        closed = month < cutoff.strftime('%Y-%m')
        result.append({'month': month, **source,
                       'status': ('monthly' if closed else 'provisional') if present else 'missing',
                       'week_count': 0,
                       'through': date(current.year, current.month, monthrange(current.year, current.month)[1]).isoformat()
                       if present and closed else None})
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)
    return result


def _excluded_months(value):
    if not isinstance(value, Collection) or isinstance(value, (str, bytes, Mapping)):
        raise ValueError('Paita: excluded_months debe ser una colección de meses YYYY-MM.')
    for month in value:
        try:
            if not isinstance(month, str) or len(month) != 7:
                raise ValueError
            parsed = date.fromisoformat(month + '-01')
            if parsed.strftime('%Y-%m') != month:
                raise ValueError
        except ValueError as error:
            raise ValueError('Paita: los meses excluidos deben tener formato YYYY-MM válido.') from error
    return frozenset(value)


def load_paita(source: Path, as_of: str, excluded_months=()):
    """Return UI-compatible monthly anomalies, absolute SST, and Excel reference."""
    source = Path(source)
    cutoff = date.fromisoformat(as_of)
    excluded = _excluded_months(excluded_months)
    records = {month: value for month, value in _read_records(source).items()
               if month <= as_of[:7] and month not in excluded}
    labels = [MONTHS[offset % 12] for offset in range(21)]
    def history(field):
        return {'months': labels, 'series': {
            event: [records.get(f'{year + offset // 12:04d}-{offset % 12 + 1:02d}', {}).get(field)
                    for offset in range(21)] for event, year in EVENT_STARTS.items()}}
    reference = {}
    for month in range(1, 13):
        available = [key for key, row in records.items()
                     if int(key[5:]) == month and row['baseline_value'] is not None]
        reference[month] = records[max(available)]['baseline_value'] if available else None
    latest = max((month for month, row in records.items()
                  if row['value'] is not None or row['sst_value'] is not None), default=None)
    return {'as_of': as_of, 'start_month': '2026-04', 'index': 'Paita', 'units': '°C',
            'source_kind': 'excel', 'source_label': 'Excel de Paita', 'source_file': source.name,
            'monthly_url': '', 'weekly_url': '', 'last_week_center': None, 'last_week_close': None,
            'latest_month': latest, 'excluded_months': sorted(excluded),
            'rows': [row for row in _rows(records, '2026-04', cutoff) if row['month'] not in excluded],
            'chart_rows': [row for row in _rows(records, '2026-01', cutoff) if row['month'] not in excluded],
            'calendar': history('value'),
            'sst': {'calendar_nino12': history('sst_value'),
                    'climatology': [reference[offset % 12 + 1] for offset in range(21)],
                    'reference_period': '', 'reference_label': 'Promedio histórico',
                    'source_url': '', 'reference_url': '',
                    'reference_method': 'Temperatura menos Anomalía del Excel de Paita; última referencia disponible por mes calendario. El archivo no declara período de referencia.',
                    'frequency_note': 'Observaciones mensuales del Excel de Paita. El mes actual es provisional; el archivo no informa una fecha de corte diaria.'}}
