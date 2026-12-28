"""Weekly consultation: preserve the last valid index if NOAA is unavailable."""
import argparse
from datetime import datetime
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

from SST.descargar_godas import download_monthly, download_pentads
from SST.indice import build_database
from SST.presentacion import refresh_presentation
from SST.consulta import consult_sources
from SST.animacion_archivo import build_archive


def update(ppt_pentad_center=None):
    year = datetime.now().year
    for selected in range(1980, year + 1):
        download_monthly(selected, refresh=selected >= year - 1, transport='download')
    download_pentads(year=year)
    try:
        refresh_presentation(directory=ROOT/'ppt', pentad_center=ppt_pentad_center)
        build_archive(directory=ROOT/'animacion')
    except Exception:
        logging.warning('No se pudo actualizar el PPT o la animacion; se conserva su copia anterior.', exc_info=True)
    database = build_database(ROOT)
    try:
        consult_sources(ROOT)
    except Exception:
        logging.warning('No se pudo completar la consulta conjunta; se conserva su comprobacion anterior.', exc_info=True)
    return database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dashboard', action='store_true', help='Regenerar Dashboard.html e index.html al terminar.')
    parser.add_argument('--keep-cache-on-error', action='store_true', help='Conservar la base anterior si NOAA falla.')
    parser.add_argument('--ppt-pentad-center', help='Fecha YYYY-MM-DD verificada visualmente en una nueva figura del PPT.')
    args = parser.parse_args()
    try:
        update(ppt_pentad_center=args.ppt_pentad_center)
    except Exception:
        logging.exception('No se pudo actualizar GODAS; se conserva el indice anterior.')
        if not args.keep_cache_on_error or not (ROOT / 'indice_subsuperficial.json').is_file():
            raise
    if args.dashboard:
        import shutil
        import Dashboard
        Dashboard.build_dashboard()
        shutil.copy2(Dashboard.OUTPUT_PATH, ROOT.parent / 'index.html')


if __name__ == '__main__':
    main()
