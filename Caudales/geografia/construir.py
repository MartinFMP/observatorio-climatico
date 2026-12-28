"""Rebuild offline authentic country and river geometry, retaining source bytes."""
import base64
import hashlib
import json
import re
import os
import tempfile
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
ANA = 'https://services1.arcgis.com/RTK5Unh1Z71JKIiR/ArcGIS/rest/services/R%C3%ADos/FeatureServer/2'
COUNTRIES = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_admin_0_countries.geojson'
RIVERS = {
 'tumbes': ('Tumbes', 'Cuenca Tumbes', 'Tumbes'),
 'chira': ('Chira', 'Cuenca Chira', 'Chira'),
 'piura': ('Piura', 'Cuenca Piura', 'Piura'),
 'la-leche': ('La Leche', 'Cuenca Motupe', 'La Leche'),
 'chancay-lambayeque': ('Chancay-Lambayeque', 'Cuenca Chancay-Lambayeque', 'Chancay'),
 'jequetepeque': ('Jequetepeque', 'Cuenca Jequetepeque', 'Jequetepeque'),
 'chicama': ('Chicama', 'Cuenca Chicama', 'Chicama'),
 'santa': ('Santa', 'Cuenca Santa', 'Santa'),
 'huaura': ('Huaura', 'Cuenca Huaura', 'Huaura'),
 'chancay-huaral': ('Chancay-Huaral', 'Cuenca Chancay - Huaral', 'Chancay'),
 'chillon': ('Chillón', 'Cuenca Chillón', 'Chillón'),
 'rimac': ('Rímac', 'Cuenca Rímac', 'Rímac'),
 'lurin': ('Lurín', 'Cuenca Lurín', 'Lurín'),
 'mala': ('Mala', 'Cuenca Mala', 'Mala'),
 'canete': ('Cañete', 'Cuenca Cañete', 'Cañete'),
 'pisco': ('Pisco', 'Cuenca Pisco', 'Pisco'),
 'ica': ('Ica', 'Cuenca Ica', 'Ica'),
 'ocona': ('Ocoña', 'Cuenca Ocoña', 'Ocoña'),
 'majes': ('Majes', 'Cuenca Camaná', 'Majes'),
 'tambo': ('Tambo', 'Cuenca Tambo', 'Tambo'),
 'locumba': ('Locumba', 'Cuenca Locumba', 'Locumba'),
 'sama': ('Sama', 'Cuenca Sama', 'Sama'),
}
BACKGROUND_BOUNDS = [-82, -19, -68, 1]
CONTINUATIONS = {
 'reque': ('chancay-lambayeque','Reque','Cuenca Chancay-Lambayeque','Reque'),
 'camana': ('majes','Camaná','Cuenca Camaná','Camaná'),
}
NACARA_URL = 'https://erddap.colabatlantic.com/erddap/info/RS_PE_Piura_PuenteNacara/index.json'
DEPARTMENTS_URL = 'https://geoservidorperu.minam.gob.pe/arcgis/rest/services/ServicioCFOI/MapServer/15'
DEPARTMENTS = {'24':'Tumbes','20':'Piura','14':'Lambayeque','13':'La Libertad',
               '02':'Áncash','15':'Lima','07':'Callao','11':'Ica',
               '04':'Arequipa','18':'Moquegua','23':'Tacna'}


