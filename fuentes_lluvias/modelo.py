"""Source-neutral daily rainfall observations and transparent monthly coverage.

Monthly totals use observed days only. Missing records never imply dry days.
Coverage uses an optional selected source station inventory, supplemented by
records on or before the end date; absent an inventory it uses observed stations.
"""
from __future__ import annotations

import calendar
import csv
import math
import os
import re
import tempfile
import unicodedata
from dataclasses import asdict, dataclass, fields
from datetime import date as Date, timedelta
from pathlib import Path
from statistics import mean


def normalize_department(value: str) -> str:
    if value is None:
        raise ValueError("department no puede estar vacío")
    text = " ".join(str(value).strip().upper().split())
    text = "".join(char for char in unicodedata.normalize("NFD", text) if not unicodedata.combining(char))
    return "LIMA" if text == "CALLAO" else text


def _date(value: str) -> Date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("La fecha debe usar YYYY-MM-DD")
    return Date.fromisoformat(value)


@dataclass(frozen=True)
class DailyObservation:
    source: str
    station_id: str
    station_name: str
    department: str
    date: str
    precipitation_mm: float | None
    latitude: float | None = None
    longitude: float | None = None
    source_url: str | None = None
    quality: str | None = None
    raw_value: str | None = None

    def __post_init__(self):
        _date(self.date)
        for field in ("source", "station_id", "station_name"):
            raw = getattr(self, field)
            value = str(raw).strip() if raw is not None else ""
            if not value:
                raise ValueError(f"{field} no puede estar vacío")
            object.__setattr__(self, field, value)
        department = normalize_department(self.department)
        if not department:
            raise ValueError("department no puede estar vacío")
        object.__setattr__(self, "department", department)
        for field, lower, upper in (("precipitation_mm", 0., math.inf), ("latitude", -90., 90.), ("longitude", -180., 180.)):
            value = getattr(self, field)
            if value is not None:
                value = float(value)
                if not math.isfinite(value) or not lower <= value <= upper:
                    raise ValueError(f"{field} fuera del rango válido")
                object.__setattr__(self, field, value)
        if self.quality == "trace" and self.precipitation_mm is not None:
            raise ValueError("Una traza no tiene cantidad numérica imputada")


def merge_observations(existing, newer=()) -> list[DailyObservation]:
    """One source per cache. Last finite reading wins; null never erases one."""
    records = [*existing, *newer]
    if any(not isinstance(item, DailyObservation) for item in records):
        raise ValueError("Se requieren observaciones DailyObservation")
    if len({item.source for item in records}) > 1:
        raise ValueError("Las fuentes alternativas deben mantenerse separadas")
    merged, departments = {}, {}
    for item in records:
        if item.station_id in departments and departments[item.station_id] != item.department:
            raise ValueError(f"Departamento contradictorio para estación {item.station_id}")
        departments[item.station_id] = item.department
        key = (item.station_id, item.date)
        prior = merged.get(key)
        if prior is None or item.precipitation_mm is not None or prior.precipitation_mm is None:
            merged[key] = item
    return sorted(merged.values(), key=lambda item: (item.date, item.station_id))


def _header(value: str) -> str:
    normalized = normalize_department(value).lower()
    return re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")


def load_csv(path, source: str) -> list[DailyObservation]:
    """Read the same contract for SENAMHI or a future alternative source."""
    rows = []
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = {_header(value) for value in reader.fieldnames or []}
        if not {"station_id", "department", "date", "precipitation_mm"} <= headers:
            raise ValueError("CSV requiere station_id, department, date y precipitation_mm")
        for number, row in enumerate(reader, 2):
            row = {_header(key): value for key, value in row.items() if key is not None}
            row_source = (row.get("source") or source).strip()
            if row_source != source:
                raise ValueError(f"Fila {number}: fuente distinta a {source}")
            optional = lambda key: float(row[key]) if row.get(key, "").strip() else None
            try:
                rows.append(DailyObservation(row_source, row["station_id"], row.get("station_name") or row["station_id"],
                    row["department"], row["date"], optional("precipitation_mm"), optional("latitude"),
                    optional("longitude"), row.get("source_url") or None,
                    row.get("quality") or None, row.get("raw_value") or None))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"CSV fila {number}: {exc}") from exc
    return merge_observations(rows)


