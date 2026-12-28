"""Current source rainfall compared with the PISCO calendar-month baseline."""
from __future__ import annotations

import calendar
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from .modelo import build_series, load_csv, merge_observations, normalize_department

MONTHS = [7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6]
MIN_PROJECTION_DAYS = 1


def _historical(historical):
    departments = {item["name"]: str(item["region"]) for item in historical["departments"]}
    climatology = {}
    for name in departments:
        reference = None
        for event in historical["series"][name].values():
            if len(event["rain"]) != 12 or len(event["anomaly"]) != 12:
                raise ValueError("Climatología histórica requiere 12 meses")
            baseline = [float(rain) - float(anomaly) for rain, anomaly in zip(event["rain"], event["anomaly"])]
            if any(not math.isfinite(value) or value < 0 for value in baseline):
                raise ValueError("Climatología histórica no válida")
            if reference is not None and not all(math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-8) for a,b in zip(reference,baseline)):
                raise ValueError("Climatologías históricas contradictorias")
            reference = baseline
        if reference is None:
            raise ValueError("Faltan episodios históricos")
        climatology[name] = reference
    weights = historical["metadata"]["spatial_weights"]
    if set(weights) != set(departments) or any(not math.isfinite(float(value)) or float(value) <= 0 for value in weights.values()):
        raise ValueError("Pesos espaciales históricos no válidos")
    for region in set(departments.values()):
        if not math.isclose(sum(float(weights[name]) for name in departments if departments[name] == region),1.,abs_tol=1e-8):
            raise ValueError("Los pesos regionales históricos deben sumar uno")
    return departments, climatology, weights


def _department_series(name, records, monthly, references, inventory_ids, months, today):
    result = {key: [] for key in ("rain", "anomaly", "precip_excess_mm", "drought_mm", "projection", "last_dates", "coverage", "station_ids", "station_count")}
    observed = []
    for index, (year, month) in enumerate(months):
        subset = [item for item in records if item.department == name and item.date.startswith(f"{year}-{month:02d}-")]
        valid = [item for item in subset if item.precipitation_mm is not None]
        reported_dates = [item.date for item in subset if item.precipitation_mm is not None or item.quality == "trace"]
        last_date = max(reported_dates,default=None)
        observed.extend(reported_dates)
        open_month = (year,month) == (today.year,today.month)
        stations = {}
        for item in valid:
            station_days = stations.setdefault(item.station_id,{})
            if item.date in station_days and station_days[item.date] != item.precipitation_mm:
                raise ValueError('Cantidades contradictorias para estación y día')
            station_days[item.date] = item.precipitation_mm
        stations = {key:list(days.values()) for key,days in stations.items()}
        days_in_month = calendar.monthrange(year,month)[1]
        excluded_incomplete = 0
        excluded_insufficient = 0
        if (year,month) < (today.year,today.month):
            reported_stations = {item.station_id for item in subset}
            complete = {key:values for key,values in stations.items() if len(values) == days_in_month}
            excluded_incomplete = len(reported_stations - set(complete))
            stations = complete
        elif open_month:
            eligible = {key:values for key,values in stations.items() if len(values) >= MIN_PROJECTION_DAYS}
            excluded_insufficient = len({item.station_id for item in subset} - set(eligible))
            stations = eligible
        projected = open_month and bool(stations)
        totals = {key: sum(values) * days_in_month / len(values) if projected else sum(values)
                  for key, values in stations.items()}
        rain = mean(totals.values()) if totals else None
        cohort = sorted(stations) if stations else sorted(inventory_ids)
        baseline = mean(references[key]['monthly_climatology'][month-1] for key in cohort) if cohort else None
        anomaly = rain - baseline if rain is not None else None
        row = monthly.get((year,month),{}).get("departments",{}).get(name)
        coverage = dict(row) if row else {"status":"missing", "coverage_ratio":None, "station_count":0, "eligible_station_count":0}
        coverage['matched_cohort_station_count'] = len(stations)
        coverage['excluded_incomplete_station_count'] = excluded_incomplete
        coverage['projection_minimum_days'] = MIN_PROJECTION_DAYS
        coverage['excluded_insufficient_projection_station_count'] = excluded_insufficient
        coverage['projection_status'] = 'projected' if projected else 'waiting' if open_month else 'not_applicable'
        coverage['historical_cohort_station_ids'] = cohort
        note = ("Proyección por estación con los días numéricos disponibles: suma observada × días del mes / días numéricos; " if projected else
                "Mes abierto: sin días numéricos disponibles por estación; sin valor mensual estimado; " if open_month else
                "Mes cerrado: únicamente estaciones con cantidad numérica para todos los días calendario; ")
        coverage["note"] = note + "cobertura " + coverage["status"]
        result["rain"].append(rain)
        result["anomaly"].append(anomaly)
        result["precip_excess_mm"].append(max(anomaly, 0.) if anomaly is not None else None)
        result["drought_mm"].append(max(-anomaly, 0.) if anomaly is not None else None)
        result["projection"].append(projected)
        result["last_dates"].append(last_date)
        result["coverage"].append(coverage)
        result['station_ids'].append(cohort)
        result['station_count'].append(len(stations))
    result["last_date"] = max(observed,default=None)
    return result


