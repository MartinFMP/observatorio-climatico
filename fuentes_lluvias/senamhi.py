"""Public SENAMHI station API adapter, preserving observed daily rainfall.

API documentation: https://observatorio.senamhi.gob.pe/investigadores/interoperabilidad/apis
Automatic hourly stations require a separate aggregation adapter and are excluded.
"""
from datetime import date
import math
import re
import unicodedata
from urllib.parse import quote, urlencode

from .modelo import DailyObservation, normalize_department

BASE_URL = 'https://servicios.senamhi.gob.pe/api'
CATALOG_URL = BASE_URL + '/station/stations?typeId=M'
DEPARTMENTS_URL = BASE_URL + '/geo/countries/051/departments'
TRACE_MARKERS = {'T', 'TRAZA', 'TRAZAS'}


def response_data(payload):
    if not isinstance(payload, dict) or payload.get('status') is not True:
        raise ValueError('SENAMHI no devolvió una respuesta válida: status debe ser true')
    if 'data' not in payload:
        raise ValueError('Respuesta SENAMHI sin data')
    return payload['data']


def rainfall_value(value):
    """Keep zero; map source missing markers, negative and nonfinite to null."""
    if value is None or (isinstance(value, str) and value.strip().upper() in
                         {'', '-', '--', 'S/D', 'SD', 'S/N', 'NULL', 'NA', 'NAN'} | TRACE_MARKERS):
        return None
    if isinstance(value, bool):
        raise ValueError('Precipitación SENAMHI booleana inválida')
    try:
        number = float(value)
    except (ValueError, TypeError) as error:
        raise ValueError(f'Precipitación SENAMHI no numérica: {value!r}') from error
    return number if math.isfinite(number) and number >= 0 else None


def coordinate(value):
    if value in (None, ''):
        return None
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('Coordenada SENAMHI no finita')
    return number


class SenamhiSource:
    """Inject get_json(url) for transport, cache, timeout and rate-limit control."""

    def __init__(self, get_json):
        self.get_json = get_json

    def fetch_catalog(self):
        """Return the official raw meteorological station catalog."""
        stations = response_data(self.get_json(CATALOG_URL))
        if not isinstance(stations, list):
            raise ValueError('Catálogo SENAMHI debe ser una lista')
        return stations

    def get_stations(self, include_delayed=False, station_ids=None):
        """Select daily conventional stations; explicit IDs override reception."""
        requested = set(station_ids) if station_ids is not None else None
        reception_types = {1, 2} if include_delayed else {1}
        selected = [station for station in self.fetch_catalog()
                    if station.get('typeId') == 'M' and station.get('subTypeId') == 'C'
                    and ((station.get('stationId') in requested) if requested is not None
                         else station.get('receptionTypeId') in reception_types)]
        if requested is not None:
            unknown = requested - {station['stationId'] for station in selected}
            if unknown:
                raise ValueError(f'Estaciones no convencionales o desconocidas: {sorted(unknown)}')
        geography = response_data(self.get_json(DEPARTMENTS_URL))
        if not isinstance(geography, list):
            raise ValueError('Catálogo departamental SENAMHI debe ser una lista')
        departments = {str(item['id']): normalize_department(item['name']) for item in geography}
        normalized = []
        for station in selected:
            department_id = str(station.get('departmentId', ''))
            if department_id not in departments:
                raise ValueError(f'Departamento SENAMHI desconocido para {station.get("stationId")}')
            normalized.append({'station_id': str(station['stationId']),
                               'station_name': station['name'],
                               'department': departments[department_id],
                               'latitude': coordinate(station.get('latitude')),
                               'longitude': coordinate(station.get('longitude')),
                               'reception_type': station.get('receptionTypeId'),
                               'subtype': station['subTypeId'], 'source': 'senamhi'})
        identifiers = [station['station_id'] for station in normalized]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError('Catálogo SENAMHI con identificadores duplicados')
        return sorted(normalized, key=lambda station: station['station_id'])

    def fetch_month(self, station, period, startdate, enddate):
        """Read one AAAAMM period and emit daily observations inside the range."""
        if not re.fullmatch(r'\d{6}', period):
            raise ValueError('Periodo SENAMHI debe ser AAAAMM')
        first = date(int(period[:4]), int(period[4:]), 1)
        start, end = date.fromisoformat(startdate), date.fromisoformat(enddate)
        if start > end:
            raise ValueError('Inicio posterior al fin de consulta')
        station_id = str(station['station_id'])
        url = BASE_URL + '/station/stations/' + quote(station_id, safe='') + '/readings?' + urlencode({'period': period})
        data = response_data(self.get_json(url))
        if not isinstance(data, dict) or not isinstance(data.get('readings'), list):
            raise ValueError('SENAMHI debe devolver readings como lista')
        readings = data['readings']
        if not readings:
            return []
        precipitation = [column for column in data.get('columns', [])
                         if column.get('column') == 'PRECIPITACION']
        if len(precipitation) != 1:
            raise ValueError('SENAMHI no ofrece la variable diaria PRECIPITACION')
        unit = unicodedata.normalize('NFKD', precipitation[0].get('unit', '')).encode('ascii', 'ignore').decode().lower()
        if unit.replace(' ', '') not in {'mm/dia', 'mm/day'}:
            raise ValueError('Unidad SENAMHI no diaria; no se agrega automáticamente')
        observations = {}
        for reading in readings:
            observed_date = date.fromisoformat(reading['date'])
            if (observed_date.year, observed_date.month) != (first.year, first.month):
                raise ValueError('Fecha SENAMHI fuera del periodo consultado')
            if reading.get('time') not in ('', None):
                raise ValueError('Registro SENAMHI horario en una serie diaria')
            if not start <= observed_date <= end:
                continue
            values = [value.get('value') for value in reading.get('values', [])
                      if value.get('column') == 'PRECIPITACION']
            if len(values) > 1:
                raise ValueError('Precipitación SENAMHI duplicada dentro de una lectura')
            raw_value = values[0] if values else None
            rainfall = rainfall_value(raw_value)
            trace = isinstance(raw_value, str) and raw_value.strip().upper() in TRACE_MARKERS
            quality = 'trace' if trace else ('missing' if rainfall is None else 'observed')
            key = observed_date.isoformat()
            if key in observations:
                if (observations[key].precipitation_mm, observations[key].quality) != (rainfall, quality):
                    raise ValueError(f'Lecturas SENAMHI diarias contradictorias: {station_id} {key}')
                continue
            observations[key] = DailyObservation(source='senamhi', station_id=station_id,
                station_name=station['station_name'], department=station['department'],
                date=key, precipitation_mm=rainfall, latitude=station.get('latitude'),
                longitude=station.get('longitude'), source_url=url, quality=quality,
                raw_value=str(raw_value) if raw_value is not None else None)
        return [observations[key] for key in sorted(observations)]
