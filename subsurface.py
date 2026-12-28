"""Read the NOAA CPC monthly 0-300 m equatorial temperature anomaly snapshot.

No network access occurs at import or load. The CPC -99.99 sentinel, when
present, represents a missing observation; NaN and infinite input are invalid.
"""
from calendar import monthrange
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen


SOURCE_URL = ('https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/'
              'ocean/index/heat_content_index.txt')
EVENT_STARTS = {'1982/83': 1982, '1997/98': 1997, '2023/24': 2023, '2016/17': 2016}
COLUMNS = ('YR', 'MON', '130E-80W', '160E-80W', '180W-100W')


def _measurement(text, line_number):
    try:
        value = float(text)
    except ValueError as error:
        raise ValueError(f'Subsuperficial: valor inválido en línea {line_number}.') from error
    if value == -99.99:
        return None
    if not isfinite(value) or abs(value) > 10:
        raise ValueError(f'Subsuperficial: anomalía fuera de rango en línea {line_number}.')
    return value


def _read_records(path):
    return _parse_records(Path(path).read_text(encoding='utf-8-sig'))


def _parse_records(text):
    lines = text.splitlines()
    if (len(lines) < 3 or 'Upper 300m temperature Average anomaly' not in lines[0]
            or '1981-2010 Climatology (deg C)' not in lines[0]
            or tuple(lines[1].split()) != COLUMNS):
        raise ValueError('Subsuperficial: encabezado NOAA CPC no reconocido.')
    records = {}
    for line_number, line in enumerate(lines[2:], 3):
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 5:
            raise ValueError(f'Subsuperficial: se esperan cinco columnas en línea {line_number}.')
        try:
            observed = date(int(fields[0]), int(fields[1]), 1)
        except ValueError as error:
            raise ValueError(f'Subsuperficial: fecha inválida en línea {line_number}.') from error
        month = observed.strftime('%Y-%m')
        if month in records:
            raise ValueError(f'Subsuperficial: mes duplicado {month}.')
        values = tuple(_measurement(field, line_number) for field in fields[2:])
        records[month] = values[-1]
    if not records:
        raise ValueError('Subsuperficial: el archivo no contiene observaciones mensuales.')
    return records


def _retrieved_at(path):
    """Only report retrieval evidence that belongs to these exact source bytes."""
    source = Path(path)
    try:
        metadata = json.loads((source.parent / 'metadata.json').read_text(encoding='utf-8'))
        if not isinstance(metadata, dict) or metadata.get('source_url') != SOURCE_URL:
            return None
        if metadata.get('sha256') != sha256(source.read_bytes()).hexdigest():
            return None
        timestamp = metadata.get('retrieved_at')
        if not isinstance(timestamp, str):
            return None
        retrieved = datetime.fromisoformat(timestamp)
        return timestamp if retrieved.utcoffset() is not None else None
    except (OSError, UnicodeError, ValueError, TypeError):
        return None


def _atomic_write(path, contents):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.',
                                         suffix='.tmp', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def refresh_subsurface(path):
    """Fetch and validate CPC data before recording a successful consultation."""
    with urlopen(SOURCE_URL, timeout=30) as response:
        contents = response.read()
    _parse_records(contents.decode('utf-8-sig'))
    metadata = {'source_url': SOURCE_URL,
                'retrieved_at': datetime.now(timezone.utc).isoformat(),
                'sha256': sha256(contents).hexdigest()}
    output = Path(path)
    _atomic_write(output, contents)
    _atomic_write(output.parent / 'metadata.json',
                  json.dumps(metadata, ensure_ascii=False, indent=2).encode('utf-8'))
    return metadata


def _row(month, value):
    observed = date.fromisoformat(month + '-01')
    end = date(observed.year, observed.month, monthrange(observed.year, observed.month)[1])
    return {'month': month, 'value': value,
            'through': end.isoformat() if value is not None else None,
            'status': 'monthly' if value is not None else 'missing'}


def load_subsurface(path, as_of):
    """Return closed monthly anomalies for 180°-100°W, without interpolation."""
    cutoff = date.fromisoformat(as_of)
    records = _read_records(path)
    closed = {month: value for month, value in records.items()
              if month < cutoff.strftime('%Y-%m')}
    valid_months = [month for month, value in closed.items() if value is not None]
    calendar = {
        label: [closed.get(f'{year + offset // 12:04d}-{offset % 12 + 1:02d}')
                for offset in range(21)]
        for label, year in EVENT_STARTS.items()
    }
    return {
        'as_of': cutoff.isoformat(), 'source_url': SOURCE_URL,
        'retrieved_at': _retrieved_at(path),
        'source_label': 'NOAA CPC', 'baseline': '1981-2010',
        'depth': '0-300 m', 'longitude': '180°-100°O',
        'latest_month': max(valid_months) if valid_months else None,
        'rows': [_row(month, value) for month, value in sorted(closed.items())],
        'calendar': calendar,
        'chart_rows': [_row(month, value) for month, value in sorted(closed.items())
                       if month >= '2026-01'],
    }
