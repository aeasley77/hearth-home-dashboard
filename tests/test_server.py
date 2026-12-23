"""HTTP-level tests for the dashboard. Uses only the Python standard library."""
from datetime import date, timedelta
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class StubWeather:
    def get(self, settings):
        return {'status': 'unavailable', 'current': None, 'daily': None}


class DashboardHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.db_file = Path(cls.temp.name) / 'dashboard.sqlite3'
        cls.http = server.make_server('127.0.0.1', 0, db_file=cls.db_file,
                                      weather_service=StubWeather())
        cls.port = cls.http.server_address[1]
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join(timeout=3)
        cls.temp.cleanup()

    def request(self, method, path, payload=None, headers=None):
        connection = HTTPConnection('127.0.0.1', self.port, timeout=5)
        body = json.dumps(payload) if payload is not None else None
        request_headers = {'Content-Type': 'application/json', **(headers or {})}
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        content = response.read()
        status = response.status
        content_type = response.getheader('Content-Type', '')
        connection.close()
        if 'application/json' in content_type:
            return status, json.loads(content)
        return status, content.decode('utf-8')

    def test_01_serves_dashboard_and_static_assets(self):
        status, content = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn('Hearth', content)
        status, css = self.request('GET', '/static/style.css')
        self.assertEqual(status, 200)
        self.assertIn('.weather-card', css)
        status, data = self.request('GET', '/api/health')
        self.assertEqual((status, data['status']), (200, 'ok'))
        status, data = self.request('GET', '/../../server.py')
        self.assertEqual(status, 404)

    def test_02_dashboard_initial_state(self):
        status, data = self.request('GET', '/api/dashboard')
        self.assertEqual(status, 200)
        self.assertEqual(data['settings']['home_name'], 'Our Home')
        self.assertIn('example', data['settings']['location_label'])
        self.assertEqual(data['weather']['status'], 'unavailable')

    def test_03_task_lifecycle(self):
        future = (date.today() + timedelta(days=3)).isoformat()
        status, created = self.request('POST', '/api/tasks', {'title': 'Change HVAC filter', 'due_date': future, 'category': 'Maintenance'})
        self.assertEqual(status, 201)
        task_id = created['id']
        status, tasks = self.request('GET', '/api/tasks')
        task = next(x for x in tasks if x['id'] == task_id)
        self.assertEqual(task['title'], 'Change HVAC filter')
        self.assertFalse(task['completed'])
        status, _ = self.request('PATCH', f'/api/tasks/{task_id}', {'completed': True})
        self.assertEqual(status, 200)
        _, tasks = self.request('GET', '/api/tasks')
        self.assertTrue(next(x for x in tasks if x['id'] == task_id)['completed'])
        status, _ = self.request('DELETE', f'/api/tasks/{task_id}')
        self.assertEqual(status, 200)
        status, data = self.request('DELETE', f'/api/tasks/{task_id}')
        self.assertEqual(status, 404)

    def test_04_event_lifecycle(self):
        future = (date.today() + timedelta(days=6)).isoformat()
        status, created = self.request('POST', '/api/events', {'title': 'Family appointment', 'start_at': future + 'T14:30', 'color': 'violet'})
        self.assertEqual(status, 201)
        event_id = created['id']
        _, events = self.request('GET', '/api/events')
        self.assertEqual(next(x for x in events if x['id'] == event_id)['color'], 'violet')
        status, _ = self.request('DELETE', f'/api/events/{event_id}')
        self.assertEqual(status, 200)

    def test_05_validation(self):
        cases = [
            ('POST', '/api/tasks', {'title': ''}),
            ('POST', '/api/tasks', {'title': 'abc', 'due_date': '2026-35-67'}),
            ('POST', '/api/tasks', {'title': 'abc', 'category': 'Evil'}),
            ('POST', '/api/events', {'title': 'abc', 'start_at': 'yesterday'}),
            ('POST', '/api/events', {'title': 'abc', 'start_at': '2030-01-01T14:00', 'end_at': '2030-01-01T12:00'}),
            ('PATCH', '/api/tasks/99', {'completed': 'true'}),
            ('PATCH', '/api/settings', {'latitude': 4.1}),
            ('PATCH', '/api/settings', {'made_up_setting': 'bad'}),
        ]
        for method, path, payload in cases:
            with self.subTest(path=path, payload=payload):
                status, data = self.request(method, path, payload)
                self.assertEqual(status, 400)
                self.assertIn('error', data)

    def test_06_settings_update_and_persistence(self):
        status, data = self.request('PATCH', '/api/settings', {'home_name': 'Our Test Home'})
        self.assertEqual(status, 200)
        self.assertEqual(data['settings']['home_name'], 'Our Test Home')
        status, data = self.request('PATCH', '/api/settings', {
            'location_label': 'Raleigh, North Carolina, United States',
            'latitude': 35.7796, 'longitude': -78.6382,
            'timezone': 'America/New_York',
        })
        self.assertEqual(status, 200)
        self.assertEqual(data['settings']['latitude'], '35.7796')
        # Re-opening a new SQLite connection still sees the saved data.
        self.assertEqual(server.get_settings(self.db_file)['home_name'], 'Our Test Home')

    def test_07_cross_origin_write_blocked(self):
        status, data = self.request('POST', '/api/tasks', {'title': 'Should never save'},
                                    headers={'Host': f'127.0.0.1:{self.port}', 'Origin': 'https://example.com'})
        self.assertEqual(status, 403)

    def test_08_unsafe_methods_are_rejected(self):
        status, data = self.request('PATCH', '/api/events/15', {'completed': True})
        self.assertEqual(status, 405)
        status, data = self.request('DELETE', '/api/settings')
        self.assertEqual(status, 405)


if __name__ == '__main__':
    unittest.main()
