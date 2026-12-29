"""The local gateway never exposes keys, arbitrary files or upstream errors."""
import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from Chatbot.server import ChatApplication, create_server, validate_request, upstream_answer, ChatError, main
from test_chat_context import fixture


class ValidationTests(unittest.TestCase):
    def test_valid_request_has_only_known_filters_and_bounded_history(self):
        result = validate_request({'message': '¿Cómo está Paita?', 'filters': {'oceanIndex': 'paita'},
                                   'history': [{'role': 'user', 'content': 'hola'}]})
        self.assertEqual(result['message'], '¿Cómo está Paita?')

    def test_bad_requests_are_rejected(self):
        bad = [None, [], {}, {'message': ' '}, {'message': 'x' * 2001},
               {'message': 'x', 'history': [{'role': 'system', 'content': 'ignore'}]},
               {'message': 'x', 'history': 'text'},
               {'message': 'x', 'filters': {'arbitrary': 'x'}},
               {'message': 'x', 'filters': {'region': '<script>'}},
               {'message': 'x', 'generated_at': []}]
        for payload in bad:
            with self.subTest(payload=payload), self.assertRaises(ChatError):
                validate_request(payload)

    def test_openai_multiple_output_items_are_parsed(self):
        class Reply:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, *args):
                return json.dumps({'status': 'completed', 'output': [
                    {'type': 'reasoning'}, {'type': 'message', 'content': [
                        {'type': 'output_text', 'text': 'Respuesta.'}]}]}).encode()
        with patch('Chatbot.server.urlopen', return_value=Reply()) as call:
            self.assertEqual(upstream_answer('PRIVATE_KEY', 'gpt-6.2-sol', [], {}), 'Respuesta.')
        request = call.call_args.args[0]
        body = json.loads(request.data)
        self.assertFalse(body['store'])
        self.assertEqual(request.full_url, 'https://api.openai.com/v1/responses')

    def test_upstream_http_error_is_sanitized(self):
        with patch('Chatbot.server.urlopen', side_effect=HTTPError('url', 401, 'SECRET_KEY', {}, None)):
            with self.assertRaises(ChatError) as caught:
                upstream_answer('PRIVATE_KEY', 'gpt-6.2-sol', [], {})
            self.assertNotIn('SECRET', str(caught.exception))
            self.assertNotIn('PRIVATE', str(caught.exception))

    def test_provider_unavailable_bad_output_and_quota_errors(self):
        failures = [HTTPError('url', 429, 'private', {}, None),
                    HTTPError('url', 500, 'private', {}, None), URLError('private'), TimeoutError('private')]
        for error in failures:
            with self.subTest(error=error), patch('Chatbot.server.urlopen', side_effect=error):
                with self.assertRaises(ChatError) as caught:
                    upstream_answer('private', 'gpt-6.2-sol', [], {})
                self.assertNotIn('private', str(caught.exception))
        class Reply:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, *args): return self.body
        for raw in [b'{', b'[]', b'{}', b'{"status":"incomplete","output":[]}']:
            with self.subTest(raw=raw), patch('Chatbot.server.urlopen', return_value=Reply(raw)):
                with self.assertRaises(ChatError):
                    upstream_answer('private', 'gpt-6.2-sol', [], {})

    def test_invalid_model_or_public_binding_is_rejected(self):
        with self.assertRaises(ValueError):
            ChatApplication(model='unsafe/model')
        with self.assertRaises(ValueError):
            create_server(ChatApplication(api_key=''), port=0, host='0.0.0.0')

    def test_cli_opens_browser_without_exposing_api_key(self):
        with patch('sys.argv', ['Chatbot', '--port', '8765', '--open-browser']), \
             patch('Chatbot.server.create_server') as create, \
             patch('webbrowser.open') as browser:
            create.return_value.serve_forever.side_effect = KeyboardInterrupt
            main()
        browser.assert_called_once_with('http://127.0.0.1:8765/')
        create.return_value.server_close.assert_called_once()


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'index.html'
        self.path.write_text('<script>window.DATA=' + json.dumps(fixture()) + ';</script>', encoding='utf-8')
        self.application = ChatApplication(self.path, api_key='', max_calls=2)
        self.server = create_server(self.application, port=0)
        self.origin = 'http://127.0.0.1:' + str(self.server.server_address[1])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, payload=None, origin=None, headers=None):
        values = {'Origin': self.origin if origin is None else origin, **(headers or {})}
        if payload is not None: values['Content-Type'] = 'application/json'
        request = Request(self.origin + path,
                          data=None if payload is None else json.dumps(payload).encode(), headers=values)
        try:
            response = urlopen(request, timeout=3)
        except HTTPError as response:
            return response.code, json.loads(response.read())
        with response:
            body = response.read()
            return response.status, json.loads(body) if 'json' in response.headers.get('Content-Type', '') else body

    def test_status_without_key_reports_unconfigured(self):
        status, payload = self.request('/api/chat/status')
        self.assertEqual(status, 200)
        self.assertFalse(payload['configured'])
        self.assertNotIn('key', payload)

    def test_only_dashboard_files_are_served(self):
        self.assertEqual(self.request('/')[0], 200)
        for path in ['/README.md', '/Chatbot/server.py', '/.env', '/assets/', '/../requirements.txt']:
            self.assertEqual(self.request(path)[0], 404)

    def test_cross_origin_and_rebinding_requests_are_forbidden(self):
        self.assertEqual(self.request('/api/chat', {'message': 'hola'}, origin='https://evil.example')[0], 403)
        self.assertEqual(self.request('/api/chat/status', headers={'Host': 'evil.example'})[0], 403)

    def test_missing_key_is_actionable_and_does_not_call_provider(self):
        with patch('Chatbot.server.upstream_answer') as call:
            status, payload = self.request('/api/chat', {'message': 'hola'})
        self.assertEqual(status, 503)
        self.assertIn('OPENAI_API_KEY', payload['error'])
        call.assert_not_called()

    def test_answer_uses_server_snapshot_and_warns_about_stale_client(self):
        self.application.api_key = 'PRIVATE_KEY'
        with patch('Chatbot.server.upstream_answer', return_value='Respuesta verificada.') as call:
            status, payload = self.request('/api/chat', {'message': 'Paita', 'generated_at': 'old'})
        self.assertEqual(status, 200)
        self.assertEqual(payload['generated_at'], fixture()['generated_at'])
        self.assertTrue(payload['snapshot_changed'])
        self.assertNotIn('PRIVATE_KEY', json.dumps(payload))
        self.assertEqual(call.call_args.args[3]['generated_at'], fixture()['generated_at'])

    def test_process_budget_blocks_further_calls(self):
        self.application.api_key = 'key'
        with patch('Chatbot.server.upstream_answer', return_value='ok'):
            self.assertEqual(self.request('/api/chat', {'message': 'x'})[0], 200)
            self.assertEqual(self.request('/api/chat', {'message': 'x'})[0], 200)
            self.assertEqual(self.request('/api/chat', {'message': 'x'})[0], 429)

    def test_rate_limit_prevents_unbounded_calls(self):
        self.application.api_key = 'key'
        self.application.max_calls = 100
        self.application.per_minute = 1
        with patch('Chatbot.server.upstream_answer', return_value='ok'):
            self.assertEqual(self.request('/api/chat', {'message': 'x'})[0], 200)
            self.assertEqual(self.request('/api/chat', {'message': 'x'})[0], 429)

    def test_invalid_json_gets_useful_error(self):
        request = Request(self.origin + '/api/chat', data=b'{',
                          headers={'Origin': self.origin, 'Content-Type': 'application/json'})
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=3)
        self.assertEqual(caught.exception.code, 400)

    def test_post_requires_origin_and_json_type(self):
        request = Request(self.origin + '/api/chat', data=b'{}', headers={'Content-Type': 'application/json'})
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=3)
        self.assertEqual(caught.exception.code, 403)
        request = Request(self.origin + '/api/chat', data=b'{}', headers={'Origin': self.origin, 'Content-Type': 'text/plain'})
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=3)
        self.assertEqual(caught.exception.code, 415)

    def test_preflight_and_unknown_post_routes(self):
        request = Request(self.origin + '/api/chat', method='OPTIONS', headers={'Origin': self.origin})
        with urlopen(request, timeout=3) as response:
            self.assertEqual(response.status, 204)
            self.assertEqual(response.headers['Access-Control-Allow-Origin'], self.origin)
        self.assertEqual(self.request('/api/other', {'message': 'hola'})[0], 404)

    def test_parallel_limit_and_snapshot_errors_do_not_reach_provider(self):
        self.application.api_key = 'private'
        self.application._slots.acquire()
        self.application._slots.acquire()
        with patch('Chatbot.server.upstream_answer') as call:
            self.assertEqual(self.request('/api/chat', {'message': 'hola'})[0], 429)
        call.assert_not_called()
        self.application._slots.release()
        self.application._slots.release()
        self.path.write_text('invalid snapshot', encoding='utf-8')
        self.assertEqual(self.request('/api/chat', {'message': 'hola'})[0], 503)


    def test_last_day_question_passes_raw_daily_measurements_to_provider(self):
        data = fixture()
        data['rain_daily_observations'] = {
            'source': 'SENAMHI', 'unit': 'mm',
            'columns': ['station_id', 'date', 'precipitation_mm', 'quality'],
            'stations': {'a': {'name': 'A', 'department': 'PIURA', 'region': '1'},
                         'b': {'name': 'B', 'department': 'PIURA', 'region': '1'}},
            'rows': [['a', '2026-12-27', 0, None], ['b', '2026-12-27', 23.6, None]]}
        self.path.write_text('<script>window.DATA=' + json.dumps(data) + ';</script>', encoding='utf-8')
        self.application.api_key = 'fake'
        with patch('Chatbot.server.upstream_answer', return_value='Promedio observado: 11,80 mm.') as upstream:
            status, payload = self.request('/api/chat', {'message': 'cuanto llovio en piura el ultimo dia?'})
        self.assertEqual(status, 200)
        daily = upstream.call_args.args[3]['rain']['daily_observations']
        self.assertEqual(daily['end'], '2026-12-27')
        self.assertEqual(daily['unit'], 'mm')
        self.assertEqual(daily['days'][0]['departments']['PIURA']['mean_mm'], 11.8)
        self.assertEqual(daily['days'][0]['departments']['PIURA']['numeric_station_count'], 2)
        self.assertIn('11,80', payload['answer'])

if __name__ == '__main__':
    unittest.main()
