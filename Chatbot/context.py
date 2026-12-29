"""Read the published snapshot and select factual, bounded context for the assistant.

No JavaScript is executed. Signed rain aggregation mirrors assets/rain_tables.js;
the final display bound is applied only after netting the station anomalies.
"""
from __future__ import annotations

from .rain_queries import daily_rain_context
from collections import defaultdict
import json
import math
from pathlib import Path
import re
from threading import Lock
import unicodedata

CONTEXT_LIMIT = 40_000
METHOD = (
    'ATSM es anomalía de temperatura superficial; TSM es nivel absoluto, en °C. '
    'Las mediciones costeras IMARPE y las medias de las áreas Niño NOAA son productos distintos. '
    'Paita actual usa IMARPE; los históricos 1982/83 y 1997/98 proceden del Excel original copiado a valores. '
    'Los graficos de Lluvias/Sequias muestran anomalias y medias en mm/dia. daily_observations contiene precipitacion observada en mm de cada dia y acumulados por estacion con cobertura explicita; no confundirlos. Se netean primero los valores positivos '
    'y negativos de cada estación a lo largo del período. Los departamentos promedian estaciones; '
    'las regiones usan los pesos originales del dashboard. El indicador exceso=max(anomalía neta,0); '
    'déficit=max(-anomalía neta,0). El cuadro adicional conserva media, máximo y mínimo con signo '
    '(para sequías, signo invertido). Puede mostrar media negativa mientras la tabla principal muestra 0,00. '
    'Semanas cerradas se agrupan por estación ponderando sus días observados antes del promedio espacial. '
    'Faltantes nunca son ceros; las fechas de consulta no equivalen a fechas de observación. '
    'Caudales: porcentaje=caudal/umbral rojo oficial*100; no mide llenado de un reservorio ni garantiza '
    'desborde al 100%. Respeta aggregation y time_precision: una media diaria no es un caudal horario. '
    'Subsuperficial: solo meses cerrados GODAS; la animación PPT es una secuencia cualitativa '
    'del corte ecuatorial, no un avance numérico del área Niño 1+2. No deduzcas valores de imágenes.'
)
DROP_KEYS = {'geography', 'globe_geography', 'coordinates', 'geometry', 'features',
             'frames', 'image_data_url', 'data_url', 'image', 'base64', 'crop_box',
             'source_file', 'file', 'source_sha256', 'sha256', 'image_sha256',
             'station_ids', 'historical_cohort_station_ids'}


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def normalized(text):
    value = ''.join(c for c in unicodedata.normalize('NFKD', str(text).lower())
                    if not unicodedata.combining(c))
    return value.replace('–', '-').replace('—', '-').replace('−', '-')


def historical_question(text, data):
    """A current-year question does not need every past-event calendar."""
    current_year = int(str(data.get('generated_on', '9999'))[:4])
    older_years = any(int(year) < current_year for year in re.findall(r'\b(?:19|20)\d{2}\b', text))
    return older_years or bool(re.search(r'\b(?:82|83|97|98)\b', text)) or any(
        word in text for word in ['histor', 'evento', 'episodio'])


def clean(value, key=''):
    """Strip binary assets, machine paths and bookkeeping before any API request."""
    if key in DROP_KEYS:
        return None
    if isinstance(value, dict):
        return {k: clean(v, k) for k, v in value.items() if k not in DROP_KEYS}
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, str):
        if value.startswith('data:') or re.search(r'^[A-Za-z]:[\\/]', value):
            return None
        return value[:3000]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


class Snapshot:
    """Cache only until the atomically replaced HTML file changes."""
    def __init__(self, path: Path):
        self.path = Path(path)
        self._signature = None
        self._data = None
        self._lock = Lock()

    def load(self):
        with self._lock:
            stat = self.path.stat()
            signature = (stat.st_mtime_ns, stat.st_size)
            if signature != self._signature:
                text = self.path.read_text(encoding='utf-8')
                tail = text.rsplit('<script>window.DATA=', 1)
                if len(tail) != 2:
                    raise ValueError('El HTML no contiene una instantánea del dashboard.')
                data, _ = json.JSONDecoder().raw_decode(tail[1])
                if not isinstance(data, dict) or not data.get('generated_at'):
                    raise ValueError('La instantánea no tiene fecha de generación.')
                self._data, self._signature = data, signature
            return self._data


