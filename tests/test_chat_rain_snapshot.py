import csv
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from Chatbot.rain_snapshot import load_daily_observations


class DailySnapshotTests(unittest.TestCase):
    def make(self, root, rows=None, inventory=None):
        columns=['source','station_id','station_name','department','date','precipitation_mm','quality']
        rows = rows if rows is not None else [
            ['senamhi','a','A','PIURA','2026-12-27','0',None],
            ['senamhi','b','B','PIURA','2026-12-27','23.6',None],
            ['senamhi','c','C','CUSCO','2026-12-26','', 'trace']]
        csv_path=root/'observations.csv'
        with csv_path.open('w',newline='',encoding='utf-8') as handle:
            writer=csv.writer(handle); writer.writerow(columns); writer.writerows(rows)
        inventory=inventory if inventory is not None else [
            {'source':'senamhi','station_id':'a','station_name':'A','department':'PIURA'},
            {'source':'senamhi','station_id':'z','station_name':'Unreported','department':'PIURA'}]
        inventory_path=root/'stations.json'
        inventory_path.write_text(json.dumps(inventory),encoding='utf-8')
        return csv_path,inventory_path

    def load(self, paths, **kwargs):
        return load_daily_observations(*paths, {'PIURA':'1','CUSCO':'5'},as_of=kwargs.get('as_of','2026-12-28'))

    def test_exports_all_observations_and_nonreporting_inventory_readonly(self):
        with tempfile.TemporaryDirectory() as temp:
            paths=self.make(Path(temp)); before=[p.read_bytes() for p in paths]
            data=self.load(paths)
            self.assertEqual(data['columns'],['station_id','date','precipitation_mm','quality'])
            self.assertEqual(set(data['stations']),{'a','b','c','z'})
            self.assertEqual(data['stations']['c']['region'],'5')
            self.assertEqual(data['rows'][1][2],0)
            self.assertEqual(data['rows'][0][2:], [None,'trace'])
            self.assertEqual(data['last_date'],'2026-12-27')
            self.assertEqual(data['unit'],'mm')
            self.assertEqual(before,[p.read_bytes() for p in paths])
            self.assertNotIn(str(temp),json.dumps(data))

    def test_duplicate_null_never_erases_numeric(self):
        with tempfile.TemporaryDirectory() as temp:
            paths=self.make(Path(temp),rows=[['senamhi','a','A','PIURA','2026-12-27','0',None],
                                            ['senamhi','a','A','PIURA','2026-12-27','',None]])
            self.assertEqual(self.load(paths)['rows'],[['a','2026-12-27',0.0,None]])

    def test_current_future_and_empty_observations_rejected(self):
        for stamp in ('2026-12-28','2027-01-01',None):
            with self.subTest(stamp=stamp), tempfile.TemporaryDirectory() as temp:
                rows=[] if stamp is None else [['senamhi','a','A','PIURA',stamp,'1',None]]
                with self.assertRaises(ValueError): self.load(self.make(Path(temp),rows=rows))

    def test_conflicting_inventory_and_source_rejected(self):
        bad=[{'source':'other','station_id':'a','station_name':'A','department':'PIURA'},
             {'source':'senamhi','station_id':'a','station_name':'Different','department':'PIURA'},
             {'source':'senamhi','station_id':'a','station_name':'A','department':'CUSCO'}]
        for station in bad:
            with self.subTest(station=station), tempfile.TemporaryDirectory() as temp:
                with self.assertRaises(ValueError): self.load(self.make(Path(temp),inventory=[station]))
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                self.load(self.make(Path(temp),rows=[['other','a','A','PIURA','2026-12-27','1',None]]))

    def test_invalid_values_and_unknown_departments_rejected(self):
        for value,dept in [('nan','PIURA'),('-1','PIURA'),('1','UNKNOWN')]:
            with self.subTest(value=value,dept=dept), tempfile.TemporaryDirectory() as temp:
                with self.assertRaises(ValueError):
                    self.load(self.make(Path(temp),rows=[['senamhi','a','A',dept,'2026-12-27',value,None]]))

    def test_date_instance_supported(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(self.load(self.make(Path(temp)),as_of=date(2026,12,28))['last_date'],'2026-12-27')

    def test_private_paths_and_markup_are_not_exported_as_names(self):
        for name in ('C:/private/data.csv','<script>','line\nname'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                station={'source':'senamhi','station_id':'a','station_name':name,'department':'PIURA'}
                with self.assertRaises(ValueError): self.load(self.make(Path(temp),inventory=[station]))

    def test_duplicate_or_empty_inventory_and_bad_region_are_rejected(self):
        station={'source':'senamhi','station_id':'a','station_name':'A','department':'PIURA'}
        for inventory in ([], [station,station], [dict(station,station_id=' ')], [dict(station,station_name='')]):
            with self.subTest(inventory=inventory), tempfile.TemporaryDirectory() as temp:
                with self.assertRaises(ValueError): self.load(self.make(Path(temp),inventory=inventory))
        with tempfile.TemporaryDirectory() as temp:
            paths=self.make(Path(temp))
            with self.assertRaises(ValueError): load_daily_observations(*paths,{'PIURA':'9'},as_of='2026-12-28')

    def test_timezone_aware_datetime_and_mapping_inventory_supported(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as temp:
            paths=self.make(Path(temp))
            original=json.loads(paths[1].read_text(encoding='utf-8'))
            paths[1].write_text(json.dumps({'stations':original}),encoding='utf-8')
            self.assertEqual(self.load(paths,as_of=datetime(2026,12,28,6,tzinfo=timezone.utc))['last_date'],'2026-12-27')
            with self.assertRaises(ValueError): self.load(paths,as_of=datetime(2026,12,28))