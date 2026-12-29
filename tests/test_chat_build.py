"""The chat survives rebuilds; its public configuration never contains a key."""
import json
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

import Dashboard
import preparar_github
from Chatbot.context import build_context


class ChatBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        raw = (cls.root / 'index.html').read_text(encoding='utf-8')
        cls.data, _ = json.JSONDecoder().raw_decode(raw.rsplit('<script>window.DATA=', 1)[1])

    def test_rebuild_embeds_interface_and_escapes_endpoint_without_key(self):
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'TEST_KEY_MUST_STAY_PRIVATE',
                        'DASHBOARD_CHAT_ENDPOINT': 'https://chat.example/api/chat?x="<unsafe>'}):
            html = Dashboard.render_html(self.data)
        self.assertIn('id="climateChatToggle"', html)
        self.assertIn('id="climateChatPanel"', html)
        self.assertIn('name="dashboard-chat-endpoint"', html)
        self.assertIn('&quot;&lt;unsafe&gt;', html)
        self.assertNotIn('TEST_KEY_MUST_STAY_PRIVATE', html)
        self.assertIn(self.data['generated_at'], html)

    def test_github_build_package_includes_all_chat_assets(self):
        for suffix in ('html', 'css', 'js'):
            self.assertIn(f'assets/climate_chat.{suffix}', preparar_github.FILES)
        self.assertEqual((self.root / 'index.html').read_bytes(),
                         (self.root / 'Dashboard.html').read_bytes())


    def test_publication_writes_same_snapshot_without_binary_or_local_paths(self):
        data = {**self.data, 'private_path': 'C:/Users/example/source.csv',
                'image_data_url': 'data:image/png;base64,NOT_FOR_CHAT'}
        html = Dashboard.render_html(data)
        with TemporaryDirectory() as directory:
            output = Path(directory) / '_site' / 'index.html'
            Dashboard.write_publication(html, output)
            published = json.loads(output.with_name('chat-data.json').read_text(encoding='utf-8'))
            self.assertEqual(output.read_text(encoding='utf-8'), html)
        self.assertEqual(published['generated_at'], data['generated_at'])
        self.assertEqual(published['rain_weekly']['periods'], data['rain_weekly']['periods'])
        for question in ('Lluvias y sequias en Piura', 'Paita y sus historicos',
                         'Caudales de la costa norte', 'Subsuperficial 50-100 m'):
            with self.subTest(question=question):
                self.assertEqual(build_context(published, question, {}), build_context(data, question, {}))
        self.assertNotIn('image_data_url', published)
        self.assertIsNone(published['private_path'])
        self.assertNotIn('data:image', json.dumps(published))

    def test_invalid_snapshot_cannot_replace_existing_publication(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / 'index.html'
            output.write_text('previous publication', encoding='utf-8')
            for html in ('<html>missing data</html>', '<script>window.DATA={};</script>'):
                with self.subTest(html=html), self.assertRaises(ValueError):
                    Dashboard.write_publication(html, output)
                self.assertEqual(output.read_text(encoding='utf-8'), 'previous publication')

    def test_build_publishes_full_daily_observations_in_html_and_json(self):
        import csv
        from Chatbot.context import Snapshot
        with TemporaryDirectory() as directory:
            output = Path(directory) / 'index.html'
            Dashboard.build_dashboard(output=output)
            embedded = Snapshot(output).load()
            public = json.loads(output.with_name('chat-data.json').read_text(encoding='utf-8'))
            self.assertIn('rain_daily_observations', embedded.keys())
            daily = embedded['rain_daily_observations']
            self.assertTrue(daily == public['rain_daily_observations'], 'Daily snapshot blocks differ')
            self.assertEqual(public['generated_at'], embedded['generated_at'])
            self.assertLess(output.with_name('chat-data.json').stat().st_size, 12_000_000)
        source = self.root / 'data/lluvias_actuales/senamhi/observaciones_diarias.csv'
        with source.open(encoding='utf-8-sig', newline='') as handle:
            keys = {(row['station_id'], row['date']) for row in csv.DictReader(handle)}
        self.assertEqual(len(daily['rows']), len(keys))
        self.assertEqual(daily['unit'], 'mm')
        self.assertEqual(set(daily['columns']), {'station_id', 'date', 'precipitation_mm', 'quality'})

if __name__ == '__main__':
    unittest.main()