def merge_stations(rows):
    """Equivalent to rainMergedStations, with no temporal zero imputation."""
    groups = defaultdict(list)
    for row in rows:
        for station in (row or {}).get('station_values', []):
            if station.get('station_id') and number(station.get('rain')) and station.get('day_count', 0) > 0:
                groups[station['station_id']].append(station)
    result = []
    for samples in groups.values():
        days = sum(s['day_count'] for s in samples)
        baseline = (sum(s['baseline'] * s['day_count'] for s in samples) / days
                    if all(number(s.get('baseline')) for s in samples) else None)
        dates = sorted(s['through'] for s in samples if s.get('through'))
        result.append({**samples[0], 'day_count': days,
                       'rain': sum(s['rain'] * s['day_count'] for s in samples) / days,
                       'baseline': baseline, 'through': dates[-1] if dates else None})
    return result


def rain_summary(stations, indicator):
    """Equivalent to rainAnomalySummary; extrema remain signed, like the small table."""
    sign = -1 if indicator == 'drought' else 1
    groups = defaultdict(list)
    for station in stations:
        if number(station.get('rain')) and number(station.get('baseline')) and station.get('day_count', 0) > 0:
            groups[station.get('department', '')].append(
                {**station, 'signed_anomaly': sign * (station['rain'] - station['baseline'])})
    all_stations = [station for members in groups.values() for station in members]
    departments = []
    for members in groups.values():
        supplied = members[0].get('department_weight')
        weight = supplied if number(supplied) and supplied > 0 else 1
        signed = sum(s['signed_anomaly'] for s in members) / len(members)
        departments.append((signed, weight))
    total = sum(weight for _, weight in departments)
    mean = sum(value * weight for value, weight in departments) / total if total else None
    smallest = min(all_stations, key=lambda s: s['signed_anomaly']) if all_stations else None
    largest = max(all_stations, key=lambda s: s['signed_anomaly']) if all_stations else None
    return {'signed_mean': mean, 'displayed_value': max(mean, 0) if mean is not None else None,
            'minimum': smallest['signed_anomaly'] if smallest else None,
            'maximum': largest['signed_anomaly'] if largest else None,
            'minimum_station': smallest.get('station_id') if smallest else None,
            'maximum_station': largest.get('station_id') if largest else None,
            'station_count': len(all_stations), 'unit': 'mm/día'}


def rain_periods(weekly, values, indicator):
    """Return the same combined-closed-weeks/individual-open-days table periods."""
    periods = weekly.get('periods', [])
    entries = [{**period, 'observation': values[i] if i < len(values) else None}
               for i, period in enumerate(periods)]
    weeks = [row for row in entries if row.get('kind') == 'week']
    if len(weeks) >= 2:
        observations = [row['observation'] for row in weeks if row['observation']]
        merged = {'start': weeks[0]['start'], 'end': weeks[-1]['end'], 'kind': 'week',
                  'combined': True, 'observation': {'station_values': merge_stations(observations)}}
        entries = [merged, *[row for row in entries if row.get('kind') != 'week']]
    return [{k: v for k, v in row.items() if k != 'observation'} | {
        'summary': rain_summary((row.get('observation') or {}).get('station_values', []), indicator)}
        for row in entries]


def last_defined(values):
    return next(({'index': i, 'value': v} for i, v in reversed(list(enumerate(values))) if number(v)), None)


