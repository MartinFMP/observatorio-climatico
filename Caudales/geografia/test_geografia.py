import hashlib
import json
import tempfile
import unittest
import shutil
from contextlib import contextmanager
from unittest.mock import Mock, patch
from pathlib import Path
from .construir import load_geography
from . import construir
class GeographyTests(unittest.TestCase):
 def test_rebuild_from_saved_http_responses(self):
  root=Path(__file__).parent
  original=json.loads((root/'datos.json').read_text(encoding='utf8'))
  responses=[]
  for source in original['sources']:
   content=(root/source['file']).read_bytes()
   response=Mock(content=content,url=source['url'],headers={'Content-Type':'image/jpeg' if source['file'].endswith('.jpg') else 'application/json'})
   if not source['file'].endswith('.jpg'):response.json.return_value=json.loads(content)
   responses.append(response)
  with tempfile.TemporaryDirectory() as folder,patch.object(construir,'HERE',Path(folder)),patch('requests.get',side_effect=responses) as request:
   construir.rebuild()
   rebuilt=load_geography(Path(folder)/'datos.json')
   self.assertEqual(rebuilt['rivers'],original['rivers'])
   self.assertEqual(request.call_count,len(construir.RIVERS)+len(construir.CONTINUATIONS)+6)

 @contextmanager
 def cached_copy(self):
  with tempfile.TemporaryDirectory() as folder:
   target=Path(folder)
   original=json.loads((Path(__file__).parent/'datos.json').read_text(encoding='utf8'))
   for source in original['sources']:
    shutil.copyfile(Path(__file__).parent/source['file'],target/source['file'])
   path=target/'datos.json'
   path.write_text(json.dumps(original),encoding='utf8')
   yield path,original

 def test_reject_tampered_source(self):
  with self.cached_copy() as (path,data):
   source=path.parent/data['sources'][0]['file']
   source.write_bytes(source.read_bytes()+b' ')
   with self.assertRaisesRegex(ValueError,'SHA-256'):load_geography(path)

 def test_reject_unsafe_manifest_path(self):
  with self.cached_copy() as (path,data):
   altered={**data,'sources':[{**data['sources'][0],'file':'../outside.json'},*data['sources'][1:]]}
   path.write_text(json.dumps(altered),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'filename'):load_geography(path)

 def test_reject_bad_schema_and_missing_peru(self):
  with self.cached_copy() as (path,data):
   for altered in [{**data,'schema_version':99},{**data,'countries':{'type':'FeatureCollection','features':[]}}]:
    path.write_text(json.dumps(altered),encoding='utf8')
    with self.assertRaises(ValueError):load_geography(path)

 def test_reject_invalid_jpeg_even_with_matching_digest(self):
  with self.cached_copy() as (path,data):
   image=path.parent/'nasa_relieve.jpg'
   image.write_bytes(b'not an image')
   altered={**data,'sources':[{**s,'sha256':hashlib.sha256(image.read_bytes()).hexdigest()} if s['file']=='nasa_relieve.jpg' else s for s in data['sources']]}
   path.write_text(json.dumps(altered),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'JPEG'):load_geography(path)

 def test_reject_invalid_image_bounds(self):
  with self.cached_copy() as (path,data):
   altered={**data,'sources':[{**s,'url':s['url'].replace('-82%2C-19%2C-68%2C1','-82%2C-18%2C-68%2C1')} if s['file']=='nasa_relieve.jpg' else s for s in data['sources']]}
   path.write_text(json.dumps(altered),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'bounds'):load_geography(path)

 def test_official_coastal_rivers(self):
  g=load_geography()
  self.assertEqual(len(g['rivers']['features']),len(construir.RIVERS))
  self.assertEqual({f['properties']['station_id'] for f in g['rivers']['features']},set(construir.RIVERS))
 def test_countries_and_source_integrity(self):
  g=load_geography()
  self.assertIn('Peru',{f['properties']['name'] for f in g['countries']['features']})
  self.assertGreaterEqual(len(g['sources']),2)
  self.assertTrue(all(len(s['sha256'])==64 for s in g['sources']))
 def test_real_lines_and_bounds(self):
  g=load_geography()
  for f in g['rivers']['features']:
   self.assertEqual(f['geometry']['type'],'MultiLineString')
   self.assertGreater(sum(map(len,f['geometry']['coordinates'])),10)
   for line in f['geometry']['coordinates']:
    for lon,lat in line:
     self.assertTrue(-82<lon<-68 and -19<lat<1)

 def test_source_files_match_digests(self):
  g=load_geography()
  for source in g['sources']:
   content=(Path(__file__).parent / source['file']).read_bytes()
   self.assertEqual(hashlib.sha256(content).hexdigest(),source['sha256'])
 def test_background_georeference(self):
  g=load_geography()
  self.assertEqual(g['background']['bounds'],[-82,-19,-68,1])
  self.assertTrue(g['background']['data_url'].startswith('data:image/jpeg;base64,/9j/'))
 def test_reject_missing_river_and_invalid_coordinate(self):
  original=json.loads((Path(__file__).parent/'datos.json').read_text(encoding='utf8'))
  for bad in [{**original,'rivers':{'features':[]}}, {**original,'rivers':{'features':[{**f,'geometry':{'type':'MultiLineString','coordinates':[[[0,0],[0,1]]]}} for f in original['rivers']['features']]}}]:
   with tempfile.TemporaryDirectory() as folder:
    path=Path(folder)/'bad.json'
    path.write_text(json.dumps(bad),encoding='utf8')
    with self.assertRaises(ValueError):load_geography(path)

 def test_coastal_coverage_reaches_central_and_southern_peru(self):
  g=load_geography()
  ids={f['properties']['station_id'] for f in g['rivers']['features']}
  self.assertTrue({'santa','rimac','ica','majes','tambo','sama'} <= ids)
  self.assertTrue(any(point[1] < -17 for f in g['rivers']['features'] for line in f['geometry']['coordinates'] for point in line))

 def test_failed_rebuild_keeps_previous_snapshot_and_sources(self):
  with self.cached_copy() as (path,data):
   before={p.name:p.read_bytes() for p in path.parent.iterdir()}
   with patch.object(construir,'HERE',path.parent),patch('requests.get',side_effect=RuntimeError('offline')):
    with self.assertRaisesRegex(RuntimeError,'offline'):construir.rebuild()
   after={p.name:p.read_bytes() for p in path.parent.iterdir()}
   self.assertEqual(before,after)

 def test_reject_station_geometry_with_different_source_ids(self):
  with self.cached_copy() as (path,data):
   first=data['rivers']['features'][0]
   replacement={**first,'properties':{**first['properties'],'source_ids':[999999]}}
   altered={**data,'rivers':{**data['rivers'],'features':[replacement,*data['rivers']['features'][1:]]}}
   path.write_text(json.dumps(altered),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'source identifiers'):load_geography(path)

 def test_mid_download_failure_keeps_existing_files(self):
  with self.cached_copy() as (path,data):
   before={p.name:p.read_bytes() for p in path.parent.iterdir()}
   source=data['sources'][0]
   response=Mock(content=(path.parent/source['file']).read_bytes(),url=source['url'])
   response.json.return_value=json.loads(response.content)
   with patch.object(construir,'HERE',path.parent),patch('requests.get',side_effect=[response,RuntimeError('interrupted')]):
    with self.assertRaisesRegex(RuntimeError,'interrupted'):construir.rebuild()
   self.assertEqual(before,{p.name:p.read_bytes() for p in path.parent.iterdir()})

 def test_promotion_failure_rolls_back_all_previous_cache_files(self):
  with self.cached_copy() as (path,data):
   before={p.name:p.read_bytes() for p in path.parent.iterdir()}
   responses=[]
   for index,source in enumerate(data['sources']):
    content=(path.parent/source['file']).read_bytes()
    if index == 0:content += b' '
    response=Mock(content=content,url=source['url'],headers={'Content-Type':'image/jpeg' if source['file'].endswith('.jpg') else 'application/json'})
    if not source['file'].endswith('.jpg'):response.json.return_value=json.loads(content)
    responses.append(response)
   real_replace=construir.os.replace
   calls=[]
   def fail_second_promotion(source,target):
    calls.append((source,target))
    if len(calls)==2:raise OSError('promotion interrupted')
    return real_replace(source,target)
   with patch.object(construir,'HERE',path.parent),patch('requests.get',side_effect=responses),patch.object(construir.os,'replace',side_effect=fail_second_promotion):
    with self.assertRaisesRegex(OSError,'promotion interrupted'):construir.rebuild()
   self.assertEqual(before,{p.name:p.read_bytes() for p in path.parent.iterdir()})
   self.assertEqual(load_geography(path)['rivers'],data['rivers'])

 def test_manifest_promotion_failure_removes_new_files_and_restores_snapshot(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder)
   staged=root/'staged'
   target=root/'cache'
   staged.mkdir()
   target.mkdir()
   (target/'datos.json').write_bytes(b'previous snapshot')
   (staged/'new.json').write_bytes(b'new source')
   (staged/'datos.json').write_bytes(b'new snapshot')
   real_replace=construir.os.replace
   def fail_manifest(source,destination):
    if Path(source)==staged/'datos.json':raise PermissionError('manifest locked')
    return real_replace(source,destination)
   with patch.object(construir.os,'replace',side_effect=fail_manifest):
    with self.assertRaisesRegex(PermissionError,'manifest locked'):
     construir._promote_cache(staged,target,['new.json','datos.json'])
   self.assertEqual((target/'datos.json').read_bytes(),b'previous snapshot')
   self.assertFalse((target/'new.json').exists())

 def test_eleven_real_coastal_department_boundaries(self):
  g=load_geography()
  departments=g.get('departments',{})
  self.assertEqual(departments.get('type'),'FeatureCollection')
  self.assertEqual({f['properties']['code'] for f in departments['features']},{'24','20','14','13','02','15','07','11','04','18','23'})
  self.assertEqual(len(departments['features']),11)
  for feature in departments['features']:
   self.assertIn(feature['geometry']['type'],['Polygon','MultiPolygon'])
   self.assertEqual(len(feature['properties']['label_point']),2)
   self.assertGreater(len(str(feature['geometry']['coordinates'])),100)

 def test_reject_missing_departments(self):
  with self.cached_copy() as (path,data):
   altered={**data,'departments':{'type':'FeatureCollection','features':[]}}
   path.write_text(json.dumps(altered),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'department'):load_geography(path)

 def test_reject_invented_department_outline_and_label(self):
  with self.cached_copy() as (path,data):
   first=data['departments']['features'][0]
   for replacement in [
    {**first,'geometry':{'type':'Polygon','coordinates':[[[-81,-4],[-80,-4],[-80,-3],[-81,-4]]]}},
    {**first,'properties':{**first['properties'],'label_point':[0,0]}}]:
    altered={**data,'departments':{**data['departments'],'features':[replacement,*data['departments']['features'][1:]]}}
    path.write_text(json.dumps(altered),encoding='utf8')
    with self.assertRaisesRegex(ValueError,'Department|department'):load_geography(path)

 def test_label_point_accounts_for_holes(self):
  geometry={'type':'Polygon','coordinates':[
   [[-81,-8],[-77,-8],[-77,-4],[-81,-4],[-81,-8]],
   [[-80,-7],[-78,-7],[-78,-5],[-80,-5],[-80,-7]]]}
  lon,lat=construir._label_point(geometry)
  self.assertEqual(lat,-6)
  self.assertFalse(-80 < lon < -78)

 def test_downstream_named_continuations_are_official_separate_paths(self):
  g=load_geography()
  continuations=g.get('continuations',{})
  self.assertEqual(continuations.get('type'),'FeatureCollection')
  self.assertEqual({f['properties']['station_id'] for f in continuations['features']},{'chancay-lambayeque','majes'})
  self.assertEqual({f['properties']['name'] for f in continuations['features']},{'Reque','Camaná'})
  for feature in continuations['features']:
   self.assertEqual(feature['geometry']['type'],'MultiLineString')
   self.assertGreater(len(feature['properties']['source_ids']),0)
   self.assertGreater(sum(len(line) for line in feature['geometry']['coordinates']),10)

 def test_current_nacara_code_has_georeference_without_invented_flow(self):
  g=load_geography()
  station=g.get('station_locations',{}).get('piura',{})
  self.assertEqual(station.get('code'),'47E0415A')
  self.assertAlmostEqual(station['latitude'],-5.112894)
  self.assertAlmostEqual(station['longitude'],-80.17297)
  self.assertNotIn('flow',station)
  self.assertIn('EMODnet',station['source'])

 def test_reject_invented_downstream_connection(self):
  with self.cached_copy() as (path,data):
   first=data['continuations']['features'][0]
   altered_feature={**first,'geometry':{'type':'MultiLineString','coordinates':[[[-80,-6],[-81,-6]]]}}
   altered={**data,'continuations':{**data['continuations'],'features':[altered_feature,*data['continuations']['features'][1:]]}}
   path.write_text(json.dumps(altered),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'geometry differs'):load_geography(path)

 def test_nacara_requires_exact_current_code_and_senamhi_credit(self):
  original=json.loads((Path(__file__).parent/'nacara_erddap_metadata.json').read_text(encoding='utf8'))
  for field,value in [('site_code','4724C610'),('author','Unverified source'),('last_longitude_observation','9.96921E36')]:
   rows=[[*row[:4],value] if row[2]==field and row[1]=='NC_GLOBAL' else row for row in original['table']['rows']]
   altered={**original,'table':{**original['table'],'rows':rows}}
   with self.assertRaises(ValueError):construir._nacara_location(altered)
