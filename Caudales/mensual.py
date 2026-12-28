"""Reproducible observed hourly maxima by PET calendar month; no fabricated coverage."""
from __future__ import annotations
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from .actualizar import ROOT, GRAPH, PET, extract_json, finite, hourly_series, merge_series, write_json


def validate_graph(graph, code):
    if graph.get('codEstacion') != code:
        raise ValueError('Código de estación no coincide')
    if graph.get('unidad') != 'm3/s' or graph.get('variable') != 'CAUDAL':
        raise ValueError('La fuente no es caudal en m3/s')
    if graph.get('dato') is not None and not isinstance(graph.get('dato'), list):
        raise ValueError('Serie horaria ausente')


def aggregate_months(points, threshold, start_month, as_of, source_refs=()):
    """Closed incomplete months are partial observed maxima, never full-month peaks."""
    cutoff = datetime.fromisoformat(as_of).astimezone(PET)
    start = datetime.fromisoformat(start_month + '-01').replace(tzinfo=PET)
    valid = {}
    for row in points:
        stamp = datetime.fromisoformat(row['observed_at']).astimezone(PET)
        value = finite(row.get('flow'))
        if start <= stamp <= cutoff and value is not None and stamp.minute == 0 and stamp.second == 0:
            valid[stamp] = value
    rows = []
    while start <= cutoff:
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        through = min(end, cutoff)
        current = start.year == cutoff.year and start.month == cutoff.month
        expected = max(0, int((through-start).total_seconds()/3600)) + (1 if current else 0)
        selected = {stamp: value for stamp, value in valid.items()
                    if start <= stamp < end and stamp <= cutoff}
        maximum = max(selected.values(), default=None)
        peak = max(selected, key=selected.get).isoformat() if selected else None
        status = 'missing' if maximum is None else 'provisional' if current else 'complete' if len(selected) == expected else 'partial'
        rows.append({'month':start.strftime('%Y-%m'),'max_flow':maximum,
                     'percent':100*maximum/threshold if maximum is not None and threshold else None,
                     'status':status,'metric':'hourly_observed_max','observations':len(selected),
                     'expected_observations':expected,'coverage':len(selected)/expected if expected else 0,
                     'through':max(selected).isoformat() if selected else None,'peak_at':peak,
                     'source_refs':list(source_refs)})
        start = end
    return rows


def query_windows(start, cutoff):
    # PHISIS returns 84 hourly positions. A 72-hour stride overlaps by 12 hours.
    first = start.astimezone(timezone.utc)
    end = cutoff.astimezone(timezone.utc)
    cursor = first + timedelta(hours=72)
    values = []
    while cursor < end:
        values.append(cursor)
        cursor += timedelta(hours=72)
    return [*values, end]


def load_archive(root, station, reference):
    """Preserve the independent instantaneous archive and its identity caveat."""
    root = Path(root)
    path = root/'historia'/f"{station['id']}_maximos_mensuales.csv"
    if not path.exists(): return [], []
    meta_path = root/'fuentes/historicas/tumbes_prado_trujillano.metadata.json'
    metadata = json.loads(meta_path.read_text(encoding='utf-8'))
    source_file = 'fuentes/historicas/tumbes_prado_trujillano.pdf'
    if hashlib.sha256((root/source_file).read_bytes()).hexdigest() != metadata['sha256']:
        raise ValueError('SHA-256 del archivo histórico no coincide')
    rows = []
    seen = set()
    with path.open(encoding='utf-8-sig',newline='') as handle:
        for original in csv.DictReader(handle):
            if original['station_id'] != station['id'] or original['units'] != 'm3/s' or original['metric'] != 'instantaneous_monthly_max':
                raise ValueError('Identidad, métrica o unidad histórica incorrecta')
            month = original['month']
            datetime.strptime(month,'%Y-%m')
            if month in seen: raise ValueError('Mes histórico duplicado')
            seen.add(month)
            flow = finite(original['max_flow']) if original['max_flow'] else None
            if original['max_flow'] and flow is None: raise ValueError('Máximo histórico inválido')
            threshold = reference['red_threshold']
            rows.append({'month':month,'max_flow':flow,'percent':100*flow/threshold if flow is not None and threshold else None,
                         'status':'published' if flow is not None else 'missing','metric':'instantaneous_monthly_max',
                         'observations':None,'expected_observations':None,'coverage':None,'through':None,
                         'source_refs':[source_file],'source_page':int(original['source_page']),
                         'source_url':original['source_url'],'station_code':None,
                         'identity_note':metadata['modern_station_identity']})
    return rows,[{'file':source_file,'url':metadata['source_url'],'retrieved_at':metadata['retrieved_at'],
                  'sha256':metadata['sha256'],'source_page':171,'station_code':None,'kind':'secondary_historical_archive'}]