def _reference_stations(station_reference, inventory, records):
    references = station_reference.get('stations')
    if not isinstance(references, dict):
        raise ValueError('Referencia PISCO debe contener stations por identificador')
    matched, excluded = {}, set()
    for station in inventory:
        key = station['station_id']
        reference = references.get(key)
        if reference is None or not _same_location(station, reference):
            excluded.add(key)
            continue
        baseline = reference.get('monthly_climatology', [])
        if len(baseline) != 12 or any(not math.isfinite(float(value)) or float(value) < 0 for value in baseline):
            raise ValueError(f'Climatología PISCO de estación inválida: {key}')
        for values in reference.get('events', {}).values():
            if len(values) != 12 or any(not math.isfinite(float(value)) or float(value) < 0 for value in values):
                raise ValueError(f'Episodio PISCO de estación inválido: {key}')
        matched[key] = reference
    filtered = []
    for item in records:
        reference = matched.get(item.station_id)
        position = {'department':item.department, 'latitude':item.latitude, 'longitude':item.longitude}
        if reference is None or not _same_location(position, reference):
            excluded.add(item.station_id)
        else:
            filtered.append(item)
    return matched, filtered, sorted(excluded)


def _same_location(station, reference):
    if normalize_department(station.get('department', '')) != normalize_department(reference.get('department', '')):
        return False
    for key in ('latitude', 'longitude'):
        try:
            current, original = float(station[key]), float(reference[key])
        except (KeyError, TypeError, ValueError):
            return False
        if not math.isfinite(current) or not math.isfinite(original) or not math.isclose(current, original, abs_tol=1e-5, rel_tol=0):
            return False
    return True


def _matched_history(departments, current, references, events, weights):
    result = {}
    for department in departments:
        result[department] = {}
        for event in events:
            values = {key:[] for key in ('rain','anomaly','precip_excess_mm','drought_mm')}
            for index, month in enumerate(MONTHS):
                cohort = current[department]['station_ids'][index]
                available = bool(cohort) and all(event in references[key].get('events', {}) for key in cohort)
                rain = mean(references[key]['events'][event][index] for key in cohort) if available else None
                baseline = mean(references[key]['monthly_climatology'][month-1] for key in cohort) if available else None
                anomaly = rain-baseline if rain is not None else None
                excess = max(anomaly, 0.) if anomaly is not None else None
                deficit = max(-anomaly, 0.) if anomaly is not None else None
                for key, value in (('rain',rain),('anomaly',anomaly),('precip_excess_mm',excess),('drought_mm',deficit)):
                    values[key].append(value)
            result[department][event] = values
    regional = {'rain':{}, 'drought':{}}
    for region in sorted(set(departments.values())):
        members = [name for name in departments if departments[name] == region]
        for label, sign in (('rain', 1.), ('drought', -1.)):
            regional[label][region] = {event:[max(sign * math.fsum(float(weights[name])*result[name][event]['anomaly'][index] for name in members), 0.)
                if all(result[name][event]['anomaly'][index] is not None for name in members) else None for index in range(12)] for event in events}
    return result, regional


def _regional_series(departments, series, weights):
    regions = {"rain":{}, "drought":{}}
    details, coverage = {}, {}
    for region in sorted(set(departments.values())):
        members = [name for name in departments if departments[name] == region]
        region_coverage, projection, last_dates, available_weights = [], [], [], []
        for index in range(12):
            available = [name for name in members if series[name]["rain"][index] is not None]
            weight = sum(float(weights[name]) for name in available)
            region_coverage.append({"weight_coverage":weight, "reporting_departments":available,
                                   "expected_departments":members, "status":"missing" if not available else "partial" if len(available)!=len(members) or any(series[name]["coverage"][index]["status"]!="complete" for name in available) else "complete"})
            available_weights.append(weight)
            projection.append(any(series[name]["projection"][index] for name in available))
            last_dates.append(max((series[name]["last_dates"][index] for name in members if series[name]["last_dates"][index]),default=None))
        for label, sign in (("rain", 1.), ("drought", -1.)):
            regions[label][region] = [max(sign * math.fsum(float(weights[name])*series[name]['anomaly'][index] for name in members), 0.)
                                      if all(series[name]['anomaly'][index] is not None for name in members) else None for index in range(12)]
        coverage[region] = region_coverage
        details[region] = {"projection":projection, "last_dates":last_dates,
                           "last_date":max((value for value in last_dates if value),default=None),
                           "weight_coverage":available_weights,"coverage":region_coverage,
                           "note":"Pesos físicos históricos sin renormalización; agregado no disponible si falta un departamento."}
    return regions, details, coverage


