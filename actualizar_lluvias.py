"""Refresh SENAMHI daily observations and atomically regenerate the dashboard.

Daily refresh: python actualizar_lluvias.py
Cached replay: python actualizar_lluvias.py --hasta 2026-10-05 --solo-cache
The previous HTML remains available if download or rendering fails.
"""
import argparse
import logging
from pathlib import Path

import Dashboard as dashboard
import scraping_lluvias_senamhi as scraper

HERE = Path(__file__).resolve().parent


def update_rainfall(until=None, offline=False):
    arguments = []
    if until:
        arguments.extend(['--hasta', until])
    if offline:
        arguments.append('--solo-cache')
    scraper.run(scraper.argument_parser().parse_args(arguments))
    output = dashboard.OUTPUT_PATH
    temporary = output.with_name(output.stem + '.lluvias.tmp.html')
    try:
        dashboard.build_dashboard(output=temporary)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hasta', help='Último día observado YYYY-MM-DD; por defecto, ayer en Nueva York.')
    parser.add_argument('--solo-cache', action='store_true', help='Reprocesar datos descargados sin conexión a SENAMHI.')
    args = parser.parse_args()
    logging.basicConfig(filename=HERE / 'actualizacion_lluvias.log', level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    try:
        update_rainfall(until=args.hasta, offline=args.solo_cache)
        logging.info('Lluvias SENAMHI y dashboard actualizados')
    except Exception:
        logging.exception('Actualización fallida; se conserva el último HTML disponible')
        raise


if __name__ == '__main__':
    main()
