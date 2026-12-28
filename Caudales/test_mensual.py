import unittest
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch
from Caudales.mensual import aggregate_months, validate_graph, query_windows, get_batch, build_monthly, load_monthly, load_archive
from Caudales.actualizar import PET

class MonthlyTests(unittest.TestCase):
    def test_missing_and_partial_are_not_complete_maxima(self):
        points=[{'observed_at':'2026-01-01T00:00:00-05:00','flow':100},
                {'observed_at':'2026-01-01T01:00:00-05:00','flow':200},
                {'observed_at':'2026-01-01T02:00:00-05:00','flow':None}]
        rows=aggregate_months(points,1000,'2026-01','2026-02-02T00:00:00-05:00')
        self.assertEqual(rows[0]['max_flow'],200)
        self.assertEqual(rows[0]['percent'],20)
        self.assertEqual(rows[0]['status'],'partial')
        self.assertEqual(rows[0]['observations'],2)
        self.assertEqual(rows[0]['expected_observations'],744)
        self.assertEqual(rows[1]['status'],'missing')
        self.assertIsNone(rows[1]['percent'])

    def test_complete_month_and_current_provisional(self):
        start=datetime(2026,2,1,tzinfo=PET)
        points=[{'observed_at':(start+timedelta(hours=i)).isoformat(),'flow':i} for i in range(673)]
        rows=aggregate_months(points,100,'2026-02','2026-03-01T01:00:00-05:00')
        self.assertEqual(rows[0]['status'],'complete')
        self.assertEqual(rows[0]['percent'],671)
        self.assertEqual(rows[1]['status'],'provisional')
        self.assertEqual(rows[1]['coverage'],.5)

    def test_latest_instantaneous_hour_is_included_without_future_point(self):
        rows=aggregate_months([
            {'observed_at':'2026-10-21T15:00:00-05:00','flow':100},
            {'observed_at':'2026-10-21T16:00:00-05:00','flow':200},
            {'observed_at':'2026-10-21T17:00:00-05:00','flow':999}],
            1000,'2026-10','2026-10-21T16:25:00-05:00')
        self.assertEqual(rows[0]['max_flow'],200)
        self.assertEqual(rows[0]['peak_at'],'2026-10-21T16:00:00-05:00')
        self.assertEqual(rows[0]['observations'],2)
        self.assertEqual(rows[0]['expected_observations'],20*24+17)

    def test_duplicate_hours_and_future_do_not_inflate_coverage(self):
        row={'observed_at':'2026-01-01T00:00:00-05:00','flow':0}
        rows=aggregate_months([row,row,{'observed_at':'2027-01-01T00:00:00-05:00','flow':999}],None,'2026-01','2026-01-01T02:00:00-05:00')
        self.assertEqual(rows[0]['observations'],1)
        self.assertEqual(rows[0]['max_flow'],0)
        self.assertIsNone(rows[0]['percent'])

    def test_wrong_station_and_units_rejected(self):
        graph={'codEstacion':'a','unidad':'m3/s','variable':'CAUDAL','dato':[]}
        validate_graph(graph,'a')
        with self.assertRaises(ValueError): validate_graph(graph,'b')
        with self.assertRaises(ValueError): validate_graph({**graph,'unidad':'m'},'a')

    def test_windows_overlap_and_end_at_cutoff(self):
        start=datetime(2026,1,1,tzinfo=PET)
        cutoff=start+timedelta(hours=200)
        windows=query_windows(start,cutoff)
        self.assertEqual(windows[-1],cutoff)
        self.assertTrue(all((b-a).total_seconds()<=72*3600 for a,b in zip([start,*windows],windows)))

    def test_cache_sha_and_station_checked_without_network(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); stamp=datetime(2026,1,4,tzinfo=PET)
            body=b'var data = {"codEstacion":"a","unidad":"m3/s","variable":"CAUDAL","dato":[]};'
            response=Mock(content=body); response.raise_for_status.return_value=None
            with patch('requests.get',return_value=response) as network:
                points,reference=get_batch(root,{'id':'x','code':'a'},stamp)
                get_batch(root,{'id':'x','code':'a'},stamp)
                self.assertEqual(network.call_count,1)
                self.assertEqual(points,[])
                (root/reference['file']).write_bytes(b'corrupt')
                with self.assertRaises(ValueError): get_batch(root,{'id':'x','code':'a'},stamp)

    def test_refresh_preserves_original_proof_and_failure_keeps_valid_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); stamp=datetime(2026,1,4,tzinfo=PET)
            first=b'var data = {"codEstacion":"a","unidad":"m3/s","variable":"CAUDAL","dato":[]};'
            second=first.replace(b'"dato":[]',b'"dato":null')
            good=Mock(content=first);good.raise_for_status.return_value=None
            revised=Mock(content=second);revised.raise_for_status.return_value=None
            bad=Mock(content=b'error');bad.raise_for_status.return_value=None
            with patch('requests.get',side_effect=[good,revised,bad]):
                _,old=get_batch(root,{'id':'x','code':'a'},stamp)
                _,new=get_batch(root,{'id':'x','code':'a'},stamp,refresh=True)
                self.assertNotEqual(old['file'],new['file'])
                self.assertEqual((root/old['file']).read_bytes(),first)
                with self.assertRaises(ValueError): get_batch(root,{'id':'x','code':'a'},stamp,refresh=True)
                _,cached=get_batch(root,{'id':'x','code':'a'},stamp)
                self.assertEqual(cached,new)

    def test_cached_build_exports_and_retains_zero_and_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            snapshot={'retrieved_at':'2026-01-02T00:00:00-05:00','stations':[
                {'id':'test','code':'a','river':'Test','name':'Test','aggregation':'instantaneous',
                 'series':[{'observed_at':'2026-01-01T00:00:00-05:00','flow':0}],
                 'red_threshold':100,'observed_at':'2026-01-01T00:00:00-05:00'}]}
            (root/'datos.json').write_text(json.dumps(snapshot))
            self.assertEqual(load_monthly(root)['stations'],[])
            payload=build_monthly(root)
            row=load_monthly(root)['stations'][0]['monthly_rows'][0]
            self.assertEqual(row['max_flow'],0)
            self.assertEqual(row['observations'],1)
            self.assertTrue((root/'historia/maximos_horarios_mensuales.csv').exists())
            (root/'mensuales.json').write_text('{"schema_version":99}')
            with self.assertRaises(ValueError): load_monthly(root)

    def test_real_archive_keeps_instantaneous_definition_and_blank_gaps(self):
        root=Path(__file__).resolve().parent
        rows,sources=load_archive(root,{'id':'tumbes'},{'red_threshold':1000})
        self.assertEqual(len(rows),480)
        self.assertEqual(sum(row['max_flow'] is not None for row in rows),470)
        self.assertEqual(rows[0]['metric'],'instantaneous_monthly_max')
        self.assertIsNone(rows[0]['station_code'])
        self.assertEqual(sources[0]['source_page'],171)

    def test_daily_fallback_with_no_current_series_retains_monthly_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);station={'id':'test','code':'a','river':'Test','name':'Test',
                'aggregation':'daily_mean','series':[],'red_threshold':100,
                'observed_at':'2026-02-02T00:00:00-05:00'}
            epoch=datetime(2026,1,1,tzinfo=__import__('datetime').timezone.utc).timestamp()*1000
            graph={'codEstacion':'a','unidad':'m3/s','variable':'CAUDAL','dato':[[epoch,321]]}
            body=('var data = '+json.dumps(graph)+';').encode()
            response=Mock(content=body);response.raise_for_status.return_value=None
            with patch('requests.get',return_value=response):
                _,reference=get_batch(root,station,datetime(2026,1,4,tzinfo=PET))
            snapshot={'retrieved_at':'2026-02-02T00:00:00-05:00','stations':[station]}
            (root/'datos.json').write_text(json.dumps(snapshot))
            with patch('requests.get') as network:
                result=build_monthly(root,download=True)
                network.assert_not_called()
            row=load_monthly(root)['stations'][0]['monthly_rows'][0]
            self.assertEqual(row['max_flow'],321)
            self.assertEqual(row['status'],'partial')
            self.assertIn(reference['file'],row['source_refs'])
            self.assertIn(reference,result['sources'])
            for field,value in [('percent',999),('coverage',1),('through','2026-03-01T00:00:00-05:00')]:
                changed=json.loads(json.dumps(result))
                changed['stations'][0]['monthly_rows'][0][field]=value
                (root/'mensuales.json').write_text(json.dumps(changed))
                with self.assertRaises(ValueError,msg=field): load_monthly(root)

    def test_overlapping_revisions_follow_actual_retrieval_time(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            station={'id':'test','code':'a','river':'Test','name':'Test',
                'aggregation':'daily_mean','series':[{'observed_at':'2026-01-01T00:00:00-05:00','flow':99}],
                'red_threshold':100,'observed_at':'2026-02-02T00:00:00-05:00'}
            epoch=datetime(2026,1,1,tzinfo=__import__('datetime').timezone.utc).timestamp()*1000
            body=('var data = '+json.dumps({'codEstacion':'a','unidad':'m3/s','variable':'CAUDAL',
                'dato':[[epoch,10]]})+';').encode()
            response=Mock(content=body);response.raise_for_status.return_value=None
            with patch('requests.get',return_value=response):
                get_batch(root,station,datetime(2026,1,4,tzinfo=PET))
            pointer=next((root/'fuentes/mensuales/test').glob('*.json'))
            reference=json.loads(pointer.read_text())
            snapshot={'retrieved_at':'2026-02-02T00:00:00-05:00','stations':[station]}
            (root/'datos.json').write_text(json.dumps(snapshot))
            for retrieved,expected in [('2026-02-01T00:00:00-05:00',99),
                                       ('2026-02-03T00:00:00-05:00',10)]:
                pointer.write_text(json.dumps({**reference,'retrieved_at':retrieved}))
                result=build_monthly(root)
                self.assertEqual(result['stations'][0]['monthly_rows'][0]['max_flow'],expected)

if __name__=='__main__': unittest.main()
