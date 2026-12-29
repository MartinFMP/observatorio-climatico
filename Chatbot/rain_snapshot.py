"""Export factual station-day observations without altering presentation aggregates."""
from datetime import date, datetime
import json
import re
from pathlib import Path
import unicodedata
from zoneinfo import ZoneInfo

from fuentes_lluvias.modelo import load_csv, merge_observations, normalize_department

COLUMNS = ['station_id', 'date', 'precipitation_mm', 'quality']
SOURCE_URL = 'https://www.senamhi.gob.pe/mapas/mapa-estaciones-2/'


def _publication_day(as_of):
    if as_of is None:
        return datetime.now(ZoneInfo('America/New_York')).date()
    if isinstance(as_of, datetime):
        if as_of.tzinfo is None:
            raise ValueError('as_of datetime requiere zona horaria')
        return as_of.astimezone(ZoneInfo('America/New_York')).date()
    if isinstance(as_of, date):
        return as_of
    return date.fromisoformat(as_of)


def _name_key(name):
    return ''.join(c for c in unicodedata.normalize('NFKD', name.casefold())
                   if not unicodedata.combining(c)).strip()


def _station(registry, station_id, name, department, regions):
    if (not isinstance(station_id, str) or not station_id.strip()
            or station_id != station_id.strip() or len(station_id) > 80):
        raise ValueError('Identificador de estacion invalido')
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError('Nombre de estacion invalido')
    if (re.search(r'^[A-Za-z]:[\\/]', name) or '<' in name or '>' in name
            or any(ord(char) < 32 for char in name)):
        raise ValueError('El nombre no puede contener rutas ni marcado')
    department = normalize_department(department)
    if department not in regions:
        raise ValueError('Departamento fuera de la configuracion')
    record = {'name': name.strip(), 'department': department, 'region': regions[department]}
    prior = registry.get(station_id)
    if prior:
        if (prior['department'] != department or (prior['name'] != name.strip()
                and _name_key(prior['name']) != _name_key(name))):
            raise ValueError('Metadatos contradictorios para una estacion')
        return registry
    return {**registry, station_id: record}


def _inventory_registry(inventory_path, regions):
    inventory = json.loads(Path(inventory_path).read_text(encoding='utf-8'))
    if isinstance(inventory, dict):
        inventory = inventory.get('stations', inventory.get('station_inventory'))
    if not isinstance(inventory, list) or not inventory:
        raise ValueError('Inventario diario vacio o invalido')
    registry = {}
    for item in inventory:
        if not isinstance(item, dict) or item.get('source') != 'senamhi':
            raise ValueError('El inventario diario debe ser SENAMHI')
        station_id = item.get('station_id')
        if station_id in registry:
            raise ValueError('Estacion duplicada en inventario')
        registry = _station(registry, station_id, item.get('station_name'), item.get('department'), regions)
    return registry


def load_daily_observations(csv_path, inventory_path, department_regions, as_of=None):
    """Return all provided station-days, including nulls/traces and inventory gaps.

    Current-day and future observations are rejected rather than silently
    included as closed-day values. Source files are read only. No PISCO cohort
    filter applies: these are raw observed quantities, not chart anomalies.
    """
    today = _publication_day(as_of)
    regions = {normalize_department(key): str(value) for key, value in department_regions.items()}
    if (not regions or len(regions) != len(department_regions)
            or any(value not in {'1', '2', '3', '4', '5', '6'} for value in regions.values())):
        raise ValueError('Configuracion regional invalida')
    registry = _inventory_registry(inventory_path, regions)
    observations = merge_observations(load_csv(Path(csv_path), 'senamhi'))
    if not observations:
        raise ValueError('No hay observaciones diarias para publicar')
    rows = []
    for item in observations:
        if date.fromisoformat(item.date) >= today:
            raise ValueError('Las observaciones diarias deben pertenecer a dias cerrados')
        registry = _station(registry, item.station_id, item.station_name, item.department, regions)
        if item.quality is not None and (not isinstance(item.quality, str) or len(item.quality) > 80):
            raise ValueError('Calidad de observacion invalida')
        rows.append([item.station_id, item.date, item.precipitation_mm, item.quality])
    dates = [row[1] for row in rows]
    return {'schema_version': 1, 'source': 'SENAMHI', 'source_url': SOURCE_URL,
            'unit': 'mm', 'columns': list(COLUMNS), 'stations': registry, 'rows': rows,
            'first_date': min(dates), 'last_date': max(dates),
            'method': 'Precipitacion diaria observada por estacion en mm. No es anomalia ni suma geografica. '
                      'Ceros son observaciones; trazas y faltantes no se convierten en cero. '
                      'Incluye todas las estaciones disponibles, sin restringirse al grupo comparable PISCO.'}
