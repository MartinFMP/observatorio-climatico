import argparse
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from fuentes_lluvias.cliente import JsonClient, write_json
from fuentes_lluvias.modelo import DailyObservation
import scraping_lluvias_senamhi as scraper


class ScraperTests(unittest.TestCase):
    def arguments(self, **updates):
        return argparse.Namespace(desde='2026-01-01', hasta='2026-01-31', fuente='csv',
            nombre_fuente='prueba', archivo=None, departamentos=None, estaciones=None,
            workers=1, espera=.15, refrescar=False, incluir_diferidas=False, **updates)

    def configuration(self, directory):
        write_json(directory / 'configuracion.json', {'department_regions': {'CAJAMARCA': '4'}})

    def test_alternative_csv_uses_same_series_contract(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.configuration(directory)
            csv = directory / 'externa.csv'
            csv.write_text('station_id,department,date,precipitation_mm\na,CAJAMARCA,2026-01-01,0\na,CAJAMARCA,2026-01-02,5\n', encoding='utf-8')
            args = self.arguments(); args.archivo = csv
            with patch.object(scraper, 'DATA_DIRECTORY', directory):
                output = scraper.run(args)
                payload = json.loads(output.read_text(encoding='utf-8'))
            january = payload['months'][0]['departments']['CAJAMARCA']
            self.assertEqual(payload['source'], 'prueba')
            self.assertEqual(january['rain_mm'], 5)
            self.assertEqual(january['station_days'], 2)
            self.assertEqual(january['status'], 'partial')

    def test_empty_update_preserves_valid_export(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.configuration(directory)
            csv = directory / 'empty.csv'
            csv.write_text('station_id,department,date,precipitation_mm\n', encoding='utf-8')
            target = directory / 'prueba' / 'series_lluvias_actuales.json'
            write_json(target, {'previous': True})
            args = self.arguments(); args.archivo = csv
            with patch.object(scraper, 'DATA_DIRECTORY', directory):
                with self.assertRaisesRegex(ValueError, 'No hay observaciones'):
                    scraper.run(args)
            self.assertEqual(json.loads(target.read_text()), {'previous': True})

    def test_csv_unknown_department_is_not_silently_dropped(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder); self.configuration(directory)
            csv = directory / 'unknown.csv'
            csv.write_text('station_id,department,date,precipitation_mm\na,DESCONOCIDO,2026-01-01,10\n')
            args = self.arguments(); args.archivo = csv
            with patch.object(scraper, 'DATA_DIRECTORY', directory):
                with self.assertRaisesRegex(ValueError, 'en el CSV'):
                    scraper.run(args)

    def test_closed_month_cache_is_reused_without_network(self):
        with tempfile.TemporaryDirectory() as folder:
            client = JsonClient(folder, '202610')
            url = 'https://servicios.senamhi.gob.pe/api/station/stations/106057/readings?period=202601'
            import hashlib
            cache = Path(folder) / (hashlib.sha256(url.encode()).hexdigest() + '.json')
            write_json(cache, {'status': True, 'data': {'readings': []}})
            with patch('fuentes_lluvias.cliente.urlopen') as network:
                self.assertTrue(client.get_json(url)['status'])
                network.assert_not_called()

    def test_recent_closed_month_is_requeried_for_delayed_reports(self):
        import hashlib
        from io import BytesIO
        with tempfile.TemporaryDirectory() as folder:
            url = 'https://servicios.senamhi.gob.pe/api/station/stations/106057/readings?period=202609'
            path = Path(folder) / (hashlib.sha256(url.encode()).hexdigest() + '.json')
            write_json(path, {'status': True, 'data': 'old'})
            client = JsonClient(folder, '202610', refresh_periods={'202609'})
            with patch('fuentes_lluvias.cliente.urlopen', return_value=BytesIO(b'{"status":true,"data":"new"}')) as network:
                self.assertEqual(client.get_json(url)['data'], 'new')
                network.assert_called_once()
            self.assertEqual(json.loads(path.read_text())['data'], 'new')

    def test_rejects_unsafe_source_names_and_current_day(self):
        args = self.arguments()
        args.hasta = scraper.datetime.now(scraper.ZoneInfo('America/New_York')).date().isoformat()
        with self.assertRaisesRegex(ValueError, 'día corriente'):
            scraper.run(args)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder); self.configuration(directory)
            args = self.arguments(); args.nombre_fuente = '../otro'
            with patch.object(scraper, 'DATA_DIRECTORY', directory):
                with self.assertRaisesRegex(ValueError, 'nombre-fuente'):
                    scraper.run(args)
                args.nombre_fuente = 'SENAMHI'
                with self.assertRaisesRegex(ValueError, 'separadas las fuentes'):
                    scraper.run(args)

    def test_month_enumeration_crosses_year(self):
        self.assertEqual(list(scraper.periods_between('2026-12-10', '2027-02-02')), ['202612','202701','202702'])

    def test_offline_mode_never_connects_even_for_current_month(self):
        with tempfile.TemporaryDirectory() as folder:
            client = JsonClient(folder, '202610', offline=True)
            with patch('fuentes_lluvias.cliente.urlopen') as fetch:
                with self.assertRaises(FileNotFoundError):
                    client.get_json('https://servicios.senamhi.gob.pe/api/station/stations?typeId=M')
                fetch.assert_not_called()

    def test_senamhi_failures_are_reported_and_previous_values_retained(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder); self.configuration(directory)
            from fuentes_lluvias.modelo import save_csv
            old = DailyObservation('senamhi', 'bad', 'bad', 'CAJAMARCA', '2026-01-01', 4)
            save_csv(directory / 'senamhi/observaciones_diarias.csv', [old])
            stations = [{'station_id': code, 'station_name': code, 'department': 'CAJAMARCA'} for code in ['good','bad']]
            def fetch(station, period, start, end):
                if station['station_id'] == 'bad':
                    raise OSError('unavailable')
                return [DailyObservation('senamhi', 'good', 'good', 'CAJAMARCA', '2026-01-01', 0)]
            args = self.arguments(); args.fuente = 'senamhi'; args.departamentos = 'Cajamarca'; args.estaciones = 'good,bad'
            with patch.object(scraper, 'DATA_DIRECTORY', directory), patch.object(scraper, 'SenamhiSource') as source:
                source.return_value.get_stations.return_value = stations
                source.return_value.fetch_month.side_effect = fetch
                payload = json.loads(scraper.run(args).read_text(encoding='utf-8'))
            self.assertEqual(payload['metadata']['request_failure_count'], 1)
            january = payload['months'][0]['departments']['CAJAMARCA']
            self.assertEqual(january['rain_mm'], 2)
            self.assertEqual(january['eligible_station_count'], 2)

    def test_transport_retries_and_does_not_cache_invalid_responses(self):
        url = 'https://servicios.senamhi.gob.pe/api/station/stations/106057/readings?period=202610'
        with tempfile.TemporaryDirectory() as folder:
            client = JsonClient(folder, '202610', delay=0, retries=1)
            response = BytesIO(json.dumps({'status': True, 'data': {}}).encode())
            with patch('fuentes_lluvias.cliente.urlopen', side_effect=[URLError('offline'), response]) as fetch, patch('fuentes_lluvias.cliente.time.sleep'):
                self.assertTrue(client.get_json(url)['status'])
                self.assertEqual(fetch.call_count, 2)
            cache = next(Path(folder).glob('*.json')); previous = cache.read_bytes()
            with patch('fuentes_lluvias.cliente.urlopen', return_value=BytesIO(b'{"status":false}')), patch('fuentes_lluvias.cliente.time.sleep'):
                with self.assertRaisesRegex(ValueError, 'inválida'):
                    client.get_json(url)
            self.assertEqual(cache.read_bytes(), previous)
            with self.assertRaisesRegex(ValueError, 'HTTPS oficial'):
                client.get_json('http://example.com/anything')

    def test_http_unavailable_station_message_and_retry_exhaustion(self):
        url = 'https://servicios.senamhi.gob.pe/api/station/stations/100007/readings?period=202601'
        with tempfile.TemporaryDirectory() as folder:
            client = JsonClient(folder, '202610', delay=0, retries=1)
            error = HTTPError(url, 422, 'Unavailable', {}, BytesIO(b'{"message":"Estacion desactivada"}'))
            with patch('fuentes_lluvias.cliente.urlopen', side_effect=error), patch('fuentes_lluvias.cliente.time.sleep'):
                with self.assertRaisesRegex(ValueError, '422.*desactivada'):
                    client.get_json(url)
            with patch('fuentes_lluvias.cliente.urlopen', side_effect=URLError('offline')), patch('fuentes_lluvias.cliente.time.sleep'):
                with self.assertRaises(URLError):
                    client.get_json(url)
            self.assertFalse(list(Path(folder).glob('*.json')))

    def test_parser_defaults_and_invalid_selections(self):
        args = scraper.argument_parser().parse_args([])
        self.assertEqual(args.desde, '2026-01-01')
        self.assertEqual(args.fuente, 'senamhi')
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder); self.configuration(directory)
            args = self.arguments(); args.departamentos = 'INEXISTENTE'
            with patch.object(scraper, 'DATA_DIRECTORY', directory):
                with self.assertRaisesRegex(ValueError, 'Departamentos desconocidos'):
                    scraper.run(args)
            args = self.arguments(); args.workers = 20
            with self.assertRaisesRegex(ValueError, 'workers'):
                scraper.run(args)