def overview(data):
    current, weekly = data.get('rain_current', {}), data.get('rain_weekly', {})
    departments = {}
    for name, values in current.get('departments', {}).items():
        periods = rain_periods(weekly, weekly.get('period_departments', {}).get(name, []), 'rain')
        last = periods[-1] if periods else {}
        summary = last.get('summary', {})
        departments[name] = {'monthly_anomaly': last_defined(values.get('anomaly', [])),
                             'period': [last.get('start'), last.get('end')],
                             'latest_net': summary.get('signed_mean'),
                             'displayed_excess': summary.get('displayed_value'),
                             'minimum': summary.get('minimum'), 'maximum': summary.get('maximum'),
                             'station_count': summary.get('station_count')}
    regions = {}
    for region in data.get('regions', []):
        key = region['id']
        periods = rain_periods(weekly, weekly.get('period_regions', {}).get(key, []), 'rain')
        last = periods[-1] if periods else {}
        summary = last.get('summary', {})
        net = summary.get('signed_mean')
        regions[key] = {'name': region['name'],
            'monthly_excess': last_defined(current.get('regions', {}).get('rain', {}).get(key, [])),
            'monthly_deficit': last_defined(current.get('regions', {}).get('drought', {}).get(key, [])),
            'period': [last.get('start'), last.get('end')], 'latest_net': net,
            'displayed_excess': summary.get('displayed_value'),
            'displayed_deficit': max(-net, 0) if number(net) else None,
            'station_count': summary.get('station_count')}
    river_data = data.get('caudales', {})
    source_urls = list(dict.fromkeys(s['source_url'] for s in river_data.get('stations', []) if s.get('source_url')))
    river_stations = []
    for station in river_data.get('stations', []):
        compact = {k: station.get(k) for k in ['id', 'river', 'name', 'department',
            'flow', 'red_threshold', 'percent', 'observed_at', 'aggregation', 'status',
            'time_precision', 'measurement_label', 'level', 'note'] if station.get(k) is not None or k == 'flow'}
        if station.get('source_url'):
            compact['source_ref'] = source_urls.index(station['source_url'])
        river_stations.append(compact)
    layers = data.get('subsurface', {}).get('layers', {})
    return {'rain_cutoff': current.get('latest_date'), 'rain_departments': departments,
            'rain_month_labels': data.get('months'), 'rain_regions': regions,
            'rain_source_url': 'https://www.senamhi.gob.pe/mapas/mapa-estaciones-2/',
            'rain_reference_source': data.get('metadata', {}).get('source', 'PISCO V3'),
            'rain_retrieved_at': weekly.get('retrieved_at'),
            'caudales': clean({**{k: river_data.get(k) for k in ['source_url', 'retrieved_at', 'note']},
                'flow_unit': 'm³/s', 'sources': source_urls, 'stations': river_stations}),
            'coastal_stations': clean([{k: station.get(k) for k in
                ['id', 'name', 'latest']}
                for station in data.get('coastal_imarpe', {}).get('stations', [])]),
            'coastal_source_url': data.get('coastal_imarpe', {}).get('source_url'),
            'subsurface': {key: clean({'latest_month': layer.get('latest_month'),
                'depth': layer.get('depth'), 'latest': layer.get('rows', [None])[-1]})
                for key, layer in layers.items()},
            'atsm_latest': {name: clean(monitor.get('chart_rows', [None])[-1])
                for name, monitor in ocean_monitors(data).items() if monitor.get('chart_rows')},
            'atsm_sources': {name: {k: monitor.get(k) for k in ['index', 'monthly_url', 'weekly_url', 'retrieved_at']}
                for name, monitor in ocean_monitors(data).items()},
            'subsurface_source_url': data.get('subsurface', {}).get('source_url'),
            'global_sst_period': clean({k: data.get('global_sst', {}).get('current', {}).get(k)
                for k in ['period_start', 'period_end', 'report_date', 'source_url']})}


def ocean_monitors(data):
    current = data.get('atsm_current', {})
    return {'nino12': current, 'nino34': current.get('other_indices', {}).get('nino34', {}),
            'paita': data.get('paita', {})}


def selected_rows(rows, question, default_count=18):
    years = re.findall(r'\b(?:19|20)\d{2}\b', question)
    if years:
        return [row for row in rows if str(row.get('month', row.get('date', '')))[:4] in years]
    return rows[-default_count:]


def mentions(text, name):
    pattern = re.escape(normalized(name)).replace(r'\ ', r'\s+')
    return bool(name) and bool(re.search(r'(?<!\w)' + pattern + r'(?!\w)', text))


def ambiguous_scope(text):
    return any(term in text for term in ['esta zona', 'aqui', 'este departamento',
        'region seleccionada', 'zona seleccionada', 'este indicador', 'el indicador actual'])