def get_batch(root, station, stamp, refresh=False):
    import requests
    key = stamp.strftime('%Y%m%dT%H')
    directory = Path(root)/'fuentes'/'mensuales'/station['id']
    raw = directory/(key+'.html')
    metadata = directory/(key+'.json')
    if metadata.exists() and not refresh:
        reference = json.loads(metadata.read_text(encoding='utf-8'))
        raw=(Path(root)/reference['file']).resolve()
        if not raw.is_relative_to(Path(root).resolve()):
            raise ValueError('Fuente histórica fuera de Caudales')
        body = raw.read_bytes()
        if hashlib.sha256(body).hexdigest() != reference['sha256']:
            raise ValueError('SHA-256 histórico no coincide: '+str(raw))
    else:
        params = {'id':station['code'],'fecha_hora':stamp.strftime('%Y-%m-%d %H:00:00'),
                  'variable':'CAUDAL','variable_opcion':'C'}
        url = GRAPH+'?'+urlencode(params)
        response = requests.get(url, timeout=(15,45))
        response.raise_for_status()
        body = response.content
        graph = extract_json(body.decode('utf-8', errors='replace'), 'data')
        validate_graph(graph, station['code'])
        directory.mkdir(parents=True, exist_ok=True)
        digest=hashlib.sha256(body).hexdigest()
        raw=directory/(key+'.'+digest[:16]+'.html')
        if raw.exists() and raw.read_bytes() != body:
            raise ValueError('Colisión de archivo fuente histórico')
        raw.write_bytes(body)
        reference = {'file':raw.relative_to(root).as_posix(),'url':url,'method':'GET',
                     'sha256':hashlib.sha256(body).hexdigest(),
                     'retrieved_at':datetime.now(timezone.utc).isoformat(),'station_code':station['code']}
        write_json(metadata,reference)
    graph = extract_json(body.decode('utf-8', errors='replace'),'data')
    validate_graph(graph,station['code'])
    return hourly_series({**graph,'dato':graph.get('dato') or []},reference['retrieved_at']), reference


def build_monthly(root=ROOT, start_month='2026-01', download=False, as_of=None, keep_cache_on_error=False):
    root = Path(root)
    snapshot = json.loads((root/'datos.json').read_text(encoding='utf-8'))
    cutoff = datetime.fromisoformat(as_of or snapshot['retrieved_at']).astimezone(PET)
    start = datetime.fromisoformat(start_month+'-01').replace(tzinfo=PET)
    stations = []
    all_sources = []
    warnings = []
    for station in snapshot['stations']:
        datasets = [(snapshot['retrieved_at'],list(station.get('series',[])))]
        sources = list(station.get('series_sources',[]))
        windows = query_windows(start, cutoff)
        cached = root/'fuentes'/'mensuales'/station['id']
        batches = []
        for metadata in sorted(cached.glob('*.json')):
            stamp=datetime.strptime(metadata.stem,'%Y%m%dT%H').replace(tzinfo=timezone.utc)
            batches.append(get_batch(root,station,stamp))
        if download and station.get('series') and station.get('aggregation') == 'instantaneous':
            def retrieve(stamp):
                try: return get_batch(root,station,stamp,refresh=stamp == windows[-1])
                except (ValueError, OSError, requests_error()) as exc:
                    if not keep_cache_on_error: raise
                    try:
                        result=get_batch(root,station,stamp)
                    except (ValueError, OSError, requests_error()):
                        result=([],None)
                    return (*result,str(exc))
            with ThreadPoolExecutor(max_workers=4) as pool:
                batches = [*batches,*list(pool.map(retrieve,windows))]
        for batch in batches:
            batch_points, reference = batch[:2]
            if len(batch)>2: warnings.append(station['id']+': consulta histórica no disponible: '+batch[2])
            if reference is not None:
                datasets.append((reference['retrieved_at'],batch_points))
                sources = [*sources,reference]
        points=[]
        for _,batch_points in sorted(datasets,key=lambda item:datetime.fromisoformat(item[0])):
            points=merge_series(points,batch_points)
        sources=list({(source['file'],source['sha256']):source for source in sources}.values())
        reference = {'red_threshold':station.get('red_threshold'),
                     'observed_at':station.get('observed_at'),
                     'source_url':station.get('threshold_source_url'),
                     'description':'Umbral rojo actual de la misma estación; referencia común, sin atribuir vigencia histórica.'}
        rows=aggregate_months(points,reference['red_threshold'],start_month,cutoff.isoformat(),[s['file'] for s in sources])
        archive, archive_sources=load_archive(root,station,reference)
        stations.append({key:station[key] for key in ('id','code','river','name')} | {
            'reference':reference,'monthly_rows':rows,'archive_rows':archive})
        all_sources.extend([*sources,*archive_sources])
        if download:
            print(station['id']+': '+str(sum(r['observations'] for r in rows))+' horas recuperadas',flush=True)
    payload={'schema_version':1,'retrieved_at':max([s['retrieved_at'] for s in all_sources],default=snapshot['retrieved_at']),
             'as_of':cutoff.isoformat(),'start_month':start_month,'source_label':'SENAMHI PHISIS',
             'stations':stations,'sources':all_sources,'warnings':[*warnings,
                 'Máximos de observaciones horarias disponibles, no máximos instantáneos entre lecturas.',
                 'Meses incompletos se identifican como parciales; no se rellenan horas faltantes.']}
    write_json(root/'mensuales.json',payload)
    history=root/'historia'/'maximos_horarios_mensuales.csv'
    history.parent.mkdir(parents=True,exist_ok=True)
    exported=[{'station_id':station['id'],'station_code':station['code'],
               'red_threshold_reference':station['reference']['red_threshold'],
               **{key:row[key] for key in ('month','max_flow','percent','status','metric','observations','expected_observations','coverage','through','peak_at')}}
              for station in stations for row in station['monthly_rows']]
    with history.open('w',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=exported[0].keys())
        writer.writeheader();writer.writerows(exported)
    return payload


