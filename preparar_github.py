"""Create a curated ZIP of the files required by GitHub Actions and Pages.

Extract the archive and upload its contents to the repository root.
The Windows portable folder and original climate datasets are not used.
"""
import argparse
import json
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
FILES = (
    '.gitattributes',
    '.github/workflows/actualizar-dashboard.yml',
    'Chatbot/__init__.py', 'Chatbot/context.py', 'Chatbot/server.py', 'Chatbot/render.py',
    'Chatbot/rain_snapshot.py', 'Chatbot/rain_queries.py',
    'chat-data.json', 'preparar_github.py',
    'Caudales/__init__.py', 'Caudales/actualizar.py', 'Caudales/datos.json', 'Caudales/mensual.py', 'Caudales/mensuales.json', 'Caudales/METODOLOGIA.md',
    'Dashboard.py', 'paita.py', 'paita_imarpe.py', 'paita_historicos.py', 'paita_referencia.py',
    'Paita/historicos.json', 'Paita/referencia_mensual.json', 'Paita/referencia_mensual/TSM_M_2.txt', 'Paita/referencia_mensual/ATSM_M_2.txt', 'Paita/referencia_mensual/README.md', 'subsurface.py', 'rain_daily.py', 'rain_weekly.py',
    'data/subsurface/heat_content_index.txt', 'data/subsurface/metadata.json',
    'SST/__init__.py', 'SST/cargar.py', 'SST/indice.py', 'SST/descargar_godas.py', 'SST/animacion.py', 'SST/animacion_archivo.py',
    'SST/actualizar.py', 'SST/presentacion.py', 'SST/digitalizar.py', 'SST/consulta.py', 'SST/requirements.txt', 'SST/METODOLOGIA.md', 'SST/FUENTES.md', 'SST/ANIMACION.md',
    'SST/ppt/metadata.json', 'SST/ppt/subsuperficial_pentada.png', 'SST/ppt/enso_evolution-status-fcsts-web.ppt',
    'SST/ppt/estimacion_corte.json', 'SST/ppt/estimacion_corte.csv', 'SST/ppt/consulta_conjunta.json',
    'SST/calibrar_avance.py', 'SST/calibracion/METODOLOGIA.md',
    'SST/calibracion/validacion.json', 'SST/calibracion/comparacion.csv',
    'SST/calibracion/fuentes/GODAS_pentad_EQ_anom_2026.json', 'SST/calibracion/fuentes/ppt_subsurface_17.png',
    'SST/indice_subsuperficial.json', 'SST/historia_subsuperficial.csv', 'SST/historia_subsuperficial.dta',
    'SST/global_sst.py', 'SST/global_requirements.txt', 'SST/costa_imarpe.py',
    '99_Dashboard_template_html.py', 'index.html',
    'actualizar_dashboard.py', 'actualizar_lluvias.py',
    'scraping_lluvias_senamhi.py', 'requirements.txt', 'README.md',
    'assets/plotly-basic-3.5.0.min.js', 'assets/plotly-basic-LICENSE.txt',
    'assets/bcrp-logo.png', 'assets/jszip.min.js', 'assets/jszip-LICENSE.md', 'assets/export_excel.js', 'assets/ocean_tables.js', 'assets/subsurface.js', 'assets/subsurface_animation.css', 'assets/rain_tables.js', 'assets/table_fit.js', 'assets/caudales.js', 'assets/caudales.css',
    'assets/subsurface_globe.js', 'assets/world_land.json', 'assets/world_land.source.json',
    'assets/global_sst.js', 'assets/global_sst.css',
    'assets/climate_chat.html', 'assets/climate_chat.css', 'assets/climate_chat.js',
    'assets/mm_bot_avatar.svg',
    'data/pisco_v3/dashboard_pisco_v3_indicadores.json',
    'data/pisco_v3/pisco_referencia_estaciones.json',
    'data/atsm/dashboard_atsm.json', 'data/atsm/dashboard_atsm_actual.json',
    'data/atsm/preparar_monitoreo_atsm.py',
    'data/lluvias_actuales/configuracion.json',
    'data/lluvias_actuales/senamhi/estaciones.json',
    'data/lluvias_actuales/senamhi/observaciones_diarias.csv',
    'data/lluvias_actuales/senamhi/series_lluvias_actuales.json',
    'data/lluvias_actuales/senamhi/ultima_consulta.json',
    'fuentes_lluvias/__init__.py', 'fuentes_lluvias/cliente.py',
    'fuentes_lluvias/modelo.py', 'fuentes_lluvias/monitoreo.py',
    'fuentes_lluvias/senamhi.py',
)


