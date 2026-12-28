"""Latest original NOAA global SST map and reproducible historical comparisons.

Authoring uses NOAA OPeNDAP subsets. Loading a built dashboard uses stdlib only.
The current map's pixels are never digitized, recolored or synthesized.
"""
from __future__ import annotations

import argparse
import base64
import calendar
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import warnings

ROOT = Path(__file__).resolve().parent / 'global'
PPT_URL = 'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt'
DATA_PAGE = 'https://psl.noaa.gov/data/gridded/data.noaa.oisst.v2.highres.html'
INDEX_URL = 'https://www.cpc.ncep.noaa.gov/data/indices/ersst5.nino.mth.91-20.ascii'
INDEX_FILE = 'ersst5_nino_mth_91_20.txt'
PEAK_CRITERION = 'Maximum monthly Nino 1+2 ERSSTv5 anomaly (1991-2020), July-June event; 28 days ending on the last day of the selected month; earliest month wins ties'
COMPARABILITY_NOTE = 'Históricos seleccionados por máxima anomalía mensual Niño 1+2 de NOAA.'
DAP = 'https://psl.noaa.gov/thredds/dodsC/Datasets/noaa.oisst.v2.highres/'
LAND_URL = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson'
MONTHS = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()
VERIFIED_PERIODS = {
    # Read directly from the unchanged NOAA raster on 22 October 2026.
    'c74d33657d1fdbce2e2f8f76259de3295e975eed3cfde7fa618c367f4bfeea68':
        ('2026-09-20', '2026-10-17'),
}


def _day(value=None):
    if value is None:
        return datetime.now(timezone.utc).date()
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def validate_period(start, end, as_of=None):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if (last - first).days != 27 or last > _day(as_of):
        raise ValueError('El mapa debe identificar 28 dias completos, sin fechas futuras')
    return start, end


def parse_period(text):
    fields = re.search(r'(\d{1,2})\s+([A-Z]{3})\s+(\d{4})\s*[-–—]\s*(\d{1,2})\s+([A-Z]{3})\s+(\d{4})', text.upper())
    if not fields:
        raise ValueError('Fechas del raster NOAA no reconocidas: verificar visualmente')
    d1, m1, y1, d2, m2, y2 = fields.groups()
    try:
        start = date(int(y1), MONTHS.index(m1) + 1, int(d1)).isoformat()
        end = date(int(y2), MONTHS.index(m2) + 1, int(d2)).isoformat()
    except (ValueError, IndexError) as exc:
        raise ValueError('Fecha del raster NOAA no valida') from exc
    return validate_period(start, end)


def extract_global(raw):
    """Extract the original embedded Traditional Global SST PNG, not a slide shot."""
    import olefile
    from SST.presentacion import _walk, _texts, _picture_refs, MONTHS as months
    if not raw.startswith(bytes.fromhex('d0cf11e0a1b11ae1')):
        raise ValueError('La respuesta NOAA no es un PPT binario')
    with olefile.OleFileIO(io.BytesIO(raw)) as document:
        records = list(_walk(document.openstream('PowerPoint Document').read()))
        pictures = document.openstream('Pictures').read()
    slides = [body for _, kind, body in records if kind == 1006]
    selected = [(i + 1, slide) for i, slide in enumerate(slides) if any(
        'Global SST Departures' in text and 'Traditional SST Anomalies' in text
        for text in _texts(slide))]
    if len(selected) != 1:
        raise ValueError('No se identifica unicamente el mapa global tradicional')
    number, slide = selected[0]
    store = [body for _, kind, body in records if kind == 0xF007]
    candidates = []
    for ref in _picture_refs(slide):
        entry = store[ref - 1]
        if entry[0] != 6:
            continue
        offset = struct.unpack_from('<I', entry, 28)[0]
        _, _, size = struct.unpack_from('<HHI', pictures, offset)
        record = pictures[offset + 8:offset + 8 + size]
        start = record.find(b'\x89PNG\r\n\x1a\n')
        if start >= 0 and record.endswith(b'IEND\xaeB`\x82'):
            from PIL import Image
            image = record[start:]
            raster = Image.open(io.BytesIO(image))
            width, height = raster.size
            # The template background is also full-size PNG, but has only a
            # handful of shades. The SST map has hundreds of distinct colors.
            if width >= 500 and height >= 300 and raster.convert('RGBA').convert('RGB').getcolors(128) is None:
                candidates.append(image)
    if len(candidates) != 1:
        raise ValueError('Cambio de plantilla global NOAA: revisar antes de actualizar')
    issue = [text.strip() for text in _texts(slides[0]) if re.fullmatch(r'\d{1,2} [A-Za-z]+ \d{4}', text.strip())]
    if len(issue) != 1:
        raise ValueError('Fecha del informe NOAA no reconocida')
    day, month, year = issue[0].split()
    return {'image': candidates[0], 'slide_number': number,
            'report_date': date(int(year), months[month], int(day)).isoformat()}


