"""Reproducible Niño 1+2 subsurface anomalies from boxed NOAA GODAS data."""
from calendar import monthrange
from datetime import date, datetime, timedelta
import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import numpy as np

LAYERS = tuple((i, i + 50) for i in range(0, 300, 50))
BASELINE = (1991, 2020)


def depth_weights(depths, top, bottom):
    """Integrate a piecewise linear profile; hold its first node to the surface."""
    z = np.asarray(depths, dtype=float)
    if (z.ndim != 1 or len(z) < 2 or not np.isfinite(z).all()
            or np.any(np.diff(z) <= 0) or z[0] < 0
            or not 0 <= top < bottom <= z[-1]):
        raise ValueError('Invalid depths or layer bounds.')
    nodes = np.unique(np.r_[top, z[(z > top) & (z < bottom)], bottom])
    basis = np.eye(len(z))
    at_nodes = np.array([np.interp(nodes, z, row) for row in basis]).T
    return np.sum((at_nodes[:-1] + at_nodes[1:]) * np.diff(nodes)[:, None] / 2, axis=0) / (bottom - top)


def layer_mean(temperature, depths, lat, lon, top, bottom, support=None):
    """Area-weighted fixed-footprint layer mean; missing active cells stay missing."""
    values = np.asarray(temperature, dtype=float)
    latitude, longitude = np.asarray(lat), np.asarray(lon)
    if (values.ndim != 4 or values.shape != (values.shape[0], len(depths), len(latitude), len(longitude))
            or not np.isfinite(latitude).all() or not np.isfinite(longitude).all()
            or np.any((latitude < -10) | (latitude > 0))
            or np.any((longitude < 270) | (longitude > 280))):
        raise ValueError('Expected time/depth/lat/lon data within Niño 1+2.')
    vertical = depth_weights(depths, top, bottom)
    active = vertical > 0
    profiles = np.all(np.isfinite(values[:, active]), axis=1)
    wet = np.all(profiles, axis=0) if support is None else np.asarray(support, dtype=bool)
    if wet.shape != profiles.shape[1:]:
        raise ValueError('Invalid ocean support mask.')
    weights = np.broadcast_to(np.cos(np.deg2rad(latitude))[:, None], wet.shape) * wet
    total = float(weights.sum())
    if total == 0:
        return np.full(values.shape[0], np.nan)
    integrated = np.sum(np.where(np.isfinite(values[:, active]), values[:, active], 0)
                        * vertical[active][None, :, None, None], axis=1)
    means = np.sum(integrated * weights, axis=(1, 2)) / total
    complete = np.all(profiles[:, wet], axis=1)
    return np.where(complete, means, np.nan)


def monthly_anomalies(months, values):
    """Fixed 1991-2020 calendar-month reference, with all 30 years required."""
    dates = [date.fromisoformat(month + '-01') for month in months]
    data = np.asarray(values, dtype=float)
    if len(set(months)) != len(months) or data.shape != (len(months),):
        raise ValueError('Duplicate dates or invalid monthly values.')
    baseline = []
    for month in range(1, 13):
        selected = [i for i, day in enumerate(dates) if BASELINE[0] <= day.year <= BASELINE[1] and day.month == month]
        if len(selected) != 30 or not np.isfinite(data[selected]).all():
            raise ValueError(f'Incomplete 1991-2020 reference for month {month}.')
        baseline.append(float(np.mean(data[selected])))
    return data - np.array([baseline[day.month - 1] for day in dates]), baseline


def _atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     delete=False, suffix='.tmp') as handle:
        temporary = Path(handle.name)
        handle.write(text)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _source_arrays(directory):
    chunks = []
    for path in sorted((directory / 'data' / 'monthly').glob('*.npz')):
        _verify_cache(path)
        with np.load(path, allow_pickle=False) as data:
            chunks.append({key: data[key].copy() for key in data.files})
    if not chunks:
        raise ValueError('No boxed GODAS monthly files found.')
    reference = chunks[0]
    for chunk in chunks[1:]:
        if any(not np.array_equal(chunk[key], reference[key]) for key in ('depth', 'lat', 'lon')):
            raise ValueError('GODAS grids differ between years.')
    months = np.concatenate([chunk['months'] for chunk in chunks]).astype(str).tolist()
    if len(set(months)) != len(months) or months != sorted(months):
        raise ValueError('Monthly data must be unique and ordered.')
    return reference, months, np.concatenate([chunk['temperature'] for chunk in chunks])


def _verify_cache(path):
    metadata = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    if metadata.get('sha256') != sha256(path.read_bytes()).hexdigest():
        raise ValueError(f'GODAS source checksum mismatch: {path.name}')


def _number(value):
    return float(value) if np.isfinite(value) else None


