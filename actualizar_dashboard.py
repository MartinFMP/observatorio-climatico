"""Refresh NOAA and regenerate the dashboard only when monitoring changes."""
import argparse
import importlib.util
import json
import logging
from pathlib import Path

import Dashboard as dashboard

HERE = Path(__file__).resolve().parent


def refresh_noaa(as_of=None):
    source = dashboard.ATSM_PATH.with_name('preparar_monitoreo_atsm.py')
    spec = importlib.util.spec_from_file_location('monitoreo_noaa', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.export_monitoring(as_of=as_of)


def refresh_global_sources(as_of=None):
    from SST.global_sst import refresh
    from SST.costa_imarpe import refresh_coastal_imarpe
    sources = (
        ('NOAA Global', lambda: refresh(as_of=as_of), lambda: dashboard.load_global_sst(as_of=as_of)),
        ('IMARPE Costa', lambda: refresh_coastal_imarpe(as_of=as_of), lambda: dashboard.load_coastal_input(as_of)),
    )
    for name, fetch, validate in sources:
        try:
            fetch()
        except Exception:
            if validate() is None:
                raise
            logging.warning('%s no se pudo actualizar; se conserva su fuente verificada y fecha original.', name, exc_info=True)


def update_dashboard(as_of=None):
    cache = dashboard.ATSM_CURRENT_PATH
    previous = cache.read_bytes() if cache.exists() else None
    refresh_noaa(as_of)
    refresh_global_sources(as_of)
    current = json.loads(cache.read_text(encoding='utf-8'))
    if dashboard.OUTPUT_PATH.exists():
        html = dashboard.OUTPUT_PATH.read_text(encoding='utf-8')
        marker = '<script>window.DATA='
        if marker in html:
            try:
                embedded, _ = json.JSONDecoder().raw_decode(html.rsplit(marker, 1)[1])
                if (embedded.get('atsm_current') == current and
                        embedded.get('paita') == dashboard.load_paita_input(as_of) and
                        embedded.get('subsurface') == dashboard.load_subsurface_input(as_of) and
                        embedded.get('caudales') == dashboard.load_caudales_input() and
                        embedded.get('global_sst') == dashboard.load_global_sst(as_of=as_of) and
                        embedded.get('coastal_imarpe') == dashboard.load_coastal_input(as_of)):
                    return False
            except ValueError:
                pass  # Rebuild an incomplete previous export.
    temporary = dashboard.OUTPUT_PATH.with_suffix('.tmp.html')
    try:
        dashboard.build_dashboard(output=temporary, as_of=as_of)
        temporary.replace(dashboard.OUTPUT_PATH)
    except Exception:
        if previous is not None:
            rollback = cache.with_suffix('.rollback.tmp')
            try:
                rollback.write_bytes(previous)
                rollback.replace(cache)
            finally:
                rollback.unlink(missing_ok=True)
        else:
            cache.unlink(missing_ok=True)
        raise
    finally:
        temporary.unlink(missing_ok=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', help='Fecha de corte YYYY-MM-DD; por defecto, fecha actual.')
    args = parser.parse_args()
    logging.basicConfig(filename=HERE / 'actualizacion_atsm.log', level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    try:
        changed = update_dashboard(args.as_of)
        logging.info('Dashboard actualizado' if changed else 'NOAA sin novedades')
    except Exception:
        logging.exception('Actualización fallida; se conserva el último HTML disponible')
        raise


if __name__ == '__main__':
    main()