def build_monitoring(observations, station_inventory, historical, end, station_reference, today=None):
    """Build July–June current curves; only the current calendar month is projected."""
    current_date = date.fromisoformat(today) if isinstance(today,str) else today or datetime.now(ZoneInfo('America/New_York')).date()
    cutoff = date.fromisoformat(end)
    if cutoff >= current_date:
        raise ValueError("El corte debe excluir el día actual y días futuros")
    departments, _, weights = _historical(historical)
    records = [item for item in merge_observations(observations) if "2026-01-01" <= item.date <= end]
    selected_ids = {item['station_id'] for item in station_inventory}
    reporting_station_count = len({item.station_id for item in records if item.precipitation_mm is not None and item.station_id in selected_ids})
    references, records, excluded = _reference_stations(station_reference, station_inventory, records)
    matched_inventory = [item for item in station_inventory if item['station_id'] in references]
    start = min("2026-01-01",end)
    monthly_payload = build_series(records,start,end,departments,station_inventory=matched_inventory)
    monthly = {(item["year"],item["month"]):item for item in monthly_payload["months"]}
    season = current_date.year if current_date.month >= 7 else current_date.year-1
    months = [(season if month >= 7 else season+1,month) for month in MONTHS]
    series = {name:_department_series(name,records,monthly,references,
              [item['station_id'] for item in matched_inventory if normalize_department(item['department']) == name],months,current_date) for name in departments}
    regions, details, coverage = _regional_series(departments,series,weights)
    events = sorted({event for department in historical['series'].values() for event in department})
    historical_series, historical_regions = _matched_history(departments,series,references,events,weights)
    reported_dates = [item.date for item in records if item.precipitation_mm is not None or item.quality=="trace"]
    return {"label":f"{season}/{str(season+1)[-2:]}", "source":monthly_payload["source"],
            "latest_date":max(reported_dates,default=None), "cutoff_date":end, "today":current_date.isoformat(),
            "departments":series, "regions":regions, "region_details":details, "regional_coverage":coverage,
            'historical_series':historical_series, 'historical_regional_indicators':historical_regions,
            "metadata":{"baseline":"Promedio mensual PISCO 1981-2025 en coordenadas de las mismas estaciones; diferencias positivas y negativas promediadas antes de limitar el indicador departamental a cero.",
                        'indicator_calculation': {
                            'rain': 'max(media entre estaciones de lluvia mensual menos referencia mensual de cada estación, 0).',
                            'drought': 'max(media entre estaciones de referencia mensual menos lluvia mensual de cada estación, 0).'},
                        'unmatched_station_ids':excluded,
                        'reference_station_count':len(references),
                        'selected_station_count':len(station_inventory),
                        'reporting_station_count':reporting_station_count,
                        'historical_cohort_policy':'Cada mes con cantidades actuales usa los mismos identificadores para PISCO histórico; sin cantidades actuales, todas las estaciones del inventario con referencia PISCO y coordenadas/departamento coincidentes.',
                        'minimum_projection_days':MIN_PROJECTION_DAYS,
                        "projection_method":"Solo mes calendario actual, estaciones con al menos un día único con cantidad numérica: total observado × días del mes / días numéricos reportados. Ceros cuentan; faltantes y trazas no cuantificadas no cuentan. Sin estaciones elegibles, no se publica proyección mensual.",
                        "closed_month_method":"Solo estaciones con cantidades numéricas para todos los días calendario del mes; suma mensual por estación y promedio departamental. Estaciones parciales o con trazas no cuantificadas se excluyen de la anomalía.",
                        "regional_method":"Promedio ponderado de anomalías departamentales con signo y pesos físicos históricos originales; límite cero después del neteo regional. Sin renormalización. Si falta un departamento, valor regional no disponible.",
                        "trace_policy":monthly_payload["metadata"]["trace_policy"],
                        "coverage_basis":monthly_payload["metadata"]["coverage_basis"],
                        "comparability":"SENAMHI y PISCO comparados en las mismas estaciones; se excluyen estaciones sin referencia o con coordenadas/departamento distintos. PISCO representa una celda de grilla en cada ubicación."}}


def load_monitoring(csv_path, inventory_path, historical_path, source="senamhi", end=None, today=None, station_reference_path=None):
    current_date = date.fromisoformat(today) if isinstance(today,str) else today or datetime.now(ZoneInfo('America/New_York')).date()
    cutoff = end or (current_date-timedelta(days=1)).isoformat()
    inventory = json.loads(Path(inventory_path).read_text(encoding="utf-8"))
    if isinstance(inventory,dict):
        inventory = inventory.get("stations",inventory.get("station_inventory",[]))
    historical = json.loads(Path(historical_path).read_text(encoding="utf-8"))
    reference_path = Path(station_reference_path) if station_reference_path else Path(historical_path).with_name('pisco_referencia_estaciones.json')
    reference = json.loads(reference_path.read_text(encoding='utf-8'))
    result = build_monitoring(load_csv(csv_path,source),inventory,historical,cutoff,reference,today=current_date)
    result["source"] = source
    return result