def build_database(directory=None):
    """Write long-format history and small JSON runtime database after validation."""
    directory = Path(directory) if directory else Path(__file__).resolve().parent
    grid, months, temperature = _source_arrays(directory)
    baseline_indices = [i for i, month in enumerate(months) if '1991-01' <= month <= '2020-12']
    layers, history = {}, []
    for top, bottom in LAYERS:
        weights = depth_weights(grid['depth'], top, bottom)
        wet = np.isfinite(temperature[baseline_indices][:, weights > 0]).all(axis=(0, 1))
        if not wet.any():
            raise ValueError('No complete ocean cells in the reference period.')
        values = layer_mean(temperature, grid['depth'], grid['lat'], grid['lon'], top, bottom, wet)
        anomalies, baseline = monthly_anomalies(months, values)
        key = f'{top}-{bottom}'
        records = []
        for month, value, anomaly in zip(months, values, anomalies):
            row = {'month': month, 'temperature': _number(value), 'value': _number(anomaly),
                   'baseline_value': baseline[int(month[-2:]) - 1]}
            records.append(row)
            history.append({'month': month, 'depth_top_m': top, 'depth_bottom_m': bottom,
                            'temperature_c': row['temperature'], 'reference_c': row['baseline_value'],
                            'anomaly_c': row['value'], 'ocean_cells': int(wet.sum())})
        layers[key] = {'depth': key + ' m', 'records': records, 'baseline_monthly': baseline,
                       'ocean_cells': int(wet.sum()), 'pentads': _pentads(directory, grid, wet, top, bottom, baseline)}
    retrieved = _last_consultation(directory)
    database = {'schema_version': 1, 'region': 'Niño 1+2', 'latitude': '10°S-0°',
                'longitude': '90°-80°O', 'baseline': '1991-2020', 'units': '°C',
                'source_label': 'NOAA GODAS',
                'source_url': 'https://www.cpc.ncep.noaa.gov/products/GODAS/',
                'retrieved_at': retrieved, 'layers': layers}
    import io
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=list(history[0]))
    writer.writeheader()
    writer.writerows(history)
    _write_stata(directory / 'historia_subsuperficial.dta', history)
    _atomic_text(directory / 'historia_subsuperficial.csv', output.getvalue())
    _atomic_text(directory / 'indice_subsuperficial.json', json.dumps(database, ensure_ascii=False, indent=2, allow_nan=False))
    return database


def _write_stata(path, history):
    """Export the same long-format observations, with a Stata monthly date."""
    import pandas as pd
    frame = pd.DataFrame(history)
    frame['month'] = pd.to_datetime(frame['month'], format='%Y-%m')
    temporary = path.with_suffix('.tmp.dta')
    try:
        frame.to_stata(temporary, write_index=False, version=118,
                       convert_dates={'month': 'tm'},
                       data_label='NOAA GODAS - Nino 1+2 - 50 m layers - 1991-2020 reference')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _last_consultation(directory):
    stamps = []
    for path in (directory / 'data').rglob('*.json'):
        metadata = json.loads(path.read_text(encoding='utf-8'))
        stamp = metadata.get('retrieved_at')
        if stamp:
            parsed = datetime.fromisoformat(stamp)
            if parsed.utcoffset() is None:
                raise ValueError('Source retrieval date requires timezone.')
            stamps.append(parsed)
    return max(stamps).isoformat() if stamps else None


def _pentads(directory, grid, wet, top, bottom, baseline):
    rows = []
    for path in sorted((directory / 'data' / 'pentad').glob('*.npz')):
        _verify_cache(path)
        with np.load(path, allow_pickle=False) as data:
            if any(not np.allclose(data[key], grid[key], atol=0.001) for key in ('depth', 'lat', 'lon')):
                raise ValueError('Pentad and monthly grids differ.')
            values = layer_mean(data['temperature'], data['depth'], data['lat'], data['lon'], top, bottom, wet)
            end = str(data['end'].item())
            start = str(data['start'].item())
            # Monthly reference interpolated at the pentad midpoint, not CPC's pentad climatology.
            middle = date.fromisoformat(start) + (date.fromisoformat(end) - date.fromisoformat(start)) / 2
            reference = _seasonal_reference(middle, baseline)
            rows.append({'start': start, 'end': end, 'through': end, 'kind': 'pentad',
                         'temperature': _number(values[0]), 'baseline_value': reference,
                         'value': _number(values[0] - reference)})
    return rows


def _seasonal_reference(day, baseline):
    """Linear interpolation between actual midpoints of adjacent calendar months."""
    year = day.year
    anchors = [date(y, m, 1) + timedelta(days=(monthrange(y, m)[1] - 1) / 2)
               for y in (year - 1, year, year + 1) for m in range(1, 13)]
    return float(np.interp(day.toordinal(), [a.toordinal() for a in anchors], baseline * 3))
