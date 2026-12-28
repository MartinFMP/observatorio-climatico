"""Read-only Excel extraction and independent stdlib historical snapshot loader."""
import argparse
from datetime import date, datetime
import hashlib
import json
from math import isfinite
from pathlib import Path
import re
from zoneinfo import ZoneInfo


DEFAULT_PATH = Path(__file__).with_name('Paita') / 'historicos.json'
EVENTS = {'1982/83': 1982, '1997/98': 1997}
NOTE = 'Históricos 1982/83 y 1997/98 tomados del Excel de Paita (anomalías y nivel).'


def _month(year, offset):
    return f'{year + offset // 12:04d}-{offset % 12 + 1:02d}'


def extract_history(source):
    """Return original values and cell provenance; never write the workbook.

    Optional Excel dependencies are imported only for this explicit extraction.
    Runtime dashboard rendering calls load_history, which uses stdlib alone.
    """
    from openpyxl import load_workbook
    from paita import _read_records, _header
    source = Path(source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    records = _read_records(source)
    with source.open('rb') as stream:
        workbook = load_workbook(stream, read_only=True, data_only=True)
        try:
            candidates = [(sheet, [_header(value) for value in next(sheet.iter_rows(max_row=1, values_only=True))])
                          for sheet in workbook]
            sheet, headers = next((sheet, headers) for sheet, headers in candidates
                                  if all(key in headers for key in ('fecha', 'anomalia', 'temperatura')))
            indices = {key: headers.index(key) for key in ('fecha', 'anomalia', 'temperatura')}
            positions = {row[indices['fecha']].strftime('%Y-%m'): number
                         for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2)
                         if isinstance(row[indices['fecha']], (date, datetime))}
            worksheet = sheet.title
        finally:
            workbook.close()
    source_info = {'file': source.name, 'sha256': digest, 'worksheet': worksheet,
                   'columns': {key: index + 1 for key, index in indices.items()},
                   'extracted_at': datetime.now(ZoneInfo('America/New_York')).isoformat(),
                   'note': NOTE, 'method': 'Read-only cached numeric Excel cells; no rounding or interpolation.'}
    events = {event: [{'month': _month(year, offset),
                      'value': records.get(_month(year, offset), {}).get('value'),
                      'sst_value': records.get(_month(year, offset), {}).get('sst_value'),
                      'source_row': positions.get(_month(year, offset))}
                     for offset in range(21)] for event, year in EVENTS.items()}
    source_info['rows'] = {event: [row['source_row'] for row in rows] for event, rows in events.items()}
    return {'schema_version': 1, 'source': source_info, 'events': events}


def load_history(path=None):
    """Validate snapshot numbers and periods without opening the source workbook."""
    payload = json.loads((Path(path) if path else DEFAULT_PATH).read_text(encoding='utf-8'))
    if payload.get('schema_version') != 1 or set(payload.get('events', {})) != set(EVENTS):
        raise ValueError('Paita: invalid historical event inventory')
    source = payload.get('source', {})
    if (Path(source.get('file', '')).name != source.get('file') or
            not re.fullmatch(r'[0-9a-f]{64}', source.get('sha256', '')) or
            not source.get('worksheet') or source.get('note') != NOTE or
            set(source.get('columns', {})) != {'fecha', 'anomalia', 'temperatura'}):
        raise ValueError('Paita: invalid historical source provenance')
    for event, year in EVENTS.items():
        rows = payload['events'][event]
        if len(rows) != 21 or [row.get('month') for row in rows] != [_month(year, i) for i in range(21)]:
            raise ValueError('Paita: invalid historical months')
        for row in rows:
            for field in ('value', 'sst_value'):
                value = row.get(field)
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                          or not isfinite(value)):
                    raise ValueError('Paita: historical values must be finite numbers or null')
            if row['sst_value'] is not None and not 0 <= row['sst_value'] <= 40:
                raise ValueError('Paita: historical SST outside valid range')
            if row.get('source_row') is not None and (type(row['source_row']) is not int or row['source_row'] < 2):
                raise ValueError('Paita: invalid source worksheet row')
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook', type=Path)
    parser.add_argument('--output', type=Path, default=DEFAULT_PATH)
    args = parser.parse_args()
    payload = extract_history(args.workbook)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    load_history(args.output)
    print(f'Paita: saved 42 original historical months to {args.output}')


if __name__ == '__main__': main()