def image_period(raw):
    known = VERIFIED_PERIODS.get(hashlib.sha256(raw).hexdigest())
    if known:
        return known
    executable = os.environ.get('TESSERACT_CMD') or shutil.which('tesseract')
    windows_binary = Path('C:/Program Files/Tesseract-OCR/tesseract.exe')
    if not executable and windows_binary.is_file():
        executable = str(windows_binary)
    if executable:
        from PIL import Image
        image = Image.open(io.BytesIO(raw))
        crop = image.crop((0, 0, image.width, min(75, image.height)))
        crop = crop.resize((crop.width * 3, crop.height * 3))
        buffer = io.BytesIO()
        crop.save(buffer, format='PNG')
        result = subprocess.run([executable, 'stdin', 'stdout', '--psm', '6'],
                                input=buffer.getvalue(), capture_output=True, timeout=30, check=True)
        return parse_period(result.stdout.decode('utf-8'))
    raise ValueError('Nuevo raster NOAA: instalar Tesseract para leer fechas o verificar --period-start/--period-end')


def crop_current(raw):
    """Remove only blank lower canvas; retain the original title, map and legend."""
    from PIL import Image
    import numpy as np
    image = Image.open(io.BytesIO(raw)).convert('RGB')
    ink = (np.asarray(image) < 240).any(axis=2).any(axis=1)
    rows = np.flatnonzero(ink)
    if not len(rows):
        raise ValueError('Raster NOAA vacio')
    bottom = min(image.height, int(rows[-1]) + 13)
    output = io.BytesIO()
    image.crop((0, 0, image.width, bottom)).save(output, format='PNG')
    return output.getvalue(), [0, 0, image.width, bottom]


def historical_window(start, end, season_year):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if (last - first).days != 27:
        raise ValueError('El intervalo de comparacion debe contener 28 dias')
    target_year = season_year + (last.month < 7)
    target_day = min(last.day, calendar.monthrange(target_year, last.month)[1])
    historical_end = date(target_year, last.month, target_day)
    return (historical_end - timedelta(days=27)).isoformat(), historical_end.isoformat()


def select_event_peak(raw, season_year):
    """Choose an objective ENSO-intensity maximum, not global mean warming."""
    import math
    observations = {}
    lines = raw.decode('ascii').splitlines()
    if not lines or lines[0].split() != ['YR', 'MON', 'NINO1+2', 'ANOM', 'NINO3', 'ANOM', 'NINO4', 'ANOM', 'NINO3.4', 'ANOM']:
        raise ValueError('Columnas del indice mensual NOAA no reconocidas')
    for line in lines:
        fields = line.split()
        if len(fields) != 10 or not fields[0].isdigit():
            continue
        year, month = int(fields[0]), int(fields[1])
        if (year == season_year and month >= 7) or (year == season_year + 1 and month <= 6):
            value = float(fields[3])
            if not 1 <= month <= 12 or not math.isfinite(value) or not -10 <= value <= 10 or (year, month) in observations:
                raise ValueError('Indice mensual NOAA invalido o duplicado')
            observations[(year, month)] = value
    if len(observations) != 12:
        raise ValueError('El episodio requiere sus 12 meses NOAA completos')
    (year, month), value = min(observations.items(), key=lambda item: (-item[1], item[0]))
    last = date(year, month, calendar.monthrange(year, month)[1])
    return {'period_start': (last - timedelta(days=27)).isoformat(), 'period_end': last.isoformat(),
            'peak_index_name': 'Niño 1+2', 'peak_index_month': f'{year}-{month:02}',
            'peak_index_anomaly': value, 'peak_index_reference_period': '1991-2020',
            'peak_index_source_url': INDEX_URL, 'selection_criterion': PEAK_CRITERION,
            'method_note': f'Máxima Intensidad del Episodio Según Niño 1+2: {year}-{month:02} ({value:+.2f} °C).'}