def _verify_sources(result, root):
    expected = {'natural_earth_50m_original.json', 'ana_indice_original.json',
                'nasa_relieve.jpg', 'nacara_erddap_metadata.json', 'minam_departamentos_metadata.json', 'minam_departamentos_original.json', *('ana_' + key + '_original.json' for key in RIVERS),
                *('ana_continuacion_' + key + '_original.json' for key in CONTINUATIONS)}
    sources = result.get('sources', [])
    if not isinstance(sources, list) or {s.get('file') for s in sources} != expected or len(sources) != len(expected):
        # Check unsafe names first to make that failure actionable.
        if any('/' in str(s.get('file', '')) or '\\' in str(s.get('file', '')) for s in sources):
            raise ValueError('Invalid source filename')
        raise ValueError('Incomplete geography source manifest')
    for source in sources:
        name = source.get('file', '')
        if not isinstance(name, str) or Path(name).name != name or name in ('.', '..') or '/' in name or '\\' in name:
            raise ValueError('Invalid source filename')
        source_path = (root / name).resolve()
        if source_path.parent != root.resolve():
            raise ValueError('Source filename escapes geography folder')
        digest = source.get('sha256', '')
        if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('Invalid source SHA-256')
        if not source_path.is_file() or hashlib.sha256(source_path.read_bytes()).hexdigest() != digest:
            raise ValueError('Geography source SHA-256 mismatch: ' + name)
    image_source = next(s for s in sources if s['file'] == 'nasa_relieve.jpg')
    bounds = parse_qs(urlparse(image_source.get('url', '')).query).get('bbox', [])
    if bounds != [','.join(map(str, BACKGROUND_BOUNDS))]:
        raise ValueError('Invalid NASA image bounds')


def _validate_countries(collection):
    if collection.get('type') != 'FeatureCollection':
        raise ValueError('Invalid country collection')
    features = collection.get('features', [])
    expected = {'Peru', 'Ecuador', 'Colombia', 'Brazil', 'Bolivia', 'Chile'}
    if len(features) != len(expected) or {f.get('properties', {}).get('name') for f in features} != expected:
        raise ValueError('Missing Peru or expected neighboring countries')
    for feature in features:
        geometry = feature.get('geometry', {})
        if feature.get('type') != 'Feature' or geometry.get('type') not in ('Polygon', 'MultiPolygon') or not geometry.get('coordinates'):
            raise ValueError('Invalid country geometry')

def _department_geometry(geometry):
    if geometry.get('type') not in ('Polygon', 'MultiPolygon') or not geometry.get('coordinates'):
        raise ValueError('Invalid department geometry')
    polygons = geometry['coordinates'] if geometry['type'] == 'MultiPolygon' else [geometry['coordinates']]
    if any(not polygon or any(len(ring) < 4 or ring[0] != ring[-1] for ring in polygon) for polygon in polygons):
        raise ValueError('Invalid department ring')
    for polygon in polygons:
        for ring in polygon:
            if any(len(point) != 2 or not (-82 < point[0] < -68 and -19 < point[1] < 1) for point in ring):
                raise ValueError('Department coordinates outside Peru')
    return polygons


def _label_point(geometry):
    # Pick the midpoint of the widest interior scanline interval, accounting for holes.
    polygons = _department_geometry(geometry)
    def area(polygon):
        ring = polygon[0]
        return abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:])))
    polygon = max(polygons, key=area)
    ys = [point[1] for point in polygon[0]]
    y = (min(ys)+max(ys))/2
    crossings = sorted(a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])
                       for ring in polygon for a,b in zip(ring,ring[1:])
                       if (a[1] > y) != (b[1] > y))
    intervals = list(zip(crossings[::2],crossings[1::2]))
    if not intervals:
        raise ValueError('No interior department label point')
    left,right = max(intervals,key=lambda pair:pair[1]-pair[0])
    return [round((left+right)/2,6),round(y,6)]


def _validate_departments(collection, root):
    features = collection.get('features', [])
    if collection.get('type') != 'FeatureCollection' or len(features) != len(DEPARTMENTS) or {f.get('properties',{}).get('code') for f in features} != set(DEPARTMENTS):
        raise ValueError('Missing coastal department boundaries')
    original = json.loads((root/'minam_departamentos_original.json').read_text(encoding='utf8'))
    metadata = json.loads((root/'minam_departamentos_metadata.json').read_text(encoding='utf8'))
    fields = {field.get('name') for field in metadata.get('fields',[])}
    if metadata.get('geometryType') != 'esriGeometryPolygon' or not {'IDDPTO','NOMBDEP'} <= fields:
        raise ValueError('Invalid department source metadata')
    records = {f.get('properties',{}).get('IDDPTO'):f for f in original.get('features',[])}
    for feature in features:
        properties = feature.get('properties',{})
        code = properties.get('code')
        record = records.get(code,{})
        if properties.get('name') != DEPARTMENTS[code] or feature.get('geometry') != record.get('geometry'):
            raise ValueError('Department source mismatch')
        if properties.get('label_point') != _label_point(feature['geometry']):
            raise ValueError('Invalid department label point')


