"""Cache the original NOAA equatorial GIF as offline, single-play frames.

Pillow is needed only when refreshing. Loading the dashboard uses stdlib only.
Dates are verified against exact source bytes, never inferred from the query date.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent / 'animacion'
PAGE_URL = 'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_update/wkxzteq.shtml'
GIF_URL = 'https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/ocean/anim/wkxzteq_anm.gif'
VERIFIED_RANGES = {
    # First and last captions read visually from the original frames on 22 Oct 2026.
    'd5508ca202dcc0741aec7d00237fa8afabb5635d463fd8c66f3cace05571db90':
        ('2026-08-18', '2026-10-15'),
}


def decode_gif(raw):
    from PIL import Image
    if not raw.startswith((b'GIF87a', b'GIF89a')):
        raise ValueError('La descarga NOAA no es un GIF.')
    image = Image.open(io.BytesIO(raw))
    if image.n_frames < 2 or image.n_frames > 500 or max(image.size) > 4096:
        raise ValueError('La animacion NOAA no tiene una estructura valida.')
    frames = []
    for index in range(image.n_frames):
        image.seek(index)
        output = io.BytesIO()
        image.convert('RGB').save(output, format='PNG', optimize=True)
        frames.append({
            'image_data_url': 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii'),
            'duration_ms': max(100, min(int(image.info.get('duration', 500)), 10000)),
            'label': f'Cuadro {index + 1} de {image.n_frames}',
        })
    digest = hashlib.sha256(raw).hexdigest()
    first, last = VERIFIED_RANGES.get(digest, (None, None))
    if first:
        frames[0] = {**frames[0], 'label': '18 Ago 2026', 'date': first}
        frames[-1] = {**frames[-1], 'label': '15 Oct 2026', 'date': last}
    return {
        'schema_version': 1, 'frames': frames,
        'source_url': PAGE_URL, 'gif_url': GIF_URL,
        'source_label': 'NOAA CPC - Corte Ecuatorial',
        'source_sha256': digest, 'width': image.width, 'height': image.height,
        'start_date': first, 'end_date': last,
        'date_verification_pending': first is None,
        'requested_start_date': '2026-01-01', 'january_available': False,
        'coverage_note': ('NOAA disponible: 18 Ago - 15 Oct 2026. El GIF publicado no incluye enero.'
                          if first else 'NOAA publica una ventana reciente; fechas indicadas en cada imagen. No incluye una historia desde enero.'),
        'numeric_index': False,
    }


def save_animation(raw, directory=ROOT, retrieved_at=None):
    from SST.presentacion import _replace_cache
    result = {**decode_gif(raw), 'retrieved_at': retrieved_at or datetime.now(timezone.utc).isoformat()}
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    # Source is content-addressed so later updates do not erase the original evidence.
    source_name = f"noaa_{result['source_sha256']}.gif"
    manifest = {**result, 'source_file': source_name}
    _replace_cache(directory, {
        source_name: raw,
        'animation.json': (json.dumps(manifest, ensure_ascii=False) + '\n').encode('utf-8'),
    })
    return manifest


def load_animation(directory=ROOT):
    """Return a validated offline payload; no Pillow or network at dashboard build."""
    directory = Path(directory)
    try:
        result = json.loads((directory / 'animation.json').read_text(encoding='utf-8'))
        if result.get('schema_version') == 2:
            return _load_archive(result, directory)
        digest = result['source_sha256']
        source_name = f'noaa_{digest}.gif'
        if result['source_file'] != source_name or hashlib.sha256((directory / source_name).read_bytes()).hexdigest() != digest:
            return None
        frames = result['frames']
        if result['schema_version'] != 1 or not 2 <= len(frames) <= 500:
            return None
        if result['source_url'] != PAGE_URL or result['gif_url'] != GIF_URL:
            return None
        for frame in frames:
            encoded = frame['image_data_url']
            if not encoded.startswith('data:image/png;base64,'):
                return None
            if not base64.b64decode(encoded.split(',', 1)[1], validate=True).startswith(b'\x89PNG\r\n\x1a\n'):
                return None
            if not isinstance(frame['duration_ms'], int) or not 100 <= frame['duration_ms'] <= 10000:
                return None
        return result
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _load_archive(result, directory):
    from SST.animacion_archivo import ARCHIVE
    frames = result['frames']
    if not 2 <= len(frames) <= 500 or not result.get('january_available'):
        return None
    dates = [datetime.strptime(f['date'], '%Y-%m-%d').date() for f in frames]
    if dates != sorted(set(dates)) or dates[0].month != 1:
        return None
    if result['start_date'] != frames[0]['date'] or result['end_date'] != frames[-1]['date'] or result['source_url'] != ARCHIVE:
        return None
    for source in result['sources']:
        name = source['file']
        if Path(name).name != name or hashlib.sha256((directory/name).read_bytes()).hexdigest() != source['sha256']:
            return None
    for frame in frames:
        value=frame['image_data_url']
        if not value.startswith('data:image/png;base64,') or not base64.b64decode(value.split(',',1)[1],validate=True).startswith(b'\x89PNG\r\n\x1a\n'):
            return None
        if not 100 <= frame['duration_ms'] <= 10000:
            return None
    if result.get('download_file'):
        name=result['download_file']
        value=result.get('download_data_url','')
        if Path(name).name != name or not value.startswith('data:image/gif;base64,'):
            return None
        raw=base64.b64decode(value.split(',',1)[1],validate=True)
        if (not raw.startswith((b'GIF87a',b'GIF89a')) or
                hashlib.sha256(raw).hexdigest()!=result.get('download_sha256') or
                (directory/name).read_bytes()!=raw):
            return None
    return result


def refresh_animation(directory=ROOT):
    import requests
    response = requests.get(GIF_URL, timeout=(15, 90))
    response.raise_for_status()
    return save_animation(response.content, directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep-cache-on-error', action='store_true')
    parser.add_argument('--native-gif', action='store_true', help='Conservar solo la ventana reciente del GIF oficial.')
    args = parser.parse_args()
    try:
        if args.native_gif:
            result = refresh_animation()
        else:
            from SST.animacion_archivo import build_archive
            result = build_archive()
        print(f"Animacion NOAA: {len(result['frames'])} cuadros; {result['start_date']} - {result['end_date']}")
    except Exception:
        if not args.keep_cache_on_error or load_animation() is None:
            raise
        import logging
        logging.exception('No se pudo actualizar la animacion NOAA; se conserva la copia valida.')


if __name__ == '__main__':
    main()