def fetch_index():
    import requests
    response = requests.get(INDEX_URL, timeout=(15, 60))
    response.raise_for_status()
    return response.content


def daily_departure_mean(actual, climatology):
    import numpy as np
    actual, climatology = np.asarray(actual), np.asarray(climatology)
    if actual.shape != climatology.shape or actual.ndim != 3 or not actual.shape[0]:
        raise ValueError('Campos diarios de TSM y climatologia no coinciden')
    difference = actual - climatology
    complete = np.isfinite(difference).all(axis=0)
    return np.where(complete, np.mean(difference, axis=0), np.nan)


def _read_subset(url, start, end, climatology=False):
    import netCDF4
    import numpy as np
    with netCDF4.Dataset(url) as dataset:
        variable = dataset.variables['sst']
        coordinate = dataset.variables['time']
        if climatology and getattr(coordinate, 'climo_period', None) != '1991/01/01 - 2020/12/31':
            raise ValueError('La climatologia NOAA no certifica la referencia 1991-2020')
        times = netCDF4.num2date(coordinate[:], coordinate.units)
        wanted = [(date.fromisoformat(start) + timedelta(days=i))
                  for i in range((date.fromisoformat(end) - date.fromisoformat(start)).days + 1)]
        keys = [(t.month, t.day) if climatology else (t.year, t.month, t.day) for t in times]
        needed = [(d.month, d.day) if climatology else (d.year, d.month, d.day) for d in wanted]
        if any(key not in keys for key in needed):
            raise ValueError('NOAA no contiene los 28 dias requeridos')
        indices = [keys.index(key) for key in needed]
        latitudes = np.asarray(dataset.variables['lat'][:])
        longitude = np.asarray(dataset.variables['lon'][::4])
        lat_indices = np.flatnonzero((latitudes >= -60) & (latitudes <= 60))[::4]
        # One remote hyperslab, not 28 full-resolution global downloads.
        values = variable[indices, slice(int(lat_indices[0]), int(lat_indices[-1]) + 1, 4), ::4]
        return np.ma.asarray(values).filled(np.nan).astype('float32'), latitudes[lat_indices], longitude


def fetch_historical(start, end):
    """28 exact daily SST fields minus matching NOAA 1991-2020 daily normals."""
    import numpy as np
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    day_count = (last - first).days + 1
    if day_count != 28:
        raise ValueError('La comparacion historica requiere 28 dias completos')
    chunks, actual_urls = [], []
    for year in range(first.year, last.year + 1):
        actual_url = DAP + f'sst.day.mean.{year}.nc'
        left, right = max(first, date(year, 1, 1)), min(last, date(year, 12, 31))
        chunk, lat, lon = _read_subset(actual_url, left.isoformat(), right.isoformat())
        chunks.append(chunk)
        actual_urls.append(actual_url)
    actual = np.concatenate(chunks)
    climate_url = DAP + 'sst.day.mean.ltm.1991-2020.nc'
    climate, clat, clon = _read_subset(climate_url, start, end, True)
    if not np.array_equal(lat, clat) or not np.array_equal(lon, clon):
        raise ValueError('Mallas NOAA no coinciden')
    mean = daily_departure_mean(actual, climate)
    proof = io.BytesIO()
    np.savez_compressed(proof, sst=actual, climatology=climate, anomaly=mean,
                        lat=lat, lon=lon, dates=np.array([(first + timedelta(days=i)).isoformat() for i in range(day_count)]))
    return mean, lat, lon, proof.getvalue(), [*actual_urls, climate_url]