def save_csv(path, observations) -> None:
    """Atomically replace a normalized source cache after validating records."""
    records = merge_observations(observations)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=[field.name for field in fields(DailyObservation)])
            writer.writeheader()
            writer.writerows(asdict(record) for record in records)
        os.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _month_row(records, stations, days: int) -> dict:
    valid = [item for item in records if item.precipitation_mm is not None]
    totals = {}
    for item in valid:
        totals[item.station_id] = totals.get(item.station_id, 0.) + item.precipitation_mm
    expected = len(stations) * days
    count = len(valid)
    trace_days = sum(item.quality == "trace" for item in records)
    reported = count + trace_days
    return {"rain_mm": mean(totals.values()) if totals else None,
            "station_count": len(totals), "eligible_station_count": len(stations), "station_days": count,
            "expected_station_days": expected,
            "coverage_ratio": count / expected if expected else None,
            "trace_days": trace_days, "reported_station_days": reported,
            "reported_coverage_ratio": reported / expected if expected else None,
            "status": "missing" if not reported else "complete" if count == expected else "partial"}


def build_series(observations, start: str, end: str, department_regions: dict, station_inventory=None) -> dict:
    """Build raw rain and station-day coverage; include unreported selected stations."""
    first, last = _date(start), _date(end)
    if first > last:
        raise ValueError("El inicio debe ser anterior o igual al fin")
    configuration = {normalize_department(name): str(region) for name, region in department_regions.items()}
    if len(configuration) != len(department_regions):
        raise ValueError("Departamentos duplicados tras la normalización")
    if not configuration or any(not name or region not in {str(i) for i in range(1, 7)} for name, region in configuration.items()):
        raise ValueError("Departamentos y regiones (1–6) inválidos")
    all_records = merge_observations(observations)
    source = all_records[0].source if all_records else None
    inventory = [item for item in all_records if item.date <= end and item.department in configuration]
    records = [item for item in inventory if start <= item.date <= end]
    known = {item.station_id: item.department for item in all_records if item.date <= end}
    for item in station_inventory if station_inventory is not None else ():
        if not isinstance(item, dict) or not item.get("station_id") or not item.get("department"):
            raise ValueError("Inventario requiere station_id y department")
        station_id = str(item["station_id"]).strip()
        department = normalize_department(item["department"])
        if not station_id or not department:
            raise ValueError("Inventario requiere estación y departamento no vacíos")
        if station_id in known and known[station_id] != department:
            raise ValueError(f"Departamento contradictorio en inventario: {station_id}")
        known[station_id] = department
    stations = {name: {station_id for station_id, department in known.items() if department == name} for name in configuration}
    daily = []
    cursor = first
    by_day = {}
    trace_by_day = {}
    for item in records:
        if item.precipitation_mm is not None:
            by_day.setdefault(item.date, []).append(item)
        elif item.quality == "trace":
            trace_by_day[item.date] = trace_by_day.get(item.date, 0) + 1
    while cursor <= last:
        date = cursor.isoformat()
        counts = {name: sum(item.department == name for item in by_day.get(date, [])) for name in configuration}
        trace_days = trace_by_day.get(date, 0)
        daily.append({"date": date, "station_days": sum(counts.values()), "departments": counts,
                      "trace_days": trace_days, "reported_station_days": sum(counts.values()) + trace_days})
        cursor += timedelta(days=1)
    months, cursor = [], first.replace(day=1)
    while cursor <= last:
        month_end = cursor.replace(day=calendar.monthrange(cursor.year, cursor.month)[1])
        window_start, window_end = max(cursor, first), min(month_end, last)
        subset = [item for item in records if window_start.isoformat() <= item.date <= window_end.isoformat()]
        months.append({"year": cursor.year, "month": cursor.month,
                       "start": window_start.isoformat(), "end": window_end.isoformat(),
                       "departments": {name: {"region": region, **_month_row([item for item in subset if item.department == name], stations[name], (window_end-window_start).days + 1)}
                                       for name, region in configuration.items()}})
        cursor = (month_end + timedelta(days=1)).replace(day=1)
    valid_dates = sorted(by_day)
    return {"schema_version": 1, "units": "mm", "source": source, "start": start, "end": end,
            "department_regions": configuration, "months": months, "daily_coverage": daily,
            "metadata": {"calculation": "Sum of observed daily rain per station, then arithmetic mean of station totals per department. Missing days are never zero.",
                         "coverage_basis": ("Selected source station inventory plus observed stations; nonreporting selected stations remain in the denominator. " if station_inventory is not None else "Station inventory inferred from observations on or before end. ") + "Expected station-days refer only to the requested closed-day window.",
                         "valid_observed_start": valid_dates[0] if valid_dates else None,
                         "valid_observed_end": valid_dates[-1] if valid_dates else None,
                         "trace_policy": "Trace (T) is a reported observation without numeric quantity. No amount or zero is imputed; totals exclude traces and are lower bounds when traces occur; numeric and reported coverage are shown separately.",
                         "source_window_missing_dates": [item["date"] for item in daily if not item["reported_station_days"]],
                         "missing_department_months": [{"department": name, "year": month["year"], "month": month["month"]}
                             for month in months for name, row in month["departments"].items() if row["status"] == "missing"]}}
