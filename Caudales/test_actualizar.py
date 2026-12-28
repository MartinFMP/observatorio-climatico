import json
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from Caudales.actualizar import normalize_station, load_caudales, refresh, extract_json, merge_series, rebuild_cached, STATIONS


class CaudalesTests(unittest.TestCase):
    def test_puchaca_has_verifiable_station_link_and_no_invented_discharge(self):
        spec=next(row for row in STATIONS if row['id']=='la-leche')
        row=normalize_station(spec,{},None,{'codEstacion':'106138','nomEstacion':'PUCHACA','latitud':-6.37353,'longitud':-79.46673},'2026-10-22T20:00:00Z')
        self.assertIn('ce=106138',row['source_url'])
        self.assertIn('avisos-detalle-hidrologicos',row['source_url'])
        self.assertIn('Puchaca',row['note'])
        self.assertIn('nivel de agua',row['note'])
        self.assertIsNone(row['flow'])
        self.assertIsNone(row['percent'])

    def test_live_level_is_separate_from_discharge_and_has_current_time(self):
        from Caudales.actualizar import attach_level
        spec=next(row for row in STATIONS if row['id']=='la-leche')
        row=normalize_station(spec,{},None,{},'2026-10-25T21:00:00Z')
        graph={'codEstacion':'106138','variable':'NIVEL','unidad':'m',
               'dato':[[1792922400000,2.5]],'rojo':[[1792922400000,3.7]]}
        result=attach_level(row,graph,'2026-10-25T21:00:00Z','https://www.senamhi.gob.pe/current')
        self.assertIsNone(result['flow'])
        self.assertIsNone(result['percent'])
        self.assertEqual(result['level']['value'],2.5)
        self.assertEqual(result['level']['observed_at'],'2026-10-25T10:00:00-05:00')
        self.assertAlmostEqual(result['level']['percent'],100*2.5/3.7)
        self.assertNotIn('level',row)
        for wrong in ({**graph,'codEstacion':'other'}, {**graph,'unidad':'m3/s'}, {**graph,'variable':'CAUDAL'}):
            with self.assertRaises(ValueError): attach_level(row,wrong,'2026-10-25T21:00:00Z','https://example.com')

    def test_puchaca_discharge_when_published_is_not_hardcoded_unavailable(self):
        spec=next(row for row in STATIONS if row['id']=='la-leche')
        graph={'codEstacion':'106138','variable':'CAUDAL','unidad':'m3/s',
               'dato':[[1792922400000,20]],'rojo':[[1792922400000,100]]}
        row=normalize_station(spec,{},graph,{},'2026-10-25T21:00:00Z')
        self.assertEqual(row['flow'],20)
        self.assertIsNone(row['note'])

    def test_mismatched_map_station_cannot_supply_coordinates(self):
        spec,daily,_=self.fixture()
        with self.assertRaisesRegex(ValueError,'Código'):
            normalize_station(spec,daily,None,{'codEstacion':'other','latitud':-4,'longitud':-80},'2026-10-22T20:00:00Z')

    def test_coastal_catalog_preserves_existing_ids_and_has_verified_unique_stations(self):
        self.assertEqual([r['id'] for r in STATIONS[:7]], ['tumbes','chira','piura','la-leche','chancay-lambayeque','jequetepeque','chicama'])
        self.assertEqual(len(STATIONS),22)
        self.assertEqual(len({r['id'] for r in STATIONS}),len(STATIONS))
        self.assertEqual(len({r['code'] for r in STATIONS}),len(STATIONS))
        for row in STATIONS[7:]:
            self.assertTrue(row['overflow_source_url'].startswith('https://'))
            self.assertEqual(row['overflow_history_status'],'documented')
            self.assertTrue(row['department'])

    def test_coastal_station_department_fallback_and_daily_code_validation(self):
        spec={'id':'santa','river':'Santa','name':'Condorcerro','code':'211408','department':'ÁNCASH'}
        result=normalize_station(spec,{},None,{},'2026-10-22T20:00:00Z')
        self.assertEqual(result['department'],'ÁNCASH')
        with self.assertRaisesRegex(ValueError,'Código'):
            normalize_station(spec,{'codEsta':'999','unidad':'m3/s','dato':5},None,{},'2026-10-22T20:00:00Z')

    def fixture(self):
        return ({'id':'tumbes','river':'Tumbes','name':'El Tigre','code':'4724A3F6'},
                {'unidad':'m3/s','dato':10,'umbralRojo':100,'nomDepa':'TUMBES'},
                {'codEstacion':'4724A3F6','unidad':'m3/s','variable':'CAUDAL',
                 'dato':[[1792591200000,125],[1792594800000,150]],
                 'rojo':[[1792591200000,100],[1792594800000,100]],
                 'amarillo':[[1792594800000,60]],'naranja':[[1792594800000,80]]})

    def test_latest_point_and_percent_not_daily_mean(self):
        spec,daily,graph=self.fixture()
        row=normalize_station(spec,daily,graph,{'latitud':-3.7,'longitud':-80.4},'2026-10-21T21:00:00+00:00')
        self.assertEqual(row['flow'],150)
        self.assertEqual(row['percent'],150)
        self.assertEqual(row['observed_at'],'2026-10-21T15:00:00-05:00')
        self.assertEqual(row['aggregation'],'instantaneous')
        self.assertEqual(row['alert_level'],'Rojo')

    def test_history_matches_threshold_at_same_time_and_preserves_gaps(self):
        spec,daily,graph=self.fixture()
        graph={**graph,'dato':[[1792594800000,150],[1792591200000,0],
                             [1792598400000,-999],[1792602000000,30],
                             ['invalid',20],[1892594800000,90]],
               'rojo':[[1792591200000,100],[1792594800000,200],
                       [1792598400000,100]]}
        series=normalize_station(spec,daily,graph,{},'2026-10-21T22:00:00Z')['series']
        self.assertEqual(len(series),4)
        self.assertEqual([p['percent'] for p in series],[0,75,None,None])
        self.assertIsNone(series[2]['flow'])
        self.assertEqual(series[3]['flow'],30)
        self.assertIsNone(series[3]['red_threshold'])
        self.assertEqual([p['observed_at'][11:16] for p in series],['14:00','15:00','16:00','17:00'])

    def test_history_does_not_mix_daily_fallback(self):
        spec,daily,_=self.fixture()
        row=normalize_station(spec,daily,None,{},'2026-10-21T21:00:00Z')
        self.assertEqual(row['series'],[])

    def test_history_merge_keeps_old_points_and_accepts_revisions(self):
        a={'observed_at':'2026-10-20T10:00:00-05:00','flow':10,'red_threshold':100,'percent':10}
        b={**a,'observed_at':'2026-10-20T11:00:00-05:00'}
        revision={**b,'flow':20,'percent':20}
        old=[a,b];fresh=[revision,revision]
        merged=merge_series(old,fresh)
        self.assertEqual(merged,[a,revision])
        self.assertEqual(old,[a,b])

    def test_offline_rebuild_verifies_source_and_keeps_consultation(self):
        spec,daily,graph=self.fixture()
        stamp='2026-10-21T21:00:00+00:00'
        body=('var data = '+json.dumps(graph)).encode()
        source={'file':'fuentes/tumbes_horario.html','sha256':hashlib.sha256(body).hexdigest(),'retrieved_at':stamp}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'fuentes').mkdir();(root/source['file']).write_bytes(body)
            payload={'retrieved_at':stamp,'sources':[source],
                     'stations':[normalize_station(spec,daily,None,{},stamp)]}
            (root/'datos.json').write_text(json.dumps(payload))
            rebuilt=rebuild_cached(root)
            self.assertEqual(rebuilt['retrieved_at'],stamp)
            self.assertEqual(len(rebuilt['stations'][0]['series']),2)
            self.assertEqual(rebuilt['stations'][0]['series_sources'],[source])
            self.assertNotIn('error',load_caudales(root/'datos.json'))
            (root/source['file']).write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'SHA-256'): rebuild_cached(root)

    def test_invalid_history_ratio_future_and_order_are_rejected(self):
        spec,daily,graph=self.fixture()
        row=normalize_station(spec,daily,graph,{},'2026-10-21T21:00:00Z')
        first=row['series'][0]
        bad_series=[[{**first,'percent':999}],
                    [{**first,'observed_at':'2026-10-22T12:00:00-05:00'}],
                    [first,first],[{**first,'red_threshold':0}]]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'datos.json'
            for series in bad_series:
                path.write_text(json.dumps({'retrieved_at':'2026-10-21T21:00:00Z','stations':[{**row,'series':series}]}))
                self.assertIn('error',load_caudales(path))

    def test_departments_have_one_canonical_spelling(self):
        spec,daily,_=self.fixture()
        row=normalize_station(spec,{**daily,'nomDepa':'  Lambayeque '},None,{},'2026-10-21T21:00:00Z')
        missing=normalize_station({**spec,'id':'la-leche'},{},None,{},'2026-10-21T21:00:00Z')
        self.assertEqual(row['department'],'LAMBAYEQUE')
        self.assertEqual(missing['department'],row['department'])

    def test_missing_threshold_and_no_wrong_units(self):
        spec,daily,graph=self.fixture()
        row=normalize_station(spec,{**daily,'umbralRojo':-999},{**graph,'rojo':[]},{},'2026-10-21T21:00:00Z')
        self.assertIsNone(row['percent'])
        with self.assertRaises(ValueError):
            normalize_station(spec,daily,{**graph,'unidad':'m','variable':'NIVEL'},{},'2026-10-21T21:00:00Z')

    def test_missing_and_future_points_not_used(self):
        spec,daily,graph=self.fixture()
        graph={**graph,'dato':[[1792594800000,-999],[1892594800000,90]]}
        row=normalize_station(spec,{**daily,'dato':-999},graph,{},'2026-10-21T21:00:00Z')
        self.assertIsNone(row['flow'])
        self.assertIsNone(row['observed_at'])

    def test_daily_fallback_is_not_instantaneous(self):
        spec,daily,_=self.fixture()
        row=normalize_station(spec,daily,None,{},'2026-10-21T21:00:00Z')
        self.assertEqual(row['aggregation'],'daily_mean')
        self.assertEqual(row['time_precision'],'day')
        self.assertEqual(row['observed_at'],'2026-10-21')

    def test_extract_json_without_evaluation(self):
        self.assertEqual(extract_json('var data = {"x":[1,2]}\n next()', 'data'),{'x':[1,2]})
        with self.assertRaises(ValueError): extract_json('var data = alert(1)', 'data')

    def test_bad_cache_returns_explicit_error(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'datos.json';p.write_text('{bad')
            self.assertIn('error',load_caudales(p))

    def test_refresh_failure_preserves_valid_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);p=root/'datos.json'
            p.write_text('{"stations":[{"id":"kept"}]}')
            with patch('Caudales.actualizar.fetch',side_effect=RuntimeError('offline')):
                with self.assertRaises(RuntimeError): refresh(root)
            self.assertEqual(json.loads(p.read_text())['stations'][0]['id'],'kept')

    def test_refresh_writes_valid_data_and_hashed_immutable_sources(self):
        spec,daily,graph=self.fixture()
        geo={'codEstacion':spec['code'],'latitud':-3.7,'longitud':-80.4}
        def response(url,method='GET',data=None):
            if method=='POST': return json.dumps({'success':True,'content':[{'codEsta':spec['code'],**daily}]}).encode()
            if 'mapa-monitoreo.php' in url:
                return ('var listaMonitoreo = '+json.dumps([geo]*10)).encode()
            return ('var data = '+json.dumps(graph)).encode()
        with tempfile.TemporaryDirectory() as folder:
            with patch('Caudales.actualizar.fetch',side_effect=response):
                result=refresh(Path(folder))
            self.assertEqual(len(result['stations']),len(STATIONS))
            self.assertEqual(result['stations'][0]['flow'],150)
            self.assertTrue(result['sources'])
            for source in result['sources']:
                self.assertTrue((Path(folder)/source['file']).is_file())
                self.assertEqual(len(source['sha256']),64)
            self.assertEqual(load_caudales(Path(folder)/'datos.json')['stations'][0]['flow'],150)

    def test_refresh_reads_level_fallback_and_preserves_its_hashed_source(self):
        spec,daily,graph=self.fixture()
        puchaca=next(row for row in STATIONS if row['id']=='la-leche')
        geos=[{'codEstacion':spec['code']},{'codEstacion':puchaca['code']}]*5
        level={'codEstacion':puchaca['code'],'variable':'NIVEL','unidad':'m',
               'dato':[[1792922400000,2.5]],'rojo':[[1792922400000,3.7]]}
        def response(url,method='GET',data=None):
            if method=='POST': return json.dumps({'success':True,'content':[{'codEsta':spec['code'],**daily}]}).encode()
            if 'mapa-monitoreo.php' in url: return ('var listaMonitoreo = '+json.dumps(geos)).encode()
            if 'id=106138' in url:
                payload=level if 'variable=NIVEL' in url else {**level,'variable':'CAUDAL','unidad':'m3/s','dato':[]}
                return ('var data = '+json.dumps(payload)).encode()
            return ('var data = '+json.dumps(graph)).encode()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch('Caudales.actualizar.fetch',side_effect=response): result=refresh(root)
            station=next(row for row in result['stations'] if row['id']=='la-leche')
            self.assertIsNone(station['flow'])
            self.assertEqual(station['level']['value'],2.5)
            sources=[source for source in result['sources'] if 'la-leche_nivel.html' in source['file']]
            self.assertEqual(len(sources),1)
            self.assertEqual(sources[0]['sha256'],hashlib.sha256((root/sources[0]['file']).read_bytes()).hexdigest())
            self.assertNotIn('error',load_caudales(root/'datos.json'))
            broken={**result,'stations':[{**station,'level':{**station['level'],'percent':99}}]}
            (root/'datos.json').write_text(json.dumps(broken))
            self.assertIn('error',load_caudales(root/'datos.json'))

    def test_refresh_keeps_past_history_and_source_files(self):
        spec,daily,graph=self.fixture()
        geo={'codEstacion':spec['code'],'latitud':-3.7,'longitud':-80.4}
        def response(url,method='GET',data=None):
            if method=='POST': return json.dumps({'success':True,'content':[{'codEsta':spec['code'],**daily}]}).encode()
            if 'mapa-monitoreo.php' in url: return ('var listaMonitoreo = '+json.dumps([geo]*10)).encode()
            return ('var data = '+json.dumps(graph)).encode()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch('Caudales.actualizar.fetch',side_effect=response):
                initial=refresh(root)
                point={'observed_at':'2026-10-01T12:00:00-05:00','flow':10,'red_threshold':100,'percent':10}
                initial['stations'][0]['series']=[point,*initial['stations'][0]['series']]
                (root/'datos.json').write_text(json.dumps(initial))
                result=refresh(root)
            self.assertEqual(result['stations'][0]['series'][0],point)
            self.assertEqual(len(result['stations'][0]['series_sources']),2)
            self.assertGreater(len(result['sources']),len(initial['sources']))
            for source in initial['sources']:
                self.assertIn(source,result['sources'])
                self.assertEqual(hashlib.sha256((root/source['file']).read_bytes()).hexdigest(),source['sha256'])

    def test_invalid_snapshot_ratio_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'datos.json'
            p.write_text(json.dumps({'stations':[{'id':'bad','flow':10,'red_threshold':100,'percent':99}]}))
            self.assertIn('error',load_caudales(p))

    def test_graph_failure_falls_back_with_daily_label(self):
        spec,daily,graph=self.fixture()
        geo={'codEstacion':spec['code'],'latitud':-3.7,'longitud':-80.4}
        def response(url,method='GET',data=None):
            if method=='POST': return json.dumps({'success':True,'content':[{'codEsta':spec['code'],**daily}]}).encode()
            if 'mapa-monitoreo.php' in url: return ('var listaMonitoreo = '+json.dumps([geo]*10)).encode()
            raise OSError('sin conexión')
        with tempfile.TemporaryDirectory() as folder:
            with patch('Caudales.actualizar.fetch',side_effect=response):
                result=refresh(Path(folder))
            self.assertEqual(result['stations'][0]['aggregation'],'daily_mean')
            self.assertTrue(result['warnings'])

    def test_no_valid_station_does_not_replace_snapshot(self):
        def response(url,method='GET',data=None):
            if method=='POST': return b'{"success":true,"content":[{"codEsta":"X"}]}'
            return ('var listaMonitoreo = '+json.dumps([{'codEstacion':'X'}]*10)).encode()
        with tempfile.TemporaryDirectory() as folder:
            with patch('Caudales.actualizar.fetch',side_effect=response):
                with self.assertRaises(ValueError): refresh(Path(folder))
            self.assertFalse((Path(folder)/'datos.json').exists())


if __name__=='__main__': unittest.main()