def _validate_continuations(collection, root):
    features = collection.get('features', [])
    if collection.get('type') != 'FeatureCollection' or len(features) != len(CONTINUATIONS) or {f.get('properties',{}).get('continuation_id') for f in features} != set(CONTINUATIONS):
        raise ValueError('Missing official downstream continuations')
    for feature in features:
        properties = feature.get('properties', {})
        key = properties['continuation_id']
        station_id,name,basin,match = CONTINUATIONS[key]
        original = json.loads((root / ('ana_continuacion_' + key + '_original.json')).read_text(encoding='utf8'))
        records = original.get('features', [])
        ids = sorted(row.get('attributes', {}).get('FID') for row in records)
        if properties.get('station_id') != station_id or properties.get('name') != name or not records or sorted(properties.get('source_ids', [])) != ids:
            raise ValueError('Invalid continuation identifiers')
        if any(row.get('attributes', {}).get('NOMBRE_UH') != basin or
               row.get('attributes', {}).get('NOMBRE_CA', '').lower() != ('Río ' + match).lower()
               for row in records):
            raise ValueError('Continuation source basin or name mismatch')
        expected_lines = [[[round(x,6),round(y,6)] for x,y,*_ in line]
                          for record in records for line in record['geometry']['paths']]
        if feature.get('geometry') != {'type':'MultiLineString','coordinates':expected_lines}:
            raise ValueError('Continuation geometry differs from official source')
        for line in expected_lines:
            if len(line) < 2 or any(not (-82 < point[0] < -68 and -19 < point[1] < 1) for point in line):
                raise ValueError('Continuation coordinates outside Peru')


def _nacara_location(metadata):
    attributes = {row[2]:row[4] for row in metadata.get('table',{}).get('rows',[])
                  if len(row) == 5 and row[0] == 'attribute' and row[1] == 'NC_GLOBAL'}
    if attributes.get('site_code') != '47E0415A' or 'senamhi' not in str(attributes.get('author','')).lower():
        raise ValueError('Nacara metadata lacks matching code or SENAMHI authorship')
    latitude = float(attributes.get('last_latitude_observation','nan'))
    longitude = float(attributes.get('last_longitude_observation','nan'))
    if not (-6 < latitude < -4 and -81 < longitude < -79):
        raise ValueError('Invalid Nacara metadata coordinates')
    return {'code':'47E0415A','latitude':latitude,'longitude':longitude,
            'source':'SENAMHI, vía EMODnet/+ATLANTIC',
            'source_url':NACARA_URL.replace('index.json','index.htmlTable'),
            'basis':'Coincidencia exacta del código de estación',
            'metadata_updated_at':attributes.get('date_update')}