def geography_selection(data, text, filters):
    departments = data.get('departments', [])
    names = {d['name'] for d in departments if mentions(text, d['name'])}
    regions = {r['id'] for r in data.get('regions', [])
               if mentions(text.replace('-', ' '), r['name'].replace('-', ' '))}
    names |= {d['name'] for d in departments if d.get('region') in regions}
    regions |= {d['region'] for d in departments if d['name'] in names}
    if not names and not regions and ambiguous_scope(text):
        selected = filters.get('department')
        names = {d['name'] for d in departments if d['name'] == selected}
        regions = {d['region'] for d in departments if d['name'] in names}
        if not regions and filters.get('region'):
            regions = {filters['region']}
            names = {d['name'] for d in departments if d.get('region') in regions}
    return sorted(names), sorted(regions)


def question_topics(data, text):
    topics = set()
    if 'sequia' in text or 'deficit' in text:
        topics.add('drought')
    if any(word in text for word in ['lluv', 'llov', 'pisco', 'precipit']):
        topics.add('rain')
    if any(word in text for word in ['subsuperfic', 'profund', 'godas']):
        topics.add('subsurface')
    if any(word in text for word in ['atsm', 'tsm', 'paita', 'imarpe', 'global']):
        topics.add('atsm')
    if 'subsurface' not in topics and any(word in text for word in ['nino', 'temperatura']):
        topics.add('atsm')
    department_names = {normalized(department['name']) for department in data.get('departments', [])}
    if any(mentions(text, station.get('name', '')) and normalized(station.get('name', '')) not in department_names
           for station in data.get('coastal_imarpe', {}).get('stations', [])):
        topics.add('atsm')
    if any(mentions(text, sid) or (mentions(text, station.get('name', '')) and (normalized(station.get('name', '')) not in department_names or 'estacion' in text))
           for sid, station in data.get('rain_daily_observations', {}).get('stations', {}).items()):
        topics.add('rain')
    river_names = [s.get('river', '') for s in data.get('caudales', {}).get('stations', [])]
    if (re.search(r'\brios?\b', text) or any(word in text for word in ['caudal', 'capacidad', 'desbord']) or
            any(mentions(text, name) and normalized(name) not in department_names for name in river_names)):
        topics.add('caudales')
    if not topics and any(mentions(text, d['name']) for d in data.get('departments', [])):
        topics.add('rain')
    return topics


def retrieval_text(data, message, history):
    text = normalized(message)
    if len(text) < 110 and not question_topics(data, text):
        followup = re.search(r'\b(y|eso|esos|esa|mismo|misma|antes|ahora|en|ayer|anteayer)\b', text)
        if followup:
            for item in reversed(history or []):
                if item.get('role') != 'user' or not isinstance(item.get('content'), str):
                    continue
                previous = normalized(item['content'][-2000:])
                names, regions = geography_selection(data, previous, {})
                elliptical = bool(re.match(r'^\W*y\b', previous))
                if question_topics(data, previous) and (names or regions or not elliptical):
                    return previous + '\nPregunta de seguimiento: ' + text
    return text

def rain_context(data, message, filters, metrics=None):
    text = normalized(message)
    names, region_ids = geography_selection(data, text, filters)
    metrics = metrics or (['drought'] if 'sequia' in text else ['rain'])
    indicator = 'drought' if metrics == ['drought'] else 'rain'
    current, weekly = data.get('rain_current', {}), data.get('rain_weekly', {})
    historical = current.get('historical_series', data.get('series', {}))
    want_history = historical_question(text, data)
    historical_metrics = ['anomaly', *['drought_mm' if m == 'drought' else 'precip_excess_mm' for m in metrics]]
    selected_departments = {}
    for name in names:
        entry = {'monthly': {k: current.get('departments', {}).get(name, {}).get(k) for k in
                 ['rain', 'anomaly', 'precip_excess_mm', 'drought_mm', 'projection', 'last_dates', 'station_count']},
                 'historical': {event: {key: series.get(key) for key in historical_metrics}
                    for event, series in historical.get(name, {}).items()} if want_history else None,
                 'table_periods': rain_periods(weekly, weekly.get('period_departments', {}).get(name, []), indicator)}
        if len(metrics) > 1:
            entry['drought_table_periods'] = rain_periods(weekly, weekly.get('period_departments', {}).get(name, []), 'drought')
        selected_departments[name] = clean(entry)
    selected_regions = {}
    for region_id in region_ids or [r['id'] for r in data.get('regions', [])]:
        entry = {'id': region_id,
                 'monthly_values': current.get('regions', {}).get(indicator, {}).get(region_id),
                 'historical': current.get('historical_regional_indicators', {}).get(indicator, {}).get(region_id) if want_history else None,
                 'table_periods': rain_periods(weekly, weekly.get('period_regions', {}).get(region_id, []), indicator)}
        if len(metrics) > 1:
            entry['drought_monthly_values'] = current.get('regions', {}).get('drought', {}).get(region_id)
            entry['drought_table_periods'] = rain_periods(weekly, weekly.get('period_regions', {}).get(region_id, []), 'drought')
        selected_regions[region_id] = clean(entry)
    return {'daily_observations': daily_rain_context(data, text, filters, names, region_ids),
            'indicator': indicator, 'metrics': metrics, 'unit': 'mm/día',
            'monthly_labels': data.get('months'), 'season': current.get('label'),
            'source': 'SENAMHI; referencia local PISCO V3', 'cutoff_date': current.get('latest_date'),
            'departments': selected_departments, 'regions': selected_regions,
            'region': next(iter(selected_regions.values()), {})}


