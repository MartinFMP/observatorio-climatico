"""Record source availability checks separately from data download timestamps."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
from pathlib import Path
from urllib.request import Request, urlopen

MONTHLY_VISUAL = 'https://www.cpc.ncep.noaa.gov/products/GODAS/ocean_briefing.shtml'
PPT_URL = 'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/lanina/enso_evolution-status-fcsts-web.ppt'
ROLES = {'monthly_visual', 'monthly_numeric', 'ppt'}


def file_sha256(path):
    with Path(path).open('rb') as handle:
        return sha256(handle.read()).hexdigest()


def _check_url(url):
    request = Request(url, method='HEAD', headers={'User-Agent': 'ClimateDashboard/1.0'})
    with urlopen(request, timeout=60) as response:
        return {'status': response.status, 'resolved_url': response.url,
                'last_modified': response.headers.get('Last-Modified'),
                'etag': response.headers.get('ETag'),
                'content_length': response.headers.get('Content-Length')}


def consult_sources(directory, check=_check_url):
    """Check all sources; replace the manifest only if every HEAD succeeds.

    This checks published endpoint availability/metadata, not new data content.
    Neither the index nor the preserved PPT or their retrieval dates are changed.
    """
    root = Path(directory)
    database_path = root / 'indice_subsuperficial.json'
    database = json.loads(database_path.read_text(encoding='utf-8'))
    months = [row['month'] for layer in database.get('layers', {}).values()
              for row in layer.get('records', []) if row.get('value') is not None]
    year = max(months)[:4] if months else str(datetime.now(timezone.utc).year)
    urls = (('monthly_visual', MONTHLY_VISUAL),
            ('monthly_numeric', f'https://downloads.psl.noaa.gov/Datasets/godas/pottmp.{year}.nc'),
            ('ppt', PPT_URL))
    sources = []
    for role, url in urls:
        result = check(url)
        if result.get('status') != 200:
            raise ValueError(f'Consulta fallida: {role}: {result.get("status")}')
        sources.append({**result, 'role': role, 'url': url,
                        'checked_at': datetime.now(timezone.utc).isoformat(), 'method': 'HEAD'})
    manifest = {'schema_version': 1, 'consultation_at': datetime.now(timezone.utc).isoformat(),
                'check_scope': 'Published endpoint availability and HTTP metadata; data retrieval timestamps are unchanged.',
                'database_sha256': file_sha256(database_path),
                'ppt_sha256': file_sha256(root / 'ppt' / 'enso_evolution-status-fcsts-web.ppt'),
                'sources': sources}
    destination = root / 'ppt' / 'consulta_conjunta.json'
    temporary = destination.with_suffix('.json.tmp')
    try:
        temporary.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


def load_consultation(database_path, ppt_sha256):
    """Return a common verified check time only for the exact displayed inputs."""
    database_path = Path(database_path)
    path = database_path.parent / 'ppt' / 'consulta_conjunta.json'
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
        stamp = datetime.fromisoformat(record['consultation_at'])
        sources = record['sources']
        if (record.get('schema_version') != 1 or stamp.tzinfo is None
                or record.get('database_sha256') != file_sha256(database_path)
                or record.get('ppt_sha256') != ppt_sha256
                or len(sources) != 3 or {item['role'] for item in sources} != ROLES
                or any(item.get('status') != 200 for item in sources)):
            return None
        return record['consultation_at']
    except (OSError, ValueError, KeyError, TypeError) as error:
        logging.warning('Consulta conjunta no disponible: %s', error)
        return None


if __name__ == '__main__':
    print(json.dumps(consult_sources(Path(__file__).resolve().parent), indent=2))