def load_geography(path=None):
    path = Path(path or HERE / 'datos.json')
    result = json.loads(path.read_text(encoding='utf8'))
    if result.get('schema_version') != 1:
        raise ValueError('Unsupported geography schema')
    _validate_countries(result.get('countries', {}))
    _verify_sources(result, path.parent)
    _validate_departments(result.get('departments', {}), path.parent)
    _validate_continuations(result.get('continuations', {}), path.parent)
    nacara_metadata = json.loads((path.parent / 'nacara_erddap_metadata.json').read_text(encoding='utf8'))
    if result.get('station_locations') != {'piura':_nacara_location(nacara_metadata)}:
        raise ValueError('Station location differs from exact-code metadata')
    features = result.get('rivers', {}).get('features', [])
    if result.get('rivers', {}).get('type') != 'FeatureCollection' or len(features) != len(RIVERS) or {f.get('properties', {}).get('station_id') for f in features} != set(RIVERS):
        raise ValueError('Missing or invalid river identifiers')
    for feature in features:
        properties = feature.get('properties', {})
        station_id = properties.get('station_id')
        name, basin, match = RIVERS[station_id]
        original = json.loads((path.parent / ('ana_' + station_id + '_original.json')).read_text(encoding='utf8'))
        records = original.get('features', [])
        source_ids = sorted(row.get('attributes', {}).get('FID') for row in records)
        if not records or properties.get('name') != name or sorted(properties.get('source_ids', [])) != source_ids:
            raise ValueError('Invalid river source identifiers: ' + station_id)
        if any(row.get('attributes', {}).get('NOMBRE_UH') != basin or
               row.get('attributes', {}).get('NOMBRE_CA', '').lower() != ('Río ' + match).lower()
               for row in records):
            raise ValueError('River source name or basin mismatch: ' + station_id)
        geometry = feature.get('geometry', {})
        if geometry.get('type') != 'MultiLineString' or not geometry.get('coordinates'):
            raise ValueError('Invalid river geometry')
        for line in geometry['coordinates']:
            if len(line) < 2 or any(len(p) != 2 or not (-82 < p[0] < -68 and -19 < p[1] < 1) for p in line):
                raise ValueError('River coordinates outside Peru')
    image_path = path.parent / 'nasa_relieve.jpg'
    if image_path.exists():
        image_bytes = image_path.read_bytes()
        if not image_bytes.startswith(b'\xff\xd8\xff') or not image_bytes.endswith(b'\xff\xd9'):
            raise ValueError('Invalid NASA JPEG image')
        result = {**result, 'background': {
            'bounds': list(BACKGROUND_BOUNDS),
            'data_url': 'data:image/jpeg;base64,' + base64.b64encode(image_bytes).decode('ascii'),
            'attribution': 'NASA GIBS / Blue Marble',
            'source_url': 'https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/topography-bathymetry-maps/',
        }}
    return result