def render_historical(mean, lat, lon, start, end, land):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.patches import Polygon
    import numpy as np
    colors = ['#0065d4', '#187ff0', '#379ff0', '#80c9f4', '#d5f9f8', '#f5faad', '#ffc638', '#ff8c20', '#ff3c00', '#ee0000']
    boundaries = [-4, -3, -2, -1, -.5, 0, .5, 1, 2, 3, 4]
    cmap = ListedColormap(colors)
    cmap.set_bad('white')
    fig, axis = plt.subplots(figsize=(9.27, 5.0), dpi=120)
    x = np.where(lon < 30, lon + 360, lon)
    order = np.argsort(x)
    drawing = axis.pcolormesh(x[order], lat, mean[:, order], cmap=cmap,
                             norm=BoundaryNorm(boundaries, len(colors)), shading='nearest', rasterized=True)
    for feature in land['features']:
        geometry = feature['geometry']
        polygons = [geometry['coordinates']] if geometry['type'] == 'Polygon' else geometry['coordinates']
        for polygon in polygons:
            coordinates = np.asarray(polygon[0])
            for offset in (0, 360):
                axis.add_patch(Polygon(coordinates + [offset, 0], facecolor='white', edgecolor='#27313d', linewidth=.45))
    axis.set(xlim=(30, 390), ylim=(-60, 60))
    ticks = list(range(30, 391, 30))
    labels = [f'{t}E' if t < 180 else '180' if t == 180 else f'{360-t}W' if t < 360 else '0' if t == 360 else f'{t-360}E' for t in ticks]
    axis.set_xticks(ticks, labels)
    axis.set_yticks(range(-60, 61, 20), ['60S', '40S', '20S', 'EQ', '20N', '40N', '60N'])
    axis.tick_params(labelsize=9, length=3)
    axis.grid(alpha=.15, linewidth=.5)
    axis.set_title(f'Average SST Anomalies (°C)\n{start} - {end}', fontsize=13, weight='bold', pad=12)
    colorbar = fig.colorbar(drawing, ax=axis, orientation='horizontal', fraction=.07, pad=.13, extend='both', ticks=boundaries[1:-1])
    colorbar.ax.tick_params(labelsize=9)
    fig.text(.5, .025, 'NOAA OISST · Daily anomalies averaged over 28 days · Reference: 1991-2020', ha='center', fontsize=8, color='#46566c')
    fig.subplots_adjust(left=.065, right=.98, top=.81, bottom=.14)
    output = io.BytesIO()
    fig.savefig(output, format='png', facecolor='white')
    plt.close(fig)
    return output.getvalue()


def fetch_ppt():
    import requests
    response = requests.get(PPT_URL, timeout=(15, 120))
    response.raise_for_status()
    return response.content


def _proof(name, raw, url, **extra):
    return {'file': name, 'sha256': hashlib.sha256(raw).hexdigest(), 'url': url, **extra}