def ocean_context(data, text, filters):
    explicit = set()
    for key, pattern in [('paita', r'\bpaita\b'), ('nino34', r'3\s*[.,]\s*4'), ('nino12', r'1\s*\+\s*2')]:
        if re.search(pattern, text):
            explicit.add(key)
    coastal_mentioned = any(mentions(text, station.get('name', ''))
        for station in data.get('coastal_imarpe', {}).get('stations', []))
    wanted = explicit or (set() if coastal_mentioned else
        {filters.get('oceanIndex', 'nino12')} if ambiguous_scope(text) else set(ocean_monitors(data)))
    result = {}
    for name, monitor in ocean_monitors(data).items():
        if name not in wanted:
            continue
        entry = {k: monitor.get(k) for k in ['index', 'as_of', 'units', 'source_label', 'monthly_url', 'weekly_url',
            'retrieved_at', 'anomaly_method_note', 'official_daily_anomaly_url', 'historical_source', 'period_rows', 'weekly_rows']}
        if historical_question(text, data):
            entry['calendar'] = monitor.get('calendar')
            entry['sst'] = monitor.get('sst')
        entry['rows'] = selected_rows(monitor.get('chart_rows', []), text, 18)
        result[name] = clean(entry)
    return result


def subsurface_context(data, text, filters):
    source = data.get('subsurface', {})
    result = clean({k: source.get(k) for k in
        ['region', 'latitude', 'longitude', 'baseline', 'units', 'source_url', 'consultation_at']})
    requested = {key for key in source.get('layers', {}) if re.search(
        r'(?<!\d)' + r'\s*-\s*'.join(re.escape(part) for part in key.split('-')) + r'(?!\d)', text)}
    depths = requested or ({filters.get('subsurfaceDepth', '0-50')} if ambiguous_scope(text) else set(source.get('layers', {})))
    result['layers'] = {}
    for key, layer in source.get('layers', {}).items():
        if key not in depths:
            continue
        entry = {k: layer.get(k) for k in ['depth', 'latest_month', 'source_label', 'monthly_visual_url', 'monthly_data_url', 'retrieved_at']}
        if historical_question(text, data):
            entry['calendar'] = layer.get('calendar')
        entry['rows'] = selected_rows(layer.get('rows', []), text, 12 if len(depths) == 1 else 3)
        result['layers'][key] = clean(entry)
    animation = source.get('animation', {})
    result['animation'] = clean({k: animation.get(k) for k in
        ['start_date', 'end_date', 'source_url', 'method', 'numeric_index']})
    return result