# Explicit patch manifest: merge with an existing repository; never delete videos.
RENDER_FILES = (
    '.gitattributes',
    'Chatbot/__init__.py', 'Chatbot/context.py', 'Chatbot/server.py', 'Chatbot/render.py',
    'Chatbot/rain_snapshot.py', 'Chatbot/rain_queries.py',
    'chat-data.json', 'index.html', 'Dashboard.py', 'preparar_github.py', 'README.md',
    'assets/climate_chat.html', 'assets/climate_chat.css', 'assets/climate_chat.js',
    'assets/mm_bot_avatar.svg', '.github/workflows/actualizar-dashboard.yml',
)


def package_render_update(destination=None):
    """Create the scoped update for an already configured dashboard repository."""
    destination = Path(destination) if destination else HERE / 'artifacts/render-github-update.zip'
    for name in RENDER_FILES:
        if not (HERE / name).is_file():
            raise FileNotFoundError(f'Missing Render runtime input: {name}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.zip', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with ZipFile(temporary, 'w', ZIP_DEFLATED) as archive:
            for name in RENDER_FILES:
                archive.write(HERE / name, arcname=name)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def package(destination=None):
    destination = Path(destination) if destination else HERE / 'publicacion_github.zip'
    for name in FILES:
        if not (HERE / name).is_file():
            raise FileNotFoundError(f'Missing GitHub runtime input: {name}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.zip', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        cached_sources = tuple(str(path.relative_to(HERE)).replace('\\', '/')
                               for path in sorted((HERE / 'SST' / 'data').rglob('*'))
                               if path.is_file() and path.suffix in ('.npz', '.json'))
        caudales_sources = tuple(str(path.relative_to(HERE)).replace('\\', '/')
                                 for path in sorted((HERE / 'Caudales').rglob('*'))
                                 if path.is_file() and path.suffix in ('.json', '.csv', '.md', '.py', '.html', '.pdf', '.png', '.jpg', '.jpeg', '.txt')
                                 and '__pycache__' not in path.parts and 'raw' not in path.parts
                                 and str(path.relative_to(HERE)).replace('\\', '/') not in FILES)
        animation_directory = HERE / 'SST' / 'animacion'
        animation_manifest = json.loads((animation_directory / 'animation.json').read_text(encoding='utf-8'))
        animation_names = {source['file'] for source in animation_manifest.get('sources', [])}
        if animation_manifest.get('source_file'):
            animation_names.add(animation_manifest['source_file'])
        if animation_manifest.get('download_file'):
            animation_names.add(animation_manifest['download_file'])
        if any(Path(name).name != name for name in animation_names):
            raise ValueError('Animation source must be a local basename')
        animation_sources = tuple('SST/animacion/' + name
                                  for name in ['animation.json', *sorted(animation_names)])
        global_directory = HERE / 'SST' / 'global'
        global_manifest = json.loads((global_directory / 'metadata.json').read_text(encoding='utf-8'))
        global_names = {source['file'] for source in global_manifest['sources']}
        global_names.update({'metadata.json', 'METODOLOGIA.md'})
        if any(Path(name).name != name for name in global_names):
            raise ValueError('Global SST source must be a local basename')
        global_sources = tuple('SST/global/' + name for name in sorted(global_names))
        coast_sources = tuple(str(path.relative_to(HERE)).replace('\\', '/')
                              for path in sorted((HERE / 'SST' / 'costa_imarpe').rglob('*'))
                              if path.is_file() and path.suffix in ('.json', '.txt', '.md', '.html')
                              and '__pycache__' not in path.parts)
        with ZipFile(temporary, 'w', ZIP_DEFLATED) as archive:
            for name in FILES + cached_sources + caudales_sources + animation_sources + global_sources + coast_sources:
                archive.write(HERE / name, arcname=name)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--render-update', action='store_true', help='Solo cambios del chatbot para un repositorio existente')
    args = parser.parse_args()
    print(package_render_update(args.output) if args.render_update else package(args.output))
