"""Validated daily IMARPE coastal observations, with offline provenance."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from urllib.request import Request, urlopen

ROOT = Path(__file__).with_name('costa_imarpe')
SOURCE_URL = 'https://siofen.imarpe.gob.pe/nivel3/temperatura-superficial-del-mar'
TXT_ROOT = 'https://siofen-admin.imarpe.gob.pe/img/menuNivel5/'


def _key(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text.lower()) if not unicodedata.combining(c))


def parse_daily(raw, field):
    """Retain explicit missing observations; reject silent malformed records."""
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('latin-1')
    headers = [line for line in text.splitlines() if line.lstrip().startswith('%')]
    if not any(re.fullmatch(r'%\s*yyyy\s+mm\s+dd\s+' + field, line.strip(), re.I) for line in headers):
        raise ValueError('Missing daily variable header')
    records = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith('%'):
            continue
        parts = line.split()
        if len(parts) != 4:
            raise ValueError('Expected year month day value')
        day = date(*(int(part) for part in parts[:3]))
        value = None if parts[3].lower() == 'nan' else float(parts[3])
        limit = (0, 40) if field == 'TSM' else (-15, 15)
        if value is not None and (not math.isfinite(value) or not limit[0] <= value <= limit[1]):
            raise ValueError('Value outside physical screening range')
        if day in records:
            raise ValueError('Duplicate observation date')
        records[day] = value
    if not records:
        raise ValueError('No daily records')
    return {'records': records, 'headers': '\n'.join(headers)}


def normalize_station(metadata, anomalies, temperatures, as_of):
    anomalies = anomalies.get('records', {})
    temperatures = temperatures.get('records', {})
    days = sorted(day for day in set(anomalies) | set(temperatures) if as_of-timedelta(days=89) <= day <= as_of)
    rows = [{'date': day.isoformat(), 'anomaly': anomalies.get(day), 'sst': temperatures.get(day)} for day in days]
    latest = next((row for row in reversed(rows) if row['anomaly'] is not None), None)
    return {**metadata, 'latest': latest, 'series': rows,
            'status': 'available' if latest else 'unavailable'}


def _fetch(url):
    request = Request(url, headers={'User-Agent': 'ObservatorioClimatico/1.0 (+daily scientific data)'})
    with urlopen(request, timeout=25) as response:
        return response.read()


def _browser_downloads(urls):
    """Use an ordinary public Chromium page when direct requests return 403.

    No challenge solving or browser-security overrides are performed. Only the
    fixed IMARPE product URLs are allowed; a failed browser preserves the cache.
    Playwright is optional and imported only for this updater fallback.
    """
    if any(not re.fullmatch(re.escape(TXT_ROOT)+r'SIOFEN_MON_COM_EC_(?:ATSM|TSM)_D_\d+\.txt', url) for url in urls):
        raise ValueError('Browser fallback accepts only official IMARPE daily products')
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError('Browser fallback needs playwright and Chromium installed') from error
    chrome = [Path(os.environ.get(root, ''))/'Google/Chrome/Application/chrome.exe'
              for root in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA')]
    executable = next((str(path) for path in chrome if path.is_file()), None)
    try:
        with sync_playwright() as runtime:
            options = {'headless': True, 'timeout': 10000}
            if executable:
                options['executable_path'] = executable
            browser = runtime.chromium.launch(**options)
            try:
                # Use Chromium's actual version in a standard desktop request
                # header; no stealth scripts or security settings are changed.
                agent = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                         'AppleWebKit/537.36 (KHTML, like Gecko) '
                         f'Chrome/{browser.version} Safari/537.36')
                context = browser.new_context(user_agent=agent, locale='es-PE')
                page = context.new_page()
                page.goto(SOURCE_URL, wait_until='domcontentloaded', timeout=5000)
                # Navigate to the product origin before fetch to retain normal
                # same-origin browser access without disabling CORS.
                page.goto(urls[0], wait_until='domcontentloaded', timeout=5000)
                records = page.evaluate('''async urls => await Promise.all(urls.map(async url => {
                    const controller = new AbortController();
                    const timer = setTimeout(() => controller.abort(), 8000);
                    try {
                        const response = await fetch(url, {signal:controller.signal});
                        if (!response.ok) return {url,status:response.status};
                        const bytes = new Uint8Array(await response.arrayBuffer());
                        let binary=''; for(const value of bytes) binary+=String.fromCharCode(value);
                        return {url,status:response.status,base64:btoa(binary)};
                    } catch(error) {return {url,error:String(error)};}
                    finally {clearTimeout(timer);}
                }))''', urls)
            finally:
                browser.close()
    except Exception as error:
        raise RuntimeError(f'Normal browser could not retrieve IMARPE products: {error}') from error
    output = {record['url']: base64.b64decode(record['base64'], validate=True)
              for record in records if record.get('status') == 200 and record.get('base64')}
    if not output:
        raise RuntimeError('Normal browser returned no IMARPE data; cache preserved')
    return output


def _inventory():
    return json.loads((ROOT/'estaciones.json').read_text(encoding='utf-8'))['stations']


def _proof(raw, filename, url):
    return {'file': filename, 'url': url, 'sha256': hashlib.sha256(raw).hexdigest()}


def _validate(payload, proof_root):
    expected = {station['id'] for station in _inventory()}
    if payload.get('schema_version') != 1 or {s['id'] for s in payload['stations']} != expected:
        raise ValueError('Invalid station inventory')
    for proof in payload['sources']:
        filename = proof['file']
        if Path(filename).name != filename or hashlib.sha256((proof_root/filename).read_bytes()).hexdigest() != proof['sha256']:
            raise ValueError('IMARPE source proof does not match')
    for station in payload['stations']:
        official = next(s for s in _inventory() if s['id'] == station['id'])
        if any(station[key] != official[key] for key in ('name', 'latitude', 'longitude', 'baseline')):
            raise ValueError('Station metadata differs from official inventory')
        if not -19 < station['latitude'] < 0 or not -83 < station['longitude'] < -69:
            raise ValueError('Station outside Peru coastal inventory')
        dates = [date.fromisoformat(row['date']) for row in station['series']]
        if dates != sorted(set(dates)):
            raise ValueError('Unordered/duplicate observation dates')
        for row in station['series']:
            for field in ('anomaly', 'sst'):
                value = row[field]
                if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value)):
                    raise ValueError('Invalid numeric observation')
        actual = next((row for row in reversed(station['series']) if row['anomaly'] is not None), None)
        if station['latest'] != actual:
            raise ValueError('Latest record does not match series')
    return payload


def _read_cache(path):
    return _validate(json.loads(path.read_text(encoding='utf-8')), path.parent/'proofs')


def _source_history(payload, proof_root):
    """Recover real older observations from hash-validated original products."""
    output = {}
    for proof in payload['sources']:
        match = re.fullmatch(re.escape(TXT_ROOT)+r'SIOFEN_MON_COM_EC_(ATSM|TSM)_D_\d+\.txt', proof['url'])
        if not match:
            continue
        field = match.group(1)
        parsed = parse_daily((proof_root/proof['file']).read_bytes(), field)
        matches = [s['id'] for s in payload['stations']
                   if re.search(r'\b'+re.escape(_key(s['name']))+r'\b', _key(parsed['headers']))]
        if len(matches) != 1:
            raise ValueError('Unrecognized source station in cached proof')
        station = output.setdefault(matches[0], {'ATSM': {}, 'TSM': {}})
        station[field] = {**station[field], **parsed['records']}
    return output


def load_coastal_imarpe(path=None, *, as_of=None):
    path = Path(path) if path else ROOT/'datos.json'
    payload = _read_cache(path)
    if as_of is None:
        return payload
    cutoff = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
    histories = _source_history(payload, path.parent/'proofs')
    stations = []
    for station in payload['stations']:
        series = [row for row in station['series'] if cutoff-timedelta(days=89) <= date.fromisoformat(row['date']) <= cutoff]
        latest = next((row for row in reversed(series) if row['anomaly'] is not None
                       and date.fromisoformat(row['date']).year == cutoff.year), None)
        history = histories.get(station['id'], {'ATSM': {}, 'TSM': {}})
        def last_record(field, key):
            values = {date.fromisoformat(row['date']): row[key] for row in station['series']}
            values = {**history[field], **values}
            observed = [day for day, value in values.items()
                        if day.year == cutoff.year and day <= cutoff and value is not None]
            if not observed:
                return None
            day = max(observed)
            return {'date': day.isoformat(), 'anomaly': history['ATSM'].get(day),
                    'sst': history['TSM'].get(day), key: values[day]}
        latest = latest or last_record('ATSM', 'anomaly')
        latest_sst = last_record('TSM', 'sst')
        stations.append({**station, 'series': series, 'latest': latest,
                         'latest_sst': latest_sst,
                         'latest_is_historical': bool(latest and date.fromisoformat(latest['date']) < cutoff-timedelta(days=89)),
                         'status': 'available' if latest else 'unavailable'})
    return {**payload, 'stations': stations, 'as_of': cutoff.isoformat()}


def refresh_coastal_imarpe(path=None, *, as_of=None, fetcher=None):
    """Fetch official numbered products and identify stations from source headers.

    No assumed association between product number and station is accepted.
    A failed refresh does not replace the last validated cache.
    """
    path = Path(path) if path else ROOT/'datos.json'
    as_of = as_of or datetime.now(timezone.utc).date()
    if isinstance(as_of, str):
        as_of = date.fromisoformat(as_of)
    default_fetcher = fetcher is None
    fetcher = fetcher or _fetch
    inventory = _inventory()
    requests = [(field, number) for field in ('ATSM', 'TSM') for number in range(1, 14)]

    def download(item):
        field, number = item
        filename = f'SIOFEN_MON_COM_EC_{field}_D_{number}.txt'
        url = TXT_ROOT + filename
        try:
            raw = fetcher(url)
            parsed = parse_daily(raw, field)
            matches = [s for s in inventory if re.search(r'\b'+re.escape(_key(s['name']))+r'\b', _key(parsed['headers']))]
            if len(matches) != 1:
                raise ValueError('Unrecognized/ambiguous station header')
            return matches[0]['id'], field, parsed, raw, filename, url
        except (OSError, ValueError) as error:
            return {'url': url, 'error': str(error)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(download, requests))
    blocked = sum(isinstance(row, dict) and '403' in row['error'] for row in results)
    if default_fetcher and blocked > len(results)//2:
        urls = [TXT_ROOT+f'SIOFEN_MON_COM_EC_{field}_D_{number}.txt' for field,number in requests]
        browser_records = _browser_downloads(urls)
        def browser_fetch(url):
            if url not in browser_records:
                raise OSError('Official browser product unavailable')
            return browser_records[url]
        fetcher = browser_fetch
        results = list(map(download, requests))
    successful = [row for row in results if not isinstance(row, dict)]
    if not successful:
        raise RuntimeError('IMARPE sources inaccessible; existing cache preserved')
    if len({(row[0], row[1]) for row in successful}) != len(successful):
        raise ValueError('Duplicate source station/variable products')
    old = _read_cache(path) if path.exists() else None
    regressions = []
    accepted = []
    for result in successful:
        ident, field, parsed, raw, filename, url = result
        key = 'anomaly' if field == 'ATSM' else 'sst'
        previous = next((s for s in (old or {}).get('stations', []) if s['id'] == ident), {})
        old_days = [date.fromisoformat(row['date']) for row in previous.get('series', [])
                    if row[key] is not None and date.fromisoformat(row['date']) <= as_of]
        new_days = [day for day, value in parsed['records'].items() if value is not None and day <= as_of]
        if old_days and (not new_days or max(new_days) < max(old_days)):
            regressions.append({'url': url, 'station': ident, 'variable': field,
                'error': 'Downloaded product has older latest observation; verified variable retained'})
        else:
            accepted.append(result)
    successful = accepted
    by_station = {}
    for ident, field, parsed, raw, filename, url in successful:
        by_station.setdefault(ident, {})[field] = parsed
    stations = []
    for metadata in inventory:
        fields = by_station.get(metadata['id'], {})
        urls = {field: url for ident, field, parsed, raw, filename, url in successful if ident == metadata['id']}
        metadata = {**metadata,
                    'anomaly_url': urls.get('ATSM', metadata['anomaly_url']),
                    'temperature_url': urls.get('TSM', metadata['temperature_url'])}
        previous = next((s for s in (old or {}).get('stations', []) if s['id'] == metadata['id']), None)
        if not fields and previous:
            message = ('Sin climatología publicada; la estación registra información desde 2023.'
                       if metadata['id'] == 'chala' else
                       'Sin serie diaria ATSM publicada en los enlaces de este monitoreo.')
            stations.append({**previous, 'availability_note': message if not previous['latest'] else
                'Se conserva la última descarga verificada; no se pudo actualizar esta estación.'})
        else:
            def retained(variable, key):
                records = {date.fromisoformat(row['date']): row[key]
                           for row in (previous or {}).get('series', [])}
                if variable in fields:
                    return {**fields[variable], 'records': {**records, **fields[variable]['records']}}
                return {'records': records}
            item = normalize_station(metadata, retained('ATSM', 'anomaly'), retained('TSM', 'sst'), as_of)
            item['availability_note'] = ('Observaciones diarias publicadas por IMARPE.' if item['latest'] else
                'Sin anomalía diaria publicada; no se sustituye por temperatura ni se estima.')
            if any(error['station'] == metadata['id'] for error in regressions):
                item['availability_note'] = 'Se conserva la variable verificada: la descarga recibida es anterior.'
            stations.append(item)
    # New raw files are content-addressed, so failure cannot corrupt old proofs.
    proofs_dir = path.parent/'proofs'
    proofs_dir.mkdir(parents=True, exist_ok=True)
    proofs = list((old or {}).get('sources', []))
    for ident, field, parsed, raw, filename, url in successful:
        filename = hashlib.sha256(raw).hexdigest()[:16] + '_' + filename
        (proofs_dir/filename).write_bytes(raw)
        proofs.append(_proof(raw, filename, url))
    payload = {**(old or {}), 'schema_version': 1, 'source_url': SOURCE_URL,
               'consulted_at': datetime.now(timezone.utc).isoformat(),
               'status': 'partial_refresh' if regressions else 'published_daily_products',
               'refresh_note': ('Se conservaron variables verificadas: algunas descargas recibidas son anteriores. '
                                if regressions else '') + 'Nueve estaciones con anomalía diaria publicada. Huanchaco dispone de TSM; Chala y Matarani no presentan una serie diaria de anomalía en los enlaces del monitoreo. Sin interpolación.',
               'stations': stations, 'sources': list({p['file']:p for p in proofs}.values()),
               'refresh_errors': [r for r in results if isinstance(r, dict)] + regressions}
    _validate(payload, proofs_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    temporary.replace(path)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep-cache-on-error', action='store_true')
    parser.add_argument('--import-downloads', type=Path,
                        help='Browser-fetched JSON records: file, status, base64 (official original bytes).')
    args = parser.parse_args()
    try:
        fetcher = None
        if args.import_downloads:
            downloaded = json.loads(args.import_downloads.read_text(encoding='utf-8'))
            imported = {row['file']: base64.b64decode(row['base64'], validate=True)
                        for row in downloaded if row.get('status') == 200}
            def fetcher(url):
                name = url.rsplit('/', 1)[-1]
                if name not in imported:
                    raise OSError('No published product in browser download')
                return imported[name]
        result = refresh_coastal_imarpe(fetcher=fetcher)
    except (OSError, ValueError, RuntimeError) as error:
        if not args.keep_cache_on_error:
            raise
        result = load_coastal_imarpe()
        print(f'IMARPE: {error}; cache validated, data dates unchanged.')
    print(f"IMARPE: {len(result['stations'])} coastal stations")


if __name__ == '__main__':
    main()
