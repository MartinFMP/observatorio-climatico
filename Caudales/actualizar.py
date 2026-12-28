"""Refresh independently; dashboard builds only read the validated local snapshot."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent
BASE = 'https://www.senamhi.gob.pe'
PORTAL = BASE + '/?p=monitoreo-hidrologico'
DAILY_PAGE = BASE + '/servicios/main.php?p=monitoreo-informacion-diaria'
DAILY = BASE + '/servicios/include/ajax-informacion-diaria.php'
MAP = BASE + '/mapas/mapa-monitoreohidro/mapa-monitoreo.php'
GRAPH = BASE + '/mapas/mapa-monitoreohidro/include/mnt-grafica-new.php'
PUCHACA_REFERENCE = BASE + '/servicios/?ca=58373&ce=106138&p=avisos-detalle-hidrologicos'
PUCHACA_NOTE = 'Puchaca es la estación del río La Leche. SENAMHI publica nivel de agua; no hay caudal disponible en m³/s.'
PET = timezone(timedelta(hours=-5))
STATIONS = (
    {'id':'tumbes','river':'Tumbes','name':'El Tigre','code':'4724A3F6'},
    {'id':'chira','river':'Chira','name':'El Ciruelo','code':'47E9177A'},
    {'id':'piura','river':'Piura','name':'Puente Ñácara','code':'47E0415A'},
    {'id':'la-leche','river':'La Leche','name':'Puchaca','code':'106138'},
    {'id':'chancay-lambayeque','river':'Chancay-Lambayeque','name':'Cirato','code':'4724D566'},
    {'id':'jequetepeque','river':'Jequetepeque','name':'Yonan Gore','code':'4726E508'},
    {'id':'chicama','river':'Chicama','name':'Salinar','code':'211001'},
) + tuple(json.loads((ROOT/'catalogo_costero.json').read_text(encoding='utf-8'))['stations'])


def finite(value, positive=False):
    if isinstance(value,bool): return None
    try: number=float(value)
    except (TypeError,ValueError): return None
    return number if math.isfinite(number) and (number>0 if positive else number>=0) else None


def extract_json(html, variable):
    match=re.search(r'\bvar\s+'+re.escape(variable)+r'\s*=\s*',html)
    if not match: raise ValueError(f'No se encontró {variable} en PHISIS')
    try: return json.JSONDecoder().raw_decode(html[match.end():])[0]
    except json.JSONDecodeError as exc: raise ValueError('JSON PHISIS inválido') from exc


def point_time(milliseconds):
    # PHISIS subtracts five hours before producing its chart's epoch values.
    # Those values encode PET wall-clock as UTC (its CSV even appends "GMT").
    # Restore the local zone; WFS UTC time and the popup's hidden field confirm this.
    return datetime.fromtimestamp(float(milliseconds)/1000,timezone.utc).replace(tzinfo=PET)


def point_values(graph,key):
    return {row[0]:finite(row[1],positive=True) for row in graph.get(key,[])
            if isinstance(row,list) and len(row)==2}


def hourly_series(graph,retrieved_at):
    """Use only co-timed official thresholds; null measurements remain gaps."""
    now=datetime.fromisoformat(retrieved_at.replace('Z','+00:00'))
    thresholds=point_values(graph,'rojo')
    records=[]
    for row in graph.get('dato',[]):
        if not isinstance(row,list) or len(row)!=2: continue
        try: stamp=point_time(row[0])
        except (ValueError,TypeError,OverflowError,OSError): continue
        if stamp>now: continue
        flow=finite(row[1]);threshold=thresholds.get(row[0])
        records.append({'observed_at':stamp.isoformat(),'flow':flow,'red_threshold':threshold,
                        'percent':100*flow/threshold if flow is not None and threshold else None})
    return merge_series([],records)


def merge_series(previous,current):
    """A new publication revises its overlapping hours without dropping older ones."""
    points={row['observed_at']:dict(row) for row in [*previous,*current]}
    return sorted(points.values(),key=lambda row:datetime.fromisoformat(row['observed_at']))


def normalize_station(spec,daily,graph,geo,retrieved_at):
    if daily.get('codEsta') is not None and daily['codEsta']!=spec['code']:
        raise ValueError('Código de estación diaria no coincide')
    if geo.get('codEstacion') is not None and geo['codEstacion']!=spec['code']:
        raise ValueError('Código de estación del mapa no coincide')
    now=datetime.fromisoformat(retrieved_at.replace('Z','+00:00'))
    flow=finite(daily.get('dato')) if daily.get('unidad')=='m3/s' else None
    threshold=finite(daily.get('umbralRojo'),positive=True) if daily.get('unidad')=='m3/s' else None
    observed=now.astimezone(PET).date().isoformat() if flow is not None else None
    aggregation='daily_mean' if flow is not None else 'unavailable'
    precision='day' if flow is not None else None
    yellow=orange=None
    source_url=PUCHACA_REFERENCE if spec['id']=='la-leche' else DAILY_PAGE
    threshold_source_url=DAILY_PAGE
    series=[]
    if graph is not None:
        if graph.get('codEstacion')!=spec['code']: raise ValueError('Código de estación no coincide')
        if graph.get('unidad')!='m3/s' or graph.get('variable')!='CAUDAL':
            raise ValueError('La estación no publica caudal en m3/s')
        series=hourly_series(graph,retrieved_at)
        available=[row for row in series if row['flow'] is not None]
        if available:
            latest=available[-1];stamp=datetime.fromisoformat(latest['observed_at'])
            key=stamp.replace(tzinfo=timezone.utc).timestamp()*1000
            flow=latest['flow'];threshold=latest['red_threshold']
            yellow=point_values(graph,'amarillo').get(key)
            orange=point_values(graph,'naranja').get(key)
            observed=stamp.isoformat();aggregation='instantaneous';precision='hour'
            source_url=GRAPH+'?'+urlencode({'id':spec['code'],'fecha_hora':now.astimezone(timezone.utc).strftime('%Y-%m-%d %H:00:00'),'variable':'CAUDAL','variable_opcion':'C'})
            threshold_source_url=source_url
    percent=100*flow/threshold if flow is not None and threshold else None
    alert=None
    if aggregation=='instantaneous' and flow is not None:
        if threshold and flow>=threshold: alert='Rojo'
        elif orange and flow>=orange: alert='Naranja'
        elif yellow and flow>=yellow: alert='Amarillo'
        elif all(v is not None for v in (threshold,orange,yellow)): alert='Sin aviso por umbral'
    department=daily.get('nomDepa') or spec.get('department') or ('Lambayeque' if spec['id']=='la-leche' else None)
    department=department.strip().upper() if isinstance(department,str) else None
    return {**spec,'department':department,
            'latitude':finite_coordinate(geo.get('latitud'),-90,90),
            'longitude':finite_coordinate(geo.get('longitud'),-180,180),
            'flow':flow,'red_threshold':threshold,'yellow_threshold':yellow,'orange_threshold':orange,
            'percent':percent,'observed_at':observed,'aggregation':aggregation,'time_precision':precision,
            'series':series,'series_aggregation':'hourly',
            'measurement_label':'Último Caudal Horario' if aggregation=='instantaneous' else 'Promedio Diario al Corte' if flow is not None else 'Sin Caudal Disponible',
            'source_url':source_url,'threshold_source_url':threshold_source_url,
            'alert_level':alert,'tendency':{'A':'Ascendente','D':'Descendente','E':'Estable','LA':'Leve Ascenso','LD':'Leve Descenso'}.get(daily.get('tendencia')),
            'tendency_basis':'Media diaria respecto al día anterior' if daily.get('tendencia') else None,
            'status':'available' if flow is not None else 'no_flow',
            'note':PUCHACA_NOTE if spec['id']=='la-leche' and flow is None else None}


def attach_level(station,graph,retrieved_at,source_url):
    """Keep an official water-level measurement separate from discharge."""
    if graph.get('codEstacion')!=station['code']:
        raise ValueError('Codigo de estacion de nivel no coincide')
    if graph.get('variable')!='NIVEL' or graph.get('unidad')!='m':
        raise ValueError('La estacion no publica nivel en metros')
    available=[point for point in hourly_series(graph,retrieved_at) if point['flow'] is not None]
    if not available: return dict(station)
    latest=available[-1]
    level={'value':latest['flow'],'red_threshold':latest['red_threshold'],
           'percent':latest['percent'],'observed_at':latest['observed_at'],
           'unit':'m','source_url':source_url,'aggregation':'instantaneous'}
    return {**station,'level':level,'status':'level_available',
            'note':'SENAMHI publica nivel de agua en metros; este dato no es un caudal en m3/s.'}


def finite_coordinate(value,low,high):
    try: result=float(value)
    except (TypeError,ValueError): return None
    return result if math.isfinite(result) and low<=result<=high else None


def fetch(url,method='GET',data=None):
    import requests
    response=requests.request(method,url,data=data,timeout=(15,45))
    response.raise_for_status()
    return response.content


def write_json(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    temporary.replace(path)


def source_bytes(root,source):
    base=Path(root).resolve();path=(base/source['file']).resolve()
    if not path.is_relative_to(base): raise ValueError('Fuente fuera del directorio Caudales')
    body=path.read_bytes()
    if hashlib.sha256(body).hexdigest()!=source['sha256']: raise ValueError('SHA-256 de fuente no coincide')
    return body


def merge_sources(previous,current):
    return list({(row['file'],row['sha256']):dict(row) for row in [*previous,*current]}.values())


def with_previous_history(station,previous,sources):
    matching=[source for source in sources if station['id']+'_horario.html' in source['file']]
    return {**station,'series':merge_series(previous.get('series',[]),station['series']),
            'series_sources':merge_sources(previous.get('series_sources',[]),matching)}


def rebuild_cached(root=ROOT):
    """Re-extract the full available window without claiming a new source consultation."""
    root=Path(root);payload=load_caudales(root/'datos.json')
    if payload.get('error'): raise ValueError(payload['error'])
    all_sources=payload.get('sources',[])
    bodies=[(source,source_bytes(root,source)) for source in all_sources]
    stations=[]
    for station in payload['stations']:
        series=station.get('series',[]);refs=station.get('series_sources',[])
        for source,body in sorted(bodies,key=lambda pair:pair[0]['retrieved_at']):
            if station['id']+'_horario.html' not in source['file']: continue
            graph=extract_json(body.decode('utf-8',errors='replace'),'data')
            if graph.get('codEstacion')!=station['code']: raise ValueError('Código de estación no coincide')
            if graph.get('unidad')!='m3/s' or graph.get('variable')!='CAUDAL': continue
            series=merge_series(series,hourly_series(graph,source['retrieved_at']))
            refs=merge_sources(refs,[source])
        stations.append({**station,'series':series,'series_aggregation':'hourly','series_sources':refs})
    result={**payload,'schema_version':2,'stations':stations}
    write_json(root/'datos.json',result)
    return result


def refresh(root=ROOT):
    root=Path(root)
    previous=load_caudales(root/'datos.json')
    previous_stations={row['id']:row for row in previous.get('stations',[])}
    for source in previous.get('sources',[]): source_bytes(root,source)
    now=datetime.now(timezone.utc)
    local=now.astimezone(PET)
    query={'fecha':local.date().isoformat(),'hora':local.strftime('%H:00')}
    raw_daily=fetch(DAILY,'POST',query)
    daily=json.loads(raw_daily)
    if daily.get('success') is not True or not daily.get('content'): raise ValueError('PHISIS no devolvió datos diarios')
    raw_map=fetch(MAP)
    locations=extract_json(raw_map.decode('utf-8',errors='replace'),'listaMonitoreo')
    if not isinstance(locations,list) or len(locations)<10: raise ValueError('Catálogo PHISIS incompleto')
    geos={row['codEstacion']:row for row in locations}
    rows={row['codEsta']:row for row in daily['content']}
    sources=[]
    batch=now.strftime('%Y%m%dT%H%M%S%fZ')
    def save_source(name,body,url,params=None):
        relative='fuentes/'+batch+'/'+name
        path=root/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(body)
        record={'file':relative,'url':url,'method':'POST' if params else 'GET','parameters':params,
                'sha256':hashlib.sha256(body).hexdigest(),'retrieved_at':datetime.now(timezone.utc).isoformat()}
        sources.append(record)
    save_source('reporte_diario.json',raw_daily,DAILY,query)
    save_source('mapa_monitoreo.html',raw_map,MAP)
    stations=[];warnings=[]
    for spec in STATIONS:
        graph=None
        if spec['code'] in geos:
            params={'id':spec['code'],'fecha_hora':now.strftime('%Y-%m-%d %H:00:00'),'variable':'CAUDAL','variable_opcion':'C'}
            url=GRAPH+'?'+urlencode(params)
            try:
                raw=fetch(url);graph=extract_json(raw.decode('utf-8',errors='replace'),'data')
                save_source(spec['id']+'_horario.html',raw,url)
            except (ValueError,OSError,RuntimeError) as exc: warnings.append(f"{spec['river']}: {exc}")
            except Exception as exc: warnings.append(f"{spec['river']}: consulta horaria falló ({type(exc).__name__})")
        try: station=normalize_station(spec,rows.get(spec['code'],{}),graph,geos.get(spec['code'],{}),now.isoformat())
        except ValueError as exc:
            warnings.append(f"{spec['river']}: {exc}")
            station=normalize_station(spec,rows.get(spec['code'],{}),None,geos.get(spec['code'],{}),now.isoformat())
        if station['flow'] is None and spec['code'] in geos:
            params={'id':spec['code'],'fecha_hora':now.strftime('%Y-%m-%d %H:00:00'),'variable':'NIVEL','variable_opcion':'N'}
            url=GRAPH+'?'+urlencode(params)
            try:
                raw=fetch(url);level_graph=extract_json(raw.decode('utf-8',errors='replace'),'data')
                station=attach_level(station,level_graph,now.isoformat(),url)
                save_source(spec['id']+'_nivel.html',raw,url)
            except (ValueError,OSError,RuntimeError) as exc: warnings.append(f"{spec['river']}: nivel: {exc}")
            except Exception as exc: warnings.append(f"{spec['river']}: consulta de nivel fallo ({type(exc).__name__})")
        stations.append(station)
    if not any(row['flow'] is not None for row in stations): raise ValueError('No hay caudales válidos; se conserva el snapshot anterior')
    stations=[with_previous_history(row,previous_stations.get(row['id'],{}),sources) for row in stations]
    payload={'schema_version':2,'source_label':'SENAMHI PHISIS','source_url':PORTAL,'retrieved_at':datetime.now(timezone.utc).isoformat(),
             'queried_for':query,'stations':stations,'sources':merge_sources(previous.get('sources',[]),sources),'warnings':warnings,
             'note':'% del Umbral Rojo = caudal observado / umbral rojo oficial de la misma estación x 100. No representa porcentaje de llenado ni garantiza desborde al 100%.'}
    write_json(root/'datos.json',payload)
    return payload


def load_caudales(path=ROOT/'datos.json',as_of=None):
    try:
        payload=json.loads(Path(path).read_text(encoding='utf-8'))
        if not isinstance(payload.get('stations'),list): raise ValueError('Snapshot de caudales inválido')
        for row in payload['stations']:
            if not isinstance(row,dict) or not row.get('id'): raise ValueError('Estación inválida')
            for field in ('flow','red_threshold','percent'):
                if row.get(field) is not None and finite(row[field]) is None: raise ValueError(f'{field} inválido')
            if row.get('percent') is not None:
                if not row.get('red_threshold') or row.get('flow') is None: raise ValueError('Porcentaje sin caudal y umbral')
                expected=100*row['flow']/row['red_threshold']
                if not math.isclose(row['percent'],expected,rel_tol=1e-9): raise ValueError('Porcentaje no coincide con caudal/umbral')
            level=row.get('level')
            if level is not None:
                if not isinstance(level,dict) or level.get('unit')!='m': raise ValueError('Nivel invalido')
                if finite(level.get('value')) is None: raise ValueError('Medicion de nivel invalida')
                threshold=level.get('red_threshold')
                if threshold is not None and finite(threshold,positive=True) is None: raise ValueError('Umbral de nivel invalido')
                expected=100*level['value']/threshold if threshold else None
                if (expected is None)!=(level.get('percent') is None): raise ValueError('Porcentaje de nivel sin respaldo')
                if expected is not None and not math.isclose(level['percent'],expected,rel_tol=1e-9): raise ValueError('Porcentaje de nivel incorrecto')
                stamp=datetime.fromisoformat(level['observed_at'])
                if stamp.tzinfo is None or stamp>datetime.fromisoformat(payload['retrieved_at'].replace('Z','+00:00')): raise ValueError('Fecha de nivel invalida')
            last=None
            for point in row.get('series',[]):
                stamp=datetime.fromisoformat(point['observed_at'])
                if stamp.tzinfo is None or (last is not None and stamp<=last): raise ValueError('Fechas históricas inválidas')
                if stamp>datetime.fromisoformat(payload['retrieved_at'].replace('Z','+00:00')): raise ValueError('Dato histórico futuro')
                last=stamp
                for field in ('flow','red_threshold','percent'):
                    if point.get(field) is not None and finite(point[field],positive=field=='red_threshold') is None:
                        raise ValueError('Dato histórico inválido')
                expected=100*point['flow']/point['red_threshold'] if point.get('flow') is not None and point.get('red_threshold') else None
                if (expected is None)!=(point.get('percent') is None): raise ValueError('Porcentaje histórico sin respaldo')
                if expected is not None and not math.isclose(point['percent'],expected,rel_tol=1e-9): raise ValueError('Porcentaje histórico incorrecto')
        return payload
    except (OSError,ValueError,TypeError,KeyError) as exc:
        return {'source_label':'SENAMHI PHISIS','source_url':PORTAL,'stations':[], 'retrieved_at':None,'error':str(exc)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep-cache-on-error',action='store_true')
    parser.add_argument('--rebuild-cache',action='store_true',help='Recalcular historia desde fuentes guardadas y verificar sus hashes, sin consultar internet')
    args=parser.parse_args()
    try:
        payload=rebuild_cached() if args.rebuild_cache else refresh()
        print(f"Caudales: {len(payload['stations'])} estaciones; consulta {payload['retrieved_at']}")
    except Exception as exc:
        print(f'Caudales: actualización falló: {exc}')
        if not (args.keep_cache_on_error and load_caudales().get('stations')): raise SystemExit(1)
        print('Se conserva la consulta anterior con su fecha original.')


if __name__=='__main__': main()
