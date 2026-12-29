import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import preparar_github as packaging


class GitHubPackageTests(unittest.TestCase):
    def test_render_update_manifest_has_no_local_credentials(self):
        expected = {'Chatbot/__init__.py', 'Chatbot/server.py', 'Chatbot/context.py',
                    'Chatbot/render.py', 'chat-data.json', 'index.html', 'Dashboard.py',
                    'assets/climate_chat.js', 'README.md'}
        self.assertTrue(expected.issubset(packaging.RENDER_FILES))
        self.assertTrue(set(packaging.RENDER_FILES).issubset(packaging.FILES))
        self.assertFalse(any('credentials' in name or name.endswith(('.env', '.ps1'))
                             for name in packaging.RENDER_FILES))

    def test_render_update_validates_inputs_before_opening_archive(self):
        with patch.object(packaging, 'HERE', Path('__missing_runtime_inputs__')), \
             patch.object(packaging.tempfile, 'NamedTemporaryFile') as temporary:
            with self.assertRaises(FileNotFoundError):
                packaging.package_render_update(Path('not-written.zip'))
        temporary.assert_not_called()

    def test_archive_contains_cloud_runtime_without_large_originals(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = packaging.package(Path(directory) / 'upload.zip')
            with ZipFile(archive) as zipped:
                names = set(zipped.namelist())
                self.assertIn('.github/workflows/actualizar-dashboard.yml', names)
                self.assertIn('data/lluvias_actuales/configuracion.json', names)
                self.assertIn('data/pisco_v3/pisco_referencia_estaciones.json', names)
                self.assertIn('fuentes_lluvias/monitoreo.py', names)
                self.assertIn('paita.py', names)
                self.assertNotIn('Paita/Temperatura Paita.xlsx', names)
                self.assertIn('Paita/historicos.json', names)
                self.assertIn('Paita/referencia_mensual.json', names)
                self.assertIn('paita_historicos.py', names)
                self.assertIn('paita_referencia.py', names)
                self.assertIn('SST/indice_subsuperficial.json', names)
                self.assertIn('SST/cargar.py', names)
                self.assertIn('SST/METODOLOGIA.md', names)
                self.assertIn('Caudales/datos.json', names)
                self.assertIn('Caudales/actualizar.py', names)
                self.assertIn('Caudales/METODOLOGIA.md', names)
                self.assertIn('Caudales/mensuales.json', names)
                self.assertIn('Caudales/historia/tumbes_maximos_mensuales.csv', names)
                self.assertIn('assets/caudales.js', names)
                self.assertIn('assets/subsurface_globe.js', names)
                self.assertIn('assets/global_sst.js', names)
                global_data = json.loads(zipped.read('SST/global/metadata.json'))
                for evidence in global_data['sources']:
                    self.assertEqual(hashlib.sha256(zipped.read('SST/global/' + evidence['file'])).hexdigest(), evidence['sha256'])
                coastal_data = json.loads(zipped.read('SST/costa_imarpe/datos.json'))
                for evidence in coastal_data['sources']:
                    self.assertEqual(hashlib.sha256(zipped.read('SST/costa_imarpe/proofs/' + evidence['file'])).hexdigest(), evidence['sha256'])
                self.assertEqual(len(coastal_data['stations']), 12)
                globe_source = json.loads(zipped.read('assets/world_land.source.json'))
                self.assertEqual(hashlib.sha256(zipped.read('assets/world_land.json')).hexdigest(), globe_source['sha256'])
                river_data = json.loads(zipped.read('Caudales/datos.json'))
                monthly_data = json.loads(zipped.read('Caudales/mensuales.json'))
                for evidence in river_data['sources'] + monthly_data['sources']:
                    original = zipped.read('Caudales/' + evidence['file'])
                    self.assertEqual(hashlib.sha256(original).hexdigest(), evidence['sha256'])
                animation = json.loads(zipped.read('SST/animacion/animation.json'))
                self.assertTrue(all(frame['source_kind'] == 'noaa_weekly_ppt' for frame in animation['frames']))
                for evidence in animation['sources']:
                    original = zipped.read('SST/animacion/' + evidence['file'])
                    self.assertEqual(hashlib.sha256(original).hexdigest(), evidence['sha256'])
                self.assertFalse(any('ppt_historicos' in name or 'frame_check_' in name for name in names))
                self.assertFalse(any('/raw/' in name or name.endswith(('.nc', '.log', '.ps1')) for name in names))
                self.assertFalse(any('Dashboard_portable' in name or '__pycache__' in name for name in names))
                zipped.extractall(Path(directory) / 'repository')
            repository = Path(directory) / 'repository'
            result = subprocess.run(
                [sys.executable, 'Dashboard.py', '--output', '_site/index.html'],
                cwd=repository, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)
            html = (repository / '_site/index.html').read_text(encoding='utf-8')
            self.assertIn('id="footerMethod"', html)
            self.assertIn('window.DATA=', html)
            self.assertIn('"paita":', html)
            published = json.loads((repository / '_site/chat-data.json').read_text(encoding='utf-8'))
            embedded, _ = json.JSONDecoder().raw_decode(html.rsplit('<script>window.DATA=', 1)[1])
            self.assertEqual(published['generated_at'], embedded['generated_at'])
            self.assertTrue({'Chatbot/render.py', 'chat-data.json'}.issubset(names))
            health_script = (
                "from Chatbot.render import PublicApplication, create_public_server; "
                "from threading import Thread; from urllib.request import urlopen; "
                "s=create_public_server(PublicApplication(api_key=''), 'test.onrender.com', port=0); "
                "t=Thread(target=s.serve_forever,daemon=True); t.start(); "
                "r=urlopen('http://127.0.0.1:'+str(s.server_port)+'/healthz',timeout=5); "
                "assert r.status==200; assert r.read()==b'{\"ok\": true}'; "
                "s.shutdown(); s.server_close(); t.join(); print('packaged-health-ok')"
            )
            health = subprocess.run([sys.executable, '-c', health_script], cwd=repository,
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(health.returncode, 0, health.stderr)



    def test_archive_requires_all_declared_inputs_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(packaging, 'HERE', Path(directory)):
                with self.assertRaises(FileNotFoundError):
                    packaging.package(Path(directory) / 'upload.zip')
            self.assertFalse((Path(directory) / 'upload.zip').exists())


if __name__ == '__main__':
    unittest.main()