def fit_context(result):
    """Keep overview facts for every topic; reduce redundant history before refusing."""
    if len(json.dumps(result, ensure_ascii=False, allow_nan=False)) <= CONTEXT_LIMIT:
        return result
    result = {**result, 'overview': dict(result['overview'])}
    # A column-oriented overview preserves every station and department while
    # removing repeated field names. Detailed requested series remain untouched.
    for key in ['rain_departments', 'rain_regions']:
        records = result['overview'].get(key, {})
        if records:
            columns = list(next(iter(records.values())))
            result['overview'][key] = {'columns': ['id', *columns],
                'rows': [[name, *[record.get(column) for column in columns]] for name, record in records.items()]}
    if len(json.dumps(result, ensure_ascii=False, allow_nan=False)) <= CONTEXT_LIMIT:
        return result
    daily = result.get('rain', {}).get('daily_observations')
    if daily and daily.get('interval_departments'):
        reduced = {**daily, 'department_series': {},
                   'days': daily.get('days', []) if len(daily.get('days', [])) == 1 else [],
                   'summary_only': True,
                   'detail_note': 'Se conservan resumenes y extremos del intervalo; el detalle diario extenso requiere una consulta mas acotada.'}
        rain = {key: value for key, value in result['rain'].items()
                if key != 'daily_observations'}
        result = {**result, 'rain': {**rain, 'daily_observations': reduced}}
        topics = set(result.get('requested_topics', ['rain']))
        def requested_overview(key):
            if key.startswith('rain_'): return bool(topics & {'rain', 'drought'})
            if key == 'caudales': return 'caudales' in topics
            if key.startswith(('atsm_', 'coastal_', 'global_sst')): return 'atsm' in topics
            if key.startswith('subsurface'): return 'subsurface' in topics
            return True
        result['overview'] = {key: value for key, value in result['overview'].items() if requested_overview(key)}
        if len(json.dumps(result, ensure_ascii=False, allow_nan=False)) > CONTEXT_LIMIT:
            result['overview'] = {key: value for key, value in result['overview'].items() if key not in {'rain_departments', 'rain_regions'}}
            reduced['overview_reduction_note'] = 'Se omiten resumenes mensuales redundantes para priorizar el intervalo diario solicitado.'
        if len(json.dumps(result, ensure_ascii=False, allow_nan=False)) <= CONTEXT_LIMIT:
            return result
    raise ValueError('La consulta reúne muchos períodos y zonas. Indica en el chat qué región o período quieres analizar primero.')


def build_context(data, message, filters, history=None):
    """Retrieve across the full dashboard; page filters only resolve 'esta zona'."""
    text = retrieval_text(data, message, history)
    topics = question_topics(data, text)
    if not topics and ambiguous_scope(text):
        topics = {filters.get('indicator', 'rain')}
    result = {'generated_at': data.get('generated_at'), 'generated_on': data.get('generated_on'),
              'selected_filters': dict(filters), 'requested_topics': sorted(topics), 'methodology': METHOD,
              'rain_methodology': clean({k: data.get('metadata', {}).get('station_comparison', {}).get(k)
                  for k in ['baseline', 'projection_method', 'closed_month_method', 'regional_method', 'comparability', 'trace_policy']}),
              'regions': data.get('regions', []), 'departments': data.get('departments', []),
              'overview': overview(data),
              'scope_note': 'Acceso a todos los indicadores y zonas del HTML publicado, independientemente de '
                  'los filtros de la página. Los filtros solo resuelven referencias ambiguas como «esta zona». '
                  'No hay consulta meteorológica en vivo. Las filas ausentes no se estiman. '
                  'Si falta detalle, pide al usuario la región o período en el chat; no necesita cambiar de pestaña.'}
    metrics = [metric for metric in ['rain', 'drought'] if metric in topics]
    if metrics:
        result['rain'] = rain_context(data, text, filters, metrics)
    if 'atsm' in topics:
        result['ocean'] = ocean_context(data, text, filters)
        coastal = data.get('coastal_imarpe', {})
        result['coastal_imarpe'] = clean({k: coastal.get(k) for k in ['source_url', 'consulted_at', 'method_note', 'as_of']})
        result['coastal_imarpe']['stations'] = clean([
            {**{k: station.get(k) for k in ['id', 'name', 'latest', 'anomaly_url', 'temperature_url']},
             'series': selected_rows(station.get('series', []), text, 18)}
            for station in coastal.get('stations', []) if mentions(text, station.get('name', ''))])
        if 'global' in text or (ambiguous_scope(text) and filters.get('oceanIndex') == 'global'):
            result['global_sst'] = clean({k: data.get('global_sst', {}).get(k) for k in
                ['retrieved_at', 'current', 'historical', 'historical_selection_criterion', 'comparability_note']})
    if 'subsurface' in topics:
        result['subsurface'] = subsurface_context(data, text, filters)
    return fit_context(result)
