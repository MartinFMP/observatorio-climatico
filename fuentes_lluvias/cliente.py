"""Bounded public HTTP requests with retries and reusable closed-month snapshots."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, allow_nan=False, indent=2)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class JsonClient:
    def __init__(self, directory, current_month, delay=0.15, timeout=25, retries=2, refresh=False, offline=False, refresh_periods=()):
        self.directory = Path(directory)
        self.current_month = current_month
        self.delay, self.timeout, self.retries = delay, timeout, retries
        self.refresh = refresh
        self.refresh_periods = frozenset(refresh_periods)
        self.offline = offline
        self.lock = threading.Lock()
        self.last_request = 0.

    def get_json(self, url):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.hostname != 'servicios.senamhi.gob.pe':
            raise ValueError('El cliente SENAMHI solo consulta su API HTTPS oficial')
        period = parse_qs(parsed.query).get('period', [None])[0]
        path = self.directory / (hashlib.sha256(url.encode()).hexdigest() + '.json')
        closed_month = period is not None and period < self.current_month
        if (self.offline or (closed_month and not self.refresh and period not in self.refresh_periods)) and path.exists():
            return json.loads(path.read_text(encoding='utf-8'))
        if self.offline:
            raise FileNotFoundError('No existe una copia descargada de esta consulta SENAMHI')
        for attempt in range(self.retries + 1):
            with self.lock:
                time.sleep(max(0., self.delay - (time.monotonic() - self.last_request)))
                self.last_request = time.monotonic()
            try:
                request = Request(url, headers={'User-Agent': 'ObservatorioClimatico/1.0', 'Accept': 'application/json'})
                with urlopen(request, timeout=self.timeout) as response:
                    payload = json.load(response)
                if not isinstance(payload, dict) or payload.get('status') is not True:
                    raise ValueError('Respuesta SENAMHI inválida; no se reemplaza la caché')
                write_json(path, payload)
                return payload
            except (URLError, TimeoutError, OSError) as error:
                retryable = not isinstance(error, HTTPError) or error.code == 429 or error.code >= 500
                if attempt == self.retries or not retryable:
                    if isinstance(error, HTTPError):
                        try:
                            detail = json.loads(error.read()).get('message', '')
                        except (ValueError, AttributeError):
                            detail = ''
                        raise ValueError(f'SENAMHI HTTP {error.code}: {str(detail)[:240]}') from error
                    raise
                time.sleep(2 ** attempt)