class InventoryFallbackTests(unittest.TestCase):
    def setup_cache(self, root):
        from fuentes_lluvias.modelo import save_csv, build_series
        write_json(root / 'configuracion.json', {'department_regions': {'CAJAMARCA': '4'}})
        directory=root/'senamhi'
        station={'source':'senamhi','station_id':'a','station_name':'A','department':'CAJAMARCA'}
        record=DailyObservation('senamhi','a','A','CAJAMARCA','2026-01-01',4)
        save_csv(directory/'observaciones_diarias.csv',[record])
        write_json(directory/'estaciones.json',[station])
        payload=build_series([record],'2026-01-01','2026-01-31',{'CAJAMARCA':'4'},station_inventory=[station])
        payload['source']='senamhi'
        write_json(directory/'series_lluvias_actuales.json',payload)
        return directory

    def test_timeout_fallback_preserves_all_processed_bytes_and_skips_month_requests(self):
        for error in (TimeoutError('offline'), URLError('offline')):
            with self.subTest(error=type(error).__name__), tempfile.TemporaryDirectory() as folder:
                root=Path(folder); directory=self.setup_cache(root)
                before={p.name:p.read_bytes() for p in directory.iterdir()}
                args=scraper.argument_parser().parse_args(['--hasta','2026-02-01','--keep-cache-on-error'])
                with patch.object(scraper,'DATA_DIRECTORY',root), patch.object(scraper,'SenamhiSource') as source:
                    source.return_value.get_stations.side_effect=error
                    output=scraper.run(args)
                    source.return_value.fetch_month.assert_not_called()
                self.assertEqual(output,directory/'series_lluvias_actuales.json')
                self.assertEqual(before,{p.name:p.read_bytes() for p in directory.iterdir()})

    def test_default_and_invalid_response_remain_strict(self):
        for flag,error in ((False,TimeoutError('offline')),(True,ValueError('bad JSON')),
                           (True,HTTPError('url',403,'denied',{},None))):
            with self.subTest(flag=flag,error=type(error).__name__), tempfile.TemporaryDirectory() as folder:
                root=Path(folder); self.setup_cache(root)
                flags=['--hasta','2026-02-01']+(['--keep-cache-on-error'] if flag else [])
                with patch.object(scraper,'DATA_DIRECTORY',root), patch.object(scraper,'SenamhiSource') as source:
                    source.return_value.get_stations.side_effect=error
                    with self.assertRaises(type(error)):
                        scraper.run(scraper.argument_parser().parse_args(flags))

    def test_missing_corrupt_or_inconsistent_cache_cannot_be_used(self):
        for bad in ('estaciones.json','series_lluvias_actuales.json','observaciones_diarias.csv'):
            with self.subTest(file=bad), tempfile.TemporaryDirectory() as folder:
                root=Path(folder); directory=self.setup_cache(root)
                (directory/bad).write_text('{}',encoding='utf-8')
                with patch.object(scraper,'DATA_DIRECTORY',root), patch.object(scraper,'SenamhiSource') as source:
                    source.return_value.get_stations.side_effect=TimeoutError('offline')
                    with self.assertRaises(ValueError):
                        scraper.run(scraper.argument_parser().parse_args(['--hasta','2026-02-01','--keep-cache-on-error']))

    def test_custom_selection_is_not_silently_replaced_by_full_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); self.setup_cache(root)
            with patch.object(scraper,'DATA_DIRECTORY',root), patch.object(scraper,'SenamhiSource') as source:
                source.return_value.get_stations.side_effect=TimeoutError('offline')
                with self.assertRaises(ValueError):
                    scraper.run(scraper.argument_parser().parse_args(['--hasta','2026-02-01','--keep-cache-on-error','--estaciones','a']))


    def test_http_transience_and_disk_errors_are_distinguished(self):
        for code in (401,403,404,422,429,500,503):
            error=HTTPError('url',code,'unavailable',{},None)
            wrapped=ValueError('HTTP failed'); wrapped.__cause__=error
            self.assertEqual(scraper.transient_inventory_error(error),code==429 or code>=500)
            self.assertEqual(scraper.transient_inventory_error(wrapped),code==429 or code>=500)
        self.assertFalse(scraper.transient_inventory_error(PermissionError('disk')))
        self.assertFalse(scraper.transient_inventory_error(FileNotFoundError('cache')))
        self.assertFalse(scraper.transient_inventory_error(OSError('disk failure')))
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); self.setup_cache(root)
            with patch.object(scraper,'DATA_DIRECTORY',root), patch.object(scraper,'SenamhiSource') as source:
                source.return_value.get_stations.side_effect=PermissionError('disk')
                with self.assertRaises(PermissionError):
                    scraper.run(scraper.argument_parser().parse_args(['--hasta','2026-02-01','--keep-cache-on-error']))

    def test_cached_dates_dimensions_and_numbers_are_checked(self):
        invalid=[{'end':'2026-02-02'},{'source':'alternative'},{'department_regions':{}},
                 {'months':[]},{'months':[None]},{'units':'cm'}]
        for updates in invalid:
            with self.subTest(updates=updates), tempfile.TemporaryDirectory() as folder:
                root=Path(folder); directory=self.setup_cache(root)
                path=directory/'series_lluvias_actuales.json'
                prior=json.loads(path.read_text(encoding='utf-8'))
                write_json(path,{**prior,**updates})
                with patch.object(scraper,'DATA_DIRECTORY',root), patch.object(scraper,'SenamhiSource') as source:
                    source.return_value.get_stations.side_effect=TimeoutError('offline')
                    with self.assertRaises(ValueError):
                        scraper.run(scraper.argument_parser().parse_args(['--hasta','2026-02-01','--keep-cache-on-error']))


    def test_csv_beyond_saved_series_cutoff_is_rejected(self):
        from fuentes_lluvias.modelo import save_csv
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); directory=self.setup_cache(root)
            save_csv(directory/'observaciones_diarias.csv',[
                DailyObservation('senamhi','a','A','CAJAMARCA','2026-01-01',4),
                DailyObservation('senamhi','a','A','CAJAMARCA','2026-02-01',8)])
            with patch.object(scraper,'DATA_DIRECTORY',root), patch.object(scraper,'SenamhiSource') as source:
                source.return_value.get_stations.side_effect=TimeoutError('offline')
                with self.assertRaises(ValueError):
                    scraper.run(scraper.argument_parser().parse_args(['--hasta','2026-02-01','--keep-cache-on-error']))