def refresh(directory=ROOT, as_of=None, period_start=None, period_end=None):
    from SST.presentacion import _replace_cache
    import requests
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if bool(period_start) != bool(period_end):
        raise ValueError('Indicar ambas fechas verificadas del raster NOAA')
    raw = fetch_ppt()
    extracted = extract_global(raw)
    start, end = validate_period(period_start, period_end, as_of) if period_start and period_end else image_period(extracted['image'])
    validate_period(start, end, as_of)
    if end > extracted['report_date'] or extracted['report_date'] > _day(as_of).isoformat():
        raise ValueError('Cronologia del PPT NOAA no valida')
    previous = load_global_sst(root=directory.parent, as_of=as_of) if (directory / 'metadata.json').is_file() else None
    if previous and previous['current']['period_end'] > end:
        raise ValueError('NOAA devolvio un mapa mas antiguo; se conserva el vigente')
    cropped, box = crop_current(extracted['image'])
    files = {'weekly_enso.ppt': raw, 'current_original.png': extracted['image'], 'current.png': cropped}
    sources = [_proof(name, value, PPT_URL) for name, value in files.items()]
    retrieved = datetime.now(timezone.utc).isoformat()
    current = {'season': f'{date.fromisoformat(end).year - (date.fromisoformat(end).month < 7)}/{str(date.fromisoformat(end).year + (date.fromisoformat(end).month >= 7))[-2:]}',
               'image_file': 'current.png', 'image_sha256': hashlib.sha256(cropped).hexdigest(),
               'period_start': start, 'period_end': end, 'source_url': PPT_URL,
               'report_date': extracted['report_date'], 'slide_number': extracted['slide_number'],
               'method': 'original_noaa_ppt', 'reference_period': None, 'crop_box': box}
    land_path = Path(__file__).resolve().parent.parent / 'assets/world_land.json'
    if land_path.is_file():
        land_raw = land_path.read_bytes()
    else:
        response = requests.get(LAND_URL, timeout=(15, 60))
        response.raise_for_status()
        land_raw = response.content
    land = json.loads(land_raw)
    files['land_original.json'] = land_raw
    sources.append(_proof('land_original.json', land_raw, LAND_URL))
    historical = []
    index_raw = None
    for year in (1997, 1982):
        season = f'{year}/{str(year + 1)[-2:]}'
        filename = f'historical_{year}.png'
        proof_name = f'oisst_subset_{year}.npz'
        prior = next((p for p in previous.get('historical', []) if p['season'] == season), None) if previous else None
        if prior and prior.get('peak_index_month') and prior.get('selection_criterion') == PEAK_CRITERION:
            png, proof = (directory / filename).read_bytes(), (directory / proof_name).read_bytes()
            query_urls = prior['data_urls']
            first, last = prior['period_start'], prior['period_end']
            if index_raw is None:
                index_raw = (directory / INDEX_FILE).read_bytes()
        else:
            prior = None
            if index_raw is None:
                index_raw = fetch_index()
            peak = select_event_peak(index_raw, year)
            first, last = peak['period_start'], peak['period_end']
            mean, lat, lon, proof, query_urls = fetch_historical(first, last)
            png = render_historical(mean, lat, lon, first, last, land)
        files[filename], files[proof_name] = png, proof
        sources += [_proof(filename, png, DATA_PAGE), _proof(proof_name, proof, query_urls[0], data_urls=query_urls)]
        panel = dict(prior) if prior else {**peak, 'season': season, 'image_file': filename,
                           'image_sha256': hashlib.sha256(png).hexdigest(), 'period_start': first,
                           'period_end': last, 'source_url': DATA_PAGE, 'reference_period': '1991-2020',
                           'method': 'noaa_oisst_daily_mean', 'sampling': '1 degree sample of 0.25 degree NOAA grid',
                           'data_urls': query_urls, 'proof_file': proof_name}
        historical.append({key: value for key, value in {**panel, 'static_event_reference': True}.items() if key != 'image_data_url'})
    files[INDEX_FILE] = index_raw
    sources.append(_proof(INDEX_FILE, index_raw, INDEX_URL))
    metadata = {'schema_version': 1, 'retrieved_at': retrieved, 'current': current,
                'historical': historical, 'sources': sources,
                'historical_period_alignment': 'Fixed event snapshots at maximum monthly Nino 1+2 intensity, independent of current-map dates',
                'historical_selection_criterion': PEAK_CRITERION,
                'historical_images_static': True,
                'comparability_note': COMPARABILITY_NOTE}
    files['metadata.json'] = (json.dumps(metadata, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    _replace_cache(directory, files)
    return metadata


def rebuild_historical_peaks(directory=ROOT):
    """Explicit, atomic replacement of event references; no current PPT download."""
    from SST.presentacion import _replace_cache
    directory = Path(directory)
    if load_global_sst(directory.parent) is None:
        raise ValueError('Se necesita la cache global verificada antes de revisar los historicos')
    metadata = json.loads((directory / 'metadata.json').read_text(encoding='utf-8'))
    raw = fetch_index()
    land = json.loads((directory / 'land_original.json').read_bytes())
    files = {INDEX_FILE: raw}
    replaced = {INDEX_FILE, 'historical_1997.png', 'historical_1982.png', 'oisst_subset_1997.npz', 'oisst_subset_1982.npz'}
    sources = [source for source in metadata['sources'] if source['file'] not in replaced]
    sources.append(_proof(INDEX_FILE, raw, INDEX_URL))
    panels = []
    for year in (1997, 1982):
        peak = select_event_peak(raw, year)
        start, end = peak['period_start'], peak['period_end']
        mean, lat, lon, proof, urls = fetch_historical(start, end)
        png = render_historical(mean, lat, lon, start, end, land)
        image_file, proof_file = f'historical_{year}.png', f'oisst_subset_{year}.npz'
        files[image_file], files[proof_file] = png, proof
        sources += [_proof(image_file, png, DATA_PAGE), _proof(proof_file, proof, urls[0], data_urls=urls)]
        panels.append({**peak, 'season': f'{year}/{str(year + 1)[-2:]}', 'image_file': image_file,
                       'image_sha256': hashlib.sha256(png).hexdigest(), 'source_url': DATA_PAGE,
                       'reference_period': '1991-2020', 'method': 'noaa_oisst_daily_mean',
                       'sampling': '1 degree sample of 0.25 degree NOAA grid', 'data_urls': urls,
                       'proof_file': proof_file, 'static_event_reference': True})
    revised = {**metadata, 'historical': panels, 'sources': sources,
               'historical_selection_criterion': PEAK_CRITERION,
               'historical_period_alignment': 'Fixed event snapshots at maximum monthly Nino 1+2 intensity, independent of current-map dates',
               'historical_selected_at': datetime.now(timezone.utc).isoformat(),
               'comparability_note': COMPARABILITY_NOTE}
    files['metadata.json'] = (json.dumps(revised, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    _replace_cache(directory, files)
    return revised


def load_global_sst(root=None, as_of=None):
    base = Path(root) if root is not None else ROOT.parent
    if (base / 'SST').is_dir():
        base = base / 'SST'
    directory = base / 'global'
    if not (directory / 'metadata.json').is_file():
        return None
    metadata = json.loads((directory / 'metadata.json').read_text(encoding='utf-8'))
    if metadata.get('schema_version') != 1:
        raise ValueError('Version global SST no reconocida')
    proof_names = {source['file'] for source in metadata['sources']}
    for source in metadata['sources']:
        name = source['file']
        if Path(name).name != name or '/' in name or '\\' in name:
            raise ValueError('Ruta de prueba SST global no valida')
        path = directory / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
            raise ValueError(f'Prueba SST global ausente o alterada: {name}')
    queried = datetime.fromisoformat(metadata['retrieved_at'])
    if queried.utcoffset() is None:
        raise ValueError('Consulta global SST sin zona horaria')
    current = metadata['current']
    validate_period(current['period_start'], current['period_end'], as_of)
    result = {**metadata}
    for key in ('current', 'historical'):
        panels = [metadata[key]] if key == 'current' else metadata[key]
        embedded = []
        for panel in panels:
            if panel['image_file'] not in proof_names:
                raise ValueError('Imagen SST global sin prueba de origen')
            raw = (directory / panel['image_file']).read_bytes()
            if not raw.startswith(b'\x89PNG\r\n\x1a\n') or hashlib.sha256(raw).hexdigest() != panel['image_sha256']:
                raise ValueError('Imagen SST global alterada')
            embedded.append({**panel, 'image_data_url': 'data:image/png;base64,' + base64.b64encode(raw).decode('ascii')})
        result[key] = embedded[0] if key == 'current' else embedded
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep-cache-on-error', action='store_true')
    parser.add_argument('--period-start')
    parser.add_argument('--period-end')
    parser.add_argument('--as-of')
    parser.add_argument('--rebuild-historical-peaks', action='store_true')
    args = parser.parse_args()
    try:
        metadata = rebuild_historical_peaks() if args.rebuild_historical_peaks else refresh(as_of=args.as_of, period_start=args.period_start, period_end=args.period_end)
        print(f"Global SST: {metadata['current']['period_start']} - {metadata['current']['period_end']}")
    except Exception as exc:
        if not args.keep_cache_on_error or load_global_sst() is None:
            raise
        warnings.warn(f'No se actualizo Global SST; se conserva la ultima cache verificada: {exc}', RuntimeWarning)


if __name__ == '__main__':
    main()