def _build_staged(destination):
    import requests
    sources = []
    def fetch(name,url,params=None):
        response=requests.get(url,params=params,timeout=60)
        response.raise_for_status()
        raw=response.content
        (destination/name).write_bytes(raw)
        sources.append({'file':name,'url':response.url,'sha256':hashlib.sha256(raw).hexdigest()})
        return response.json()
    countries=fetch('natural_earth_50m_original.json',COUNTRIES)
    station_locations = {'piura':_nacara_location(fetch('nacara_erddap_metadata.json', NACARA_URL))}
    features=[{'type':'Feature','properties':{'name':f['properties']['ADMIN'],'source':'Natural Earth 5.1.2'},'geometry':f['geometry']} for f in countries['features'] if f['properties']['ADMIN'] in {'Peru','Ecuador','Colombia','Brazil','Bolivia','Chile'}]
    fetch('minam_departamentos_metadata.json', DEPARTMENTS_URL, {'f':'json'})
    department_original = fetch('minam_departamentos_original.json', DEPARTMENTS_URL+'/query',
        {'f':'geojson','where':"IDDPTO IN ("+','.join("'"+code+"'" for code in DEPARTMENTS)+")",
         'outFields':'IDDPTO,NOMBDEP','outSR':4326,'returnGeometry':'true','maxAllowableOffset':0.003})
    departments = {'type':'FeatureCollection','features':[
        {'type':'Feature','properties':{'code':feature['properties']['IDDPTO'],
         'name':DEPARTMENTS[feature['properties']['IDDPTO']], 'source':'MINAM - Límite Departamental',
         'source_name':feature['properties']['NOMBDEP'],'label_point':_label_point(feature['geometry'])},
         'geometry':feature['geometry']} for feature in department_original.get('features',[])]}
    attrs=fetch('ana_indice_original.json',ANA+'/query',{'f':'json','where':'1=1','outFields':'FID,NOMBRE_CA,NOMBRE_UH','returnGeometry':'false'})
    rivers=[]
    for station_id,(name,basin,match) in RIVERS.items():
        ids=[f['attributes']['FID'] for f in attrs['features'] if f['attributes']['NOMBRE_UH']==basin and f['attributes']['NOMBRE_CA'].lower() == ('Río ' + match).lower()]
        if not ids: raise ValueError('Missing official river '+station_id)
        geo=fetch('ana_'+station_id+'_original.json',ANA+'/query',{'f':'json','objectIds':','.join(map(str,ids)),'outFields':'FID,NOMBRE_CA,NOMBRE_UH','outSR':4326,'returnGeometry':'true','maxAllowableOffset':0.0003})
        if 'error' in geo:raise ValueError(geo['error'])
        lines=[[[round(x,6),round(y,6)] for x,y,*_ in line] for f in geo['features'] for line in f['geometry']['paths']]
        rivers.append({'type':'Feature','properties':{'station_id':station_id,'name':name,'source':'ANA DCERH 2018','source_ids':ids},'geometry':{'type':'MultiLineString','coordinates':lines}})
    continuations=[]
    for key,(station_id,name,basin,match) in CONTINUATIONS.items():
        ids=[f['attributes']['FID'] for f in attrs['features'] if f['attributes']['NOMBRE_UH']==basin and f['attributes']['NOMBRE_CA'].lower() == ('Río ' + match).lower()]
        if not ids:raise ValueError('Missing official continuation '+key)
        geo=fetch('ana_continuacion_'+key+'_original.json',ANA+'/query',{'f':'json','objectIds':','.join(map(str,ids)),'outFields':'FID,NOMBRE_CA,NOMBRE_UH','outSR':4326,'returnGeometry':'true','maxAllowableOffset':0.0003})
        if 'error' in geo:raise ValueError(geo['error'])
        lines=[[[round(x,6),round(y,6)] for x,y,*_ in line] for f in geo['features'] for line in f['geometry']['paths']]
        continuations.append({'type':'Feature','properties':{'continuation_id':key,'station_id':station_id,'name':name,'source':'ANA DCERH 2018','source_ids':ids},'geometry':{'type':'MultiLineString','coordinates':lines}})
    image_url = 'https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi'
    image_params = {'service':'WMS','request':'GetMap','version':'1.1.1','layers':'BlueMarble_ShadedRelief_Bathymetry','styles':'','format':'image/jpeg','srs':'EPSG:4326','bbox':'-82,-19,-68,1','width':700,'height':1000}
    image = requests.get(image_url, params=image_params, timeout=60)
    image.raise_for_status()
    if not image.headers.get('Content-Type', '').startswith('image/jpeg'):
        raise ValueError('NASA returned a non-image response')
    (destination / 'nasa_relieve.jpg').write_bytes(image.content)
    sources.append({'file':'nasa_relieve.jpg','url':image.url,'sha256':hashlib.sha256(image.content).hexdigest()})
    result={'schema_version':1,'retrieved_at':datetime.now(timezone.utc).isoformat(),'countries':{'type':'FeatureCollection','features':features},'rivers':{'type':'FeatureCollection','features':rivers},'departments':departments,'continuations':{'type':'FeatureCollection','features':continuations},'station_locations':station_locations,'attribution':'R\u00edos: ANA DCERH (2018); l\u00edmites: Natural Earth 5.1.2 (dominio p\u00fablico); relieve: NASA GIBS / Blue Marble.','sources':sources}
    (destination/'datos.json').write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    load_geography(destination / 'datos.json')
    return result

def _promote_cache(staged, destination, names):
    # Keep the complete prior generation until every replacement succeeds.
    backup = staged / 'previous'
    backup.mkdir()
    existed = {name: (destination / name).exists() for name in names}
    for name in names:
        if existed[name]:
            shutil.copy2(destination / name, backup / name)
    promoted = []
    try:
        for name in names:
            os.replace(staged / name, destination / name)
            promoted.append(name)
    except OSError:
        for name in reversed(promoted):
            if existed[name]:
                os.replace(backup / name, destination / name)
            else:
                (destination / name).unlink()
        raise


def rebuild():
    # Stage and validate every source before replacing a valid offline snapshot.
    with tempfile.TemporaryDirectory(prefix='.geography-', dir=HERE) as folder:
        staged = Path(folder)
        result = _build_staged(staged)
        _promote_cache(staged, HERE, [source['file'] for source in result['sources']] + ['datos.json'])
    print('Saved', len(result['rivers']['features']), 'rivers')

if __name__=='__main__':rebuild()