def requests_error():
    import requests
    return requests.RequestException


def load_monthly(root=ROOT):
    path=Path(root)/'mensuales.json'
    if not path.exists(): return {'stations':[],'warnings':['Sin historia mensual local.']}
    payload=json.loads(path.read_text(encoding='utf-8'))
    if payload.get('schema_version') != 1: raise ValueError('Esquema mensual desconocido')
    cutoff=datetime.fromisoformat(payload['as_of'])
    identifiers=set()
    if not isinstance(payload.get('stations'),list): raise ValueError('Estaciones mensuales inválidas')
    for station in payload['stations']:
        if station['id'] in identifiers: raise ValueError('Estación mensual duplicada')
        identifiers.add(station['id'])
        threshold=station['reference']['red_threshold']
        if threshold is not None and finite(threshold,positive=True) is None:
            raise ValueError('Umbral de referencia mensual inválido')
        for key in ('monthly_rows','archive_rows'):
            months=set()
            for row in station[key]:
                month=datetime.strptime(row['month'],'%Y-%m')
                if row['month'] in months: raise ValueError('Mes mensual duplicado')
                months.add(row['month'])
                if month.strftime('%Y-%m') != row['month'] or row['month']>cutoff.strftime('%Y-%m'):
                    raise ValueError('Mes mensual inválido o futuro')
                flow=row['max_flow']
                if flow is not None and finite(flow) is None: raise ValueError('Máximo mensual inválido')
                expected=100*flow/threshold if flow is not None and threshold else None
                value=row['percent']
                if (expected is None) != (value is None) or (expected is not None and
                        (finite(value) is None or abs(expected-value)>1e-8)):
                    raise ValueError('Porcentaje mensual inconsistente')
                if row['metric'] != ('hourly_observed_max' if key=='monthly_rows' else 'instantaneous_monthly_max'):
                    raise ValueError('Métrica mensual inconsistente')
                if key=='monthly_rows':
                    count=row['observations'];total=row['expected_observations']
                    if type(count) is not int or type(total) is not int or not 0<=count<=total:
                        raise ValueError('Cobertura mensual inválida')
                    if finite(row['coverage']) is None or abs(row['coverage']-(count/total if total else 0))>1e-8:
                        raise ValueError('Porcentaje de cobertura mensual inconsistente')
                    if row['status'] not in ('complete','partial','provisional','missing'):
                        raise ValueError('Estado mensual inválido')
                    if row['status']=='complete' and count!=total: raise ValueError('Mes completo con faltantes')
                    if (flow is None)!=(count==0): raise ValueError('Máximo sin observaciones')
                    if row['through'] is not None:
                        through=datetime.fromisoformat(row['through'])
                        if through>cutoff or through.astimezone(PET).strftime('%Y-%m')!=row['month']:
                            raise ValueError('Corte mensual fuera del período')
    return payload


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--actualizar',action='store_true',help='Consultar ventanas históricas oficiales que falten')
    parser.add_argument('--desde',default='2026-01')
    parser.add_argument('--keep-cache-on-error',action='store_true')
    args=parser.parse_args()
    build_monthly(start_month=args.desde,download=args.actualizar,keep_cache_on_error=args.keep_cache_on_error)

if __name__=='__main__': main()
