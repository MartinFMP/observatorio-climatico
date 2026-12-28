"""API-only Render entry: python -m Chatbot.render --port $PORT."""
from datetime import date, datetime
import argparse
import json
import os
import re
from threading import Lock, BoundedSemaphore
import time
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from .server import ChatApplication, ChatError, ChatHandler, LocalServer, validate_request

DEFAULT_DATA_URL = 'https://www.martin-martinez.com/observatorio-climatico/chat-data.json'
DEFAULT_ORIGIN = 'https://www.martin-martinez.com'
MAX_DATA_BYTES = 12_000_000

def https_url(value, origin=False):
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.port not in (None, 443)
            or (origin and parsed.path) or any(c.isspace() for c in value)):
        raise ValueError('Se requiere URL HTTPS sin credenciales.')
    return value

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('La fuente de datos no debe redirigir.')

def validate_snapshot(data):
    if not isinstance(data, dict) or not isinstance(data.get('generated_at'), str):
        raise ValueError('La fuente no es un dashboard valido.')
    stamp = datetime.fromisoformat(data['generated_at'])
    if stamp.tzinfo is None or len(data['generated_at']) > 80:
        raise ValueError('La generacion debe incluir zona horaria.')
    date.fromisoformat(data.get('generated_on', ''))
    if not isinstance(data.get('metadata'), dict):
        raise ValueError('Faltan metadatos.')
    for key in ('months', 'regions', 'departments'):
        values = data.get(key)
        if not isinstance(values, list) or not values:
            raise ValueError('Faltan dimensiones del dashboard.')
        if key == 'months':
            valid = all(isinstance(v, str) and v for v in values)
        elif key == 'regions':
            valid = all(isinstance(v, dict) and isinstance(v.get('id'), str)
                        and isinstance(v.get('name'), str) for v in values)
        else:
            valid = all(isinstance(v, dict) and isinstance(v.get('name'), str)
                        and isinstance(v.get('region'), str) for v in values)
        if not valid:
            raise ValueError('Dimensiones invalidas.')
    sources = ('rain_current', 'rain_weekly', 'caudales', 'coastal_imarpe', 'subsurface')
    if any(data.get(key) is not None and not isinstance(data[key], dict) for key in sources):
        raise ValueError('Secciones de datos invalidas.')
    if not any(isinstance(data.get(key), dict) and data[key] for key in sources):
        raise ValueError('Faltan datos de los indicadores.')
    return data

class RemoteSnapshot:
    def __init__(self, url=DEFAULT_DATA_URL, ttl=60):
        self.url = https_url(url)
        self.ttl = ttl
        self._data = None
        self._expires = 0
        self._lock = Lock()
        self._opener = build_opener(NoRedirect())

    def load(self):
        with self._lock:
            if self._data is not None and time.monotonic() < self._expires:
                return self._data
            try:
                request = Request(self.url, headers={'Accept': 'application/json', 'Cache-Control': 'no-cache'})
                with self._opener.open(request, timeout=15) as response:
                    raw = response.read(MAX_DATA_BYTES + 1)
                if len(raw) > MAX_DATA_BYTES:
                    raise ValueError('Fuente demasiado grande.')
                data = json.loads(raw, parse_constant=lambda v: (_ for _ in ()).throw(ValueError(v)))
                validate_snapshot(data)
            except Exception:
                raise ChatError('No se pudieron sincronizar los datos publicados. Intenta más tarde.', 503) from None
            self._data = data
            self._expires = time.monotonic() + self.ttl
            return data

class PublicApplication(ChatApplication):
    def answer(self, payload):
        request = validate_request(payload)
        data = self.snapshot.load()
        if request['generated_at'] != data.get('generated_at'):
            raise ChatError('Los datos cambiaron. Recarga el dashboard antes de consultar.', 409)
        return self._answer(payload, snapshot_data=data)

class PublicHandler(ChatHandler):
    def do_GET(self):
        try:
            self._trusted()
            if self.path == '/healthz':
                self._send(200, {'ok': True})
            elif self.path == '/api/chat/status':
                self._send(200, self.server.application.status())
            else:
                self._send(404, {'error': 'Recurso no disponible.'})
        except Exception as error:
            self._handle_error(error)

class PublicServer(LocalServer):
    """Bound threads before spawning them; saturated connections close promptly."""
    def __init__(self, *args, **kwargs):
        self._connections = BoundedSemaphore(8)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._connections.release()

def create_public_server(application, hostname, origin=DEFAULT_ORIGIN, port=10000):
    if (not isinstance(hostname, str) or len(hostname) > 253
            or not re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?', hostname)):
        raise ValueError('RENDER_EXTERNAL_HOSTNAME no es válido.')
    https_url(origin, origin=True)
    server = PublicServer(('0.0.0.0', port), PublicHandler)
    server.application = application
    server.allowed_hosts = {hostname, f'127.0.0.1:{server.server_port}', f'localhost:{server.server_port}'}
    server.allowed_origins = {origin}
    return server

def main():
    parser = argparse.ArgumentParser(description='API pública de MM-Bot para Render')
    parser.add_argument('--port', type=int, default=os.environ.get('PORT', '10000'))
    parser.add_argument('--max-calls', type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.max_calls <= 10000:
        parser.error('Puerto o límite de consultas no válido.')
    try:
        app = PublicApplication(snapshot=RemoteSnapshot(os.environ.get('CHAT_DATA_URL', DEFAULT_DATA_URL)), max_calls=args.max_calls)
        server = create_public_server(app, os.environ.get('RENDER_EXTERNAL_HOSTNAME', ''),
                                      os.environ.get('CHAT_PUBLIC_ORIGIN', DEFAULT_ORIGIN), args.port)
    except ValueError as error:
        parser.error(str(error))
    print('MM-Bot: API iniciada. Límite global por arranque:', args.max_calls, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
