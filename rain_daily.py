"""Render rainfall amounts as calendar-month daily means, leaving sources intact."""
from __future__ import annotations

import calendar
from copy import deepcopy
import math
import re


FIELDS = ('rain', 'anomaly', 'precip_excess_mm', 'drought_mm')
MONTHS = (7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6)
DAILY_METHOD = ('Promedio diario por estación: suma de cantidades numéricas / días '
                'con cantidad numérica; promedio entre las mismas estaciones. '
                'Ceros cuentan; faltantes y trazas no cuantificadas no cuentan.')
CLOSED_METHOD = ('Promedio diario del mes: suma mensual / días calendario. '
                 'Solo estaciones con cantidades numéricas para todos los días del mes.')


def _divisors(season):
    match = re.fullmatch(r'(\d{4})/(\d{2}|\d{4})', str(season))
    if not match:
        raise ValueError(f'Episodio de lluvias inválido: {season}')
    year = int(match[1])
    if int(match[2]) != (year + 1 if len(match[2]) == 4 else (year + 1) % 100):
        raise ValueError(f'Episodio de lluvias no consecutivo: {season}')
    return [calendar.monthrange(year if month >= 7 else year + 1, month)[1]
            for month in MONTHS]


def _values(values, divisors):
    if not isinstance(values, (list, tuple)) or len(values) != 12:
        raise ValueError('Cada serie de lluvias debe contener 12 meses.')
    if any(value is not None and (isinstance(value, bool) or
           not isinstance(value, (int, float)) or not math.isfinite(value)) for value in values):
        raise ValueError('Las lluvias deben ser cantidades finitas o datos faltantes.')
    return [None if value is None else value / days for value, days in zip(values, divisors)]


def _department(values, season):
    divisors = _divisors(season)
    converted = {**deepcopy(values), **{field: _values(values[field], divisors)
                                      for field in FIELDS if field in values}}
    if 'coverage' in values:
        converted['coverage'] = [
            {**deepcopy(row), 'note':
             (DAILY_METHOD if row.get('projection_status') == 'projected' else
              'Mes abierto: sin cantidades numéricas disponibles.' if row.get('projection_status') == 'waiting'
              else CLOSED_METHOD) + ' Cobertura: ' + str(row.get('status', 'missing'))}
            for row in values['coverage']]
    return converted


def _history(series):
    return {name: {season: _department(values, season) for season, values in events.items()}
            for name, events in series.items()}


def _regional_history(regions):
    return {region: {season: _values(values, _divisors(season))
                     for season, values in events.items()} for region, events in regions.items()}


def _metadata(metadata):
    rain_formula = 'max(promedio entre estaciones de lluvia diaria media menos referencia diaria de cada estación, 0), en mm/día'
    drought_formula = 'max(promedio entre estaciones de referencia diaria menos lluvia diaria media de cada estación, 0), en mm/día'
    indicators = {**deepcopy(metadata.get('indicator_calculation', {})),
                  'precip_excess_mm': rain_formula, 'drought_mm': drought_formula,
                  'baseline': 'Referencia mensual PISCO 1981-2025 / días calendario del mes y año comparado.'}
    if 'rain' in indicators:
        indicators['rain'] = rain_formula
    if 'drought' in indicators:
        indicators['drought'] = drought_formula
    return {**deepcopy(metadata), 'unit': 'mm/día', 'units': 'mm/día', 'temporal_aggregation': 'daily_mean',
            'calculation': 'Anomalía diaria = lluvia diaria media menos referencia diaria media; referencia mensual del mismo mes calendario PISCO 1981-2025 / días calendario del mes y año comparado.',
            'indicator_calculation': indicators,
            'baseline': 'Promedio diario PISCO 1981-2025 en las mismas estaciones; referencia mensual / días calendario del mes comparado.',
            'projection_method': DAILY_METHOD,
            'closed_month_method': CLOSED_METHOD,
            'daily_mean_method': 'Meses históricos y cerrados: cantidad mensual / días calendario del mes y año del episodio. Mes abierto: promedio de las medias diarias de cada estación.'}


def _current(current):
    season = current['label']
    divisors = _divisors(season)
    return {**deepcopy(current),
            'departments': {name: _department(values, season) for name, values in current['departments'].items()},
            'regions': {metric: {region: _values(values, divisors) for region, values in regions.items()}
                        for metric, regions in current['regions'].items()},
            'historical_series': _history(current['historical_series']),
            'historical_regional_indicators': {metric: _regional_history(regions)
                                               for metric, regions in current['historical_regional_indicators'].items()},
            'metadata': _metadata(current.get('metadata', {}))}


def to_daily_rainfall(payload):
    """Return a detached daily-mean presentation payload; repeated conversion is safe.

    Monthly projection flags remain as legacy advance flags for the UI. Dividing
    the monthly estimate by its calendar length exactly recovers the observed
    mean of station daily means, without predicting unobserved rainfall.
    """
    if payload.get('metadata', {}).get('temporal_aggregation') == 'daily_mean':
        return deepcopy(payload)
    result = {**deepcopy(payload), 'metadata': _metadata(payload.get('metadata', {}))}
    if 'series' in payload:
        result['series'] = _history(payload['series'])
    for field in ('regional_rain_series', 'regional_drought_series'):
        if field in payload:
            result[field] = _regional_history(payload[field])
    if 'regional_indicators' in payload:
        result['regional_indicators'] = {metric: _regional_history(regions)
                                         for metric, regions in payload['regional_indicators'].items()}
    if payload.get('rain_current') is not None:
        result['rain_current'] = _current(payload['rain_current'])
    if 'station_comparison' in payload.get('metadata', {}):
        result['metadata']['station_comparison'] = _metadata(payload['metadata']['station_comparison'])
    return result
