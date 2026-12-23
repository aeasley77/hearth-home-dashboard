"""Hearth: a small, dependency-free household dashboard server.

Designed to run on a spare mini PC or Raspberry Pi on a trusted home LAN.
The server intentionally does not provide public-internet authentication.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import base64
import hashlib
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.error import URLError, HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'static'
DATA_DIR = Path(os.environ.get('DASHBOARD_DATA_DIR', str(ROOT / 'data')))
DB_FILE = DATA_DIR / 'dashboard.sqlite3'
MAX_REQUEST_BYTES = 20_000
WEATHER_CACHE_SECONDS = 15 * 60
GOOGLE_EVENTS_CACHE_SECONDS = 5 * 60
GOOGLE_EVENTS_DAYS = 45
GOOGLE_AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token'
GOOGLE_EVENTS_URL = 'https://www.googleapis.com/calendar/v3/calendars/primary/events'
GOOGLE_SCOPE = 'https://www.googleapis.com/auth/calendar.events.owned.readonly'
GOOGLE_TOKEN_FILE = DATA_DIR / 'google-calendar-token.json'
_GOOGLE_AUTH_FLOWS = {}
_GOOGLE_AUTH_LOCK = threading.Lock()

DEFAULT_SETTINGS = {
    'home_name': 'Our Home',
    'theme': 'standard',
    'location_label': 'Charlotte, NC (example)',
    'latitude': '35.2271',
    'longitude': '-80.8431',
    'timezone': 'America/New_York',
}


def connect_db(db_file=DB_FILE):
    connection = sqlite3.connect(db_file, timeout=8)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA busy_timeout = 8000')
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def initialize_database(db_file=DB_FILE):
    Path(db_file).parent.mkdir(parents=True, exist_ok=True)
    with connect_db(db_file) as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due_date TEXT,
                category TEXT NOT NULL DEFAULT 'Home',
                completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                start_at TEXT NOT NULL,
                end_at TEXT,
                color TEXT NOT NULL DEFAULT 'blue',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS google_events (
                google_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                start_at TEXT NOT NULL,
                end_at TEXT,
                all_day INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS integrations (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        ''')
        for key, value in DEFAULT_SETTINGS.items():
            db.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', (key, value))


def get_settings(db_file=DB_FILE):
    with connect_db(db_file) as db:
        return {row['key']: row['value'] for row in db.execute('SELECT key, value FROM settings')}


def list_tasks(db_file=DB_FILE):
    with connect_db(db_file) as db:
        rows = db.execute('''SELECT id, title, due_date, category, completed FROM tasks
                             ORDER BY completed, (due_date IS NULL), due_date, id''').fetchall()
        return [dict(row, completed=bool(row['completed'])) for row in rows]


def list_events(db_file=DB_FILE):
    today = (date.today() - timedelta(days=1)).isoformat()
    with connect_db(db_file) as db:
        rows = db.execute('''SELECT id, title, start_at, end_at, color, 'local' AS source, 0 AS all_day FROM events
                             WHERE substr(start_at, 1, 10) >= ?
                             ORDER BY start_at LIMIT 80''', (today,)).fetchall()
        local = [dict(row) for row in rows]
        external = db.execute('''SELECT google_id AS id, title, start_at, end_at, 'violet' AS color,
                                        'google' AS source, all_day
                                 FROM google_events WHERE substr(start_at, 1, 10) >= ?
                                 ORDER BY start_at LIMIT 100''', (today,)).fetchall()
        return sorted(local + [dict(row) for row in external], key=lambda event: (event['start_at'], event['source']))[:120]


def google_configured():
    return bool(os.environ.get('GOOGLE_CLIENT_ID') and os.environ.get('GOOGLE_CLIENT_SECRET'))


def load_google_token(token_file=GOOGLE_TOKEN_FILE):
    try:
        return json.loads(Path(token_file).read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return None


def save_google_token(token, token_file=GOOGLE_TOKEN_FILE):
    path = Path(token_file)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(token), encoding='utf-8')
    try:
        path.chmod(0o600)
    except OSError:
        pass


def google_status(db_file=DB_FILE, token_file=GOOGLE_TOKEN_FILE):
    token = load_google_token(token_file)
    with connect_db(db_file) as db:
        row = db.execute("SELECT value FROM integrations WHERE key='google_last_sync'").fetchone()
    return {
        'configured': google_configured(),
        'connected': bool(token and token.get('refresh_token')),
        'last_sync': row['value'] if row else None,
    }


def http_json(url, *, method='GET', payload=None, headers=None, timeout=10):
    body = json.dumps(payload).encode('utf-8') if payload is not None else None
    request_headers = {'User-Agent': 'HearthDashboard/0.2', **(headers or {})}
    if body is not None:
        request_headers['Content-Type'] = 'application/json'
    request = Request(url, data=body, headers=request_headers, method=method)
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def exchange_google_code(code, redirect_uri, verifier):
    data = urlencode({
        'code': code,
        'client_id': os.environ['GOOGLE_CLIENT_ID'],
        'client_secret': os.environ['GOOGLE_CLIENT_SECRET'],
        'redirect_uri': redirect_uri,
        'grant_type': 'authorization_code',
        'code_verifier': verifier,
    }).encode('ascii')
    request = Request(GOOGLE_TOKEN_URL, data=data,
                      headers={'Content-Type': 'application/x-www-form-urlencoded', 'User-Agent': 'HearthDashboard/0.2'})
    with urlopen(request, timeout=10) as response:
        token = json.load(response)
    token['expires_at'] = time.time() + int(token.get('expires_in', 3600))
    previous = load_google_token()
    if not token.get('refresh_token') and previous and previous.get('refresh_token'):
        token['refresh_token'] = previous['refresh_token']
    return token


def refresh_google_token(token, token_file=GOOGLE_TOKEN_FILE):
    data = urlencode({
        'client_id': os.environ['GOOGLE_CLIENT_ID'],
        'client_secret': os.environ['GOOGLE_CLIENT_SECRET'],
        'refresh_token': token['refresh_token'],
        'grant_type': 'refresh_token',
    }).encode('ascii')
    request = Request(GOOGLE_TOKEN_URL, data=data,
                      headers={'Content-Type': 'application/x-www-form-urlencoded', 'User-Agent': 'HearthDashboard/0.2'})
    with urlopen(request, timeout=10) as response:
        refreshed = json.load(response)
    token.update(refreshed)
    token['expires_at'] = time.time() + int(refreshed.get('expires_in', 3600))
    save_google_token(token, token_file)
    return token


def google_events(token, settings):
    now = datetime.now().astimezone()
    params = urlencode({
        'timeMin': now.isoformat(timespec='seconds'),
        'timeMax': (now + timedelta(days=GOOGLE_EVENTS_DAYS)).isoformat(timespec='seconds'),
        'singleEvents': 'true', 'showDeleted': 'true', 'orderBy': 'startTime', 'maxResults': 250,
    })
    headers = {'Authorization': f"Bearer {token['access_token']}"}
    items = []
    page_token = None
    while True:
        query = params + ('&' + urlencode({'pageToken': page_token}) if page_token else '')
        payload = http_json(GOOGLE_EVENTS_URL + '?' + query, headers=headers)
        items.extend(payload.get('items', []))
        page_token = payload.get('nextPageToken')
        if not page_token:
            break
    tz = ZoneInfo(settings.get('timezone', 'UTC'))
    result = []
    for item in items:
        if item.get('status') == 'cancelled' or not item.get('id') or not item.get('summary'):
            continue
        start = item.get('start', {})
        end = item.get('end', {})
        if start.get('date'):
            start_at = start['date'] + 'T00:00'
            end_at = end.get('date', start['date']) + 'T00:00'
            all_day = True
        elif start.get('dateTime'):
            parsed_start = datetime.fromisoformat(start['dateTime'].replace('Z', '+00:00'))
            parsed_end = datetime.fromisoformat(end['dateTime'].replace('Z', '+00:00')) if end.get('dateTime') else None
            start_at = parsed_start.astimezone(tz).strftime('%Y-%m-%dT%H:%M')
            end_at = parsed_end.astimezone(tz).strftime('%Y-%m-%dT%H:%M') if parsed_end else None
            all_day = False
        else:
            continue
        result.append({'id': item['id'], 'title': item['summary'][:120], 'start_at': start_at,
                       'end_at': end_at, 'all_day': all_day})
    return result


def sync_google_events(db_file=DB_FILE, token_file=GOOGLE_TOKEN_FILE):
    token = load_google_token(token_file)
    if not token or not token.get('refresh_token'):
        return {'status': 'disconnected'}
    if token.get('expires_at', 0) <= time.time() + 60:
        token = refresh_google_token(token, token_file)
    settings = get_settings(db_file)
    events = google_events(token, settings)
    synced_at = datetime.now().astimezone().isoformat(timespec='seconds')
    with connect_db(db_file) as db:
        db.execute('DELETE FROM google_events')
        db.executemany('''INSERT INTO google_events (google_id, title, start_at, end_at, all_day, updated_at)
                          VALUES (?, ?, ?, ?, ?, ?)''',
                       [(e['id'], e['title'], e['start_at'], e['end_at'], int(e['all_day']), synced_at) for e in events])
        db.execute("INSERT INTO integrations (key, value) VALUES ('google_last_sync', ?) "
                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (synced_at,))
    return {'status': 'live', 'last_sync': synced_at}


def cached_google_sync(db_file=DB_FILE, token_file=GOOGLE_TOKEN_FILE):
    status = google_status(db_file, token_file)
    if not status['connected']:
        return status
    last_sync = status['last_sync']
    if last_sync:
        try:
            last_time = datetime.fromisoformat(last_sync).timestamp()
            if time.time() - last_time < GOOGLE_EVENTS_CACHE_SECONDS:
                return {**status, 'status': 'live'}
        except ValueError:
            pass
    try:
        return {**status, **sync_google_events(db_file, token_file)}
    except (URLError, HTTPError, OSError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
        return {**status, 'status': 'stale' if last_sync else 'unavailable'}


def parse_json_body(handler):
    content_type = handler.headers.get('Content-Type', '')
    if not content_type.lower().startswith('application/json'):
        raise ValueError('Expected an application/json request')
    try:
        length = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        raise ValueError('Invalid Content-Length') from None
    if length <= 0 or length > MAX_REQUEST_BYTES:
        raise ValueError('Request body is empty or too large')
    try:
        data = json.loads(handler.rfile.read(length))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError('Invalid JSON') from None
    if not isinstance(data, dict):
        raise ValueError('Expected a JSON object')
    return data


def require_title(data):
    title = str(data.get('title', '')).strip()
    if not title or len(title) > 120:
        raise ValueError('Title must be 1–120 characters')
    return title


def optional_day(value):
    if value in ('', None):
        return None
    if not isinstance(value, str):
        raise ValueError('Date must be YYYY-MM-DD')
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError('Date must be YYYY-MM-DD') from None


def optional_datetime(value, required=False):
    if value in ('', None) and not required:
        return None
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', value):
        raise ValueError('Date and time must be YYYY-MM-DDTHH:MM')
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise ValueError('Invalid date and time') from None
    return value


class WeatherService:
    """15-minute in-memory cache, with stale fallback when the API is down."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cache = {}
        self.last_failure = {}

    def get(self, settings):
        key = (settings['latitude'], settings['longitude'], settings['timezone'])
        now = time.monotonic()
        with self.lock:
            cached = self.cache.get(key)
            if cached and now - cached['time'] < WEATHER_CACHE_SECONDS:
                return cached['data']
            if now - self.last_failure.get(key, -1000) < 60:
                return {**cached['data'], 'status': 'stale'} if cached else {'status': 'unavailable', 'current': None, 'daily': None}
        query = urlencode({
            'latitude': settings['latitude'],
            'longitude': settings['longitude'],
            'current': 'temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day',
            'daily': 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max',
            'temperature_unit': 'fahrenheit',
            'wind_speed_unit': 'mph',
            'timezone': settings['timezone'],
            'forecast_days': '5',
        })
        url = 'https://api.open-meteo.com/v1/forecast?' + query
        try:
            request = Request(url, headers={'User-Agent': 'HearthDashboard/0.1'})
            with urlopen(request, timeout=6) as response:
                payload = json.load(response)
            if 'current' not in payload or 'daily' not in payload:
                raise ValueError('Unexpected weather response')
            result = {'status': 'live', 'current': payload['current'], 'daily': payload['daily']}
            with self.lock:
                self.cache[key] = {'time': now, 'data': result}
            return result
        except (URLError, HTTPError, ValueError, OSError, TimeoutError, KeyError):
            with self.lock:
                self.last_failure[key] = now
            if cached:
                return {**cached['data'], 'status': 'stale'}
            return {'status': 'unavailable', 'current': None, 'daily': None}


def fetch_locations(query):
    if not 2 <= len(query.strip()) <= 80:
        raise ValueError('Enter at least 2 characters to search for a city')
    url = 'https://geocoding-api.open-meteo.com/v1/search?' + urlencode({
        'name': query.strip(), 'count': 7, 'language': 'en', 'format': 'json',
    })
    request = Request(url, headers={'User-Agent': 'HearthDashboard/0.1'})
    with urlopen(request, timeout=6) as response:
        payload = json.load(response)
    return [{
        'label': ', '.join(str(part) for part in [row.get('name'), row.get('admin1'), row.get('country')] if part),
        'latitude': row['latitude'],
        'longitude': row['longitude'],
        'timezone': row.get('timezone', 'auto'),
    } for row in payload.get('results', [])]


class DashboardHandler(BaseHTTPRequestHandler):
    # Set by a subclass in make_server, so tests can supply their own database.
    db_file = DB_FILE
    weather_service = WeatherService()
    google_token_file = GOOGLE_TOKEN_FILE

    def log_message(self, format, *args):
        if os.environ.get('DASHBOARD_QUIET') != '1':
            super().log_message(format, *args)

    def json_response(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def static_file(self, path):
        paths = {'/': ('index.html', 'text/html; charset=utf-8'),
                 '/static/style.css': ('style.css', 'text/css; charset=utf-8'),
                 '/static/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                 '/static/bottomland-camo.svg': ('bottomland-camo.svg', 'image/svg+xml'),
                 '/static/nordic-stone.svg': ('nordic-stone.svg', 'image/svg+xml'),
                 '/favicon.svg': ('favicon.svg', 'image/svg+xml')}
        entry = paths.get(path)
        if not entry:
            self.json_response({'error': 'Not found'}, 404)
            return
        content = (STATIC / entry[0]).read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', entry[1])
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == '/api/health':
            return self.json_response({'status': 'ok'})
        if path == '/api/settings':
            return self.json_response(get_settings(self.db_file))
        if path == '/api/tasks':
            return self.json_response(list_tasks(self.db_file))
        if path == '/api/events':
            cached_google_sync(self.db_file, self.google_token_file)
            return self.json_response(list_events(self.db_file))
        if path == '/api/calendar/status':
            return self.json_response(google_status(self.db_file, self.google_token_file))
        if path == '/api/calendar/connect':
            return self.start_google_authorization(parsed)
        if path == '/oauth/callback':
            return self.finish_google_authorization(parsed)
        if path == '/api/dashboard':
            settings = get_settings(self.db_file)
            calendar = cached_google_sync(self.db_file, self.google_token_file)
            return self.json_response({'settings': settings, 'tasks': list_tasks(self.db_file),
                                       'events': list_events(self.db_file),
                                       'weather': self.weather_service.get(settings),
                                       'google_calendar': calendar})
        if path == '/api/locations':
            query = parse_qs(parsed.query).get('q', [''])[0]
            try:
                return self.json_response(fetch_locations(query))
            except ValueError as exc:
                return self.json_response({'error': str(exc)}, 400)
            except (URLError, HTTPError, OSError, TimeoutError, KeyError):
                return self.json_response({'error': 'City search is unavailable right now'}, 503)
        return self.static_file(path)

    def start_google_authorization(self, parsed):
        if not google_configured():
            return self.json_response({'error': 'Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on the dashboard server first'}, 503)
        if self.client_address[0] not in ('127.0.0.1', '::1'):
            return self.json_response({'error': 'Start Google Calendar connection from a browser on the dashboard computer'}, 403)
        server_port = self.server.server_address[1]
        redirect_uri = f'http://127.0.0.1:{server_port}/oauth/callback'
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).decode('ascii').rstrip('=')
        with _GOOGLE_AUTH_LOCK:
            now = time.time()
            for key, flow in list(_GOOGLE_AUTH_FLOWS.items()):
                if flow['created_at'] < now - 600:
                    _GOOGLE_AUTH_FLOWS.pop(key, None)
            _GOOGLE_AUTH_FLOWS[state] = {'verifier': verifier, 'redirect_uri': redirect_uri, 'created_at': now}
        query = urlencode({
            'client_id': os.environ['GOOGLE_CLIENT_ID'],
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'scope': GOOGLE_SCOPE,
            'state': state,
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'access_type': 'offline',
            'prompt': 'consent',
        })
        return self.json_response({'authorization_url': GOOGLE_AUTH_URL + '?' + query})

    def finish_google_authorization(self, parsed):
        params = parse_qs(parsed.query)
        state = params.get('state', [''])[0]
        with _GOOGLE_AUTH_LOCK:
            flow = _GOOGLE_AUTH_FLOWS.pop(state, None)
        if not flow or flow['created_at'] < time.time() - 600:
            return self.oauth_result('Authorization expired. Return to the dashboard and try again.', 400)
        if params.get('error'):
            return self.oauth_result('Google Calendar connection was not approved.', 400)
        code = params.get('code', [''])[0]
        if not code:
            return self.oauth_result('Google did not return an authorization code.', 400)
        try:
            token = exchange_google_code(code, flow['redirect_uri'], flow['verifier'])
            if not token.get('refresh_token'):
                raise ValueError('Google did not return a refresh token')
            save_google_token(token, self.google_token_file)
        except (URLError, HTTPError, OSError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
            return self.oauth_result('Could not finish Google Calendar setup. Check the OAuth client and try again.', 502)
        return self.oauth_result('Google Calendar is connected. You can return to the dashboard.', 200)

    def oauth_result(self, message, status):
        body = ('<!doctype html><html><head><meta charset="utf-8"><title>Hearth Calendar</title></head>'
                '<body style="font:16px system-ui;max-width:36rem;margin:4rem auto;padding:0 1rem;color:#18303b">'
                f'<h1>{message}</h1><p>You may close this tab.</p></body></html>').encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.change('POST')

    def do_PATCH(self):
        self.change('PATCH')

    def do_DELETE(self):
        self.change('DELETE')

    def change(self, method):
        path = urlsplit(self.path).path
        # Do not trust cross-origin browser scripts to modify the home dashboard.
        origin = self.headers.get('Origin')
        host = self.headers.get('Host', '')
        if origin and urlsplit(origin).netloc != host:
            return self.json_response({'error': 'Cross-origin writes are not allowed'}, 403)
        match = re.fullmatch(r'/api/(tasks|events)/(\d+)', path)
        if not (path in ('/api/tasks', '/api/events', '/api/settings') or match):
            return self.json_response({'error': 'Not found'}, 404)
        try:
            data = {} if method == 'DELETE' else parse_json_body(self)
            if method == 'POST' and path == '/api/tasks':
                return self.create_task(data)
            if method == 'POST' and path == '/api/events':
                return self.create_event(data)
            if method == 'PATCH' and path == '/api/settings':
                return self.save_settings(data)
            if match and match.group(1) == 'tasks' and method == 'PATCH':
                return self.update_task(int(match.group(2)), data)
            if match and method == 'DELETE':
                return self.delete_record(match.group(1), int(match.group(2)))
            return self.json_response({'error': 'Method not allowed'}, 405)
        except ValueError as exc:
            return self.json_response({'error': str(exc)}, 400)
        except sqlite3.Error:
            return self.json_response({'error': 'Database operation failed'}, 500)

    def create_task(self, data):
        title = require_title(data)
        due_date = optional_day(data.get('due_date'))
        category = str(data.get('category', 'Home')).strip()
        if category not in ('Home', 'Errands', 'Maintenance', 'Other'):
            raise ValueError('Invalid task category')
        with connect_db(self.db_file) as db:
            cursor = db.execute('INSERT INTO tasks (title, due_date, category) VALUES (?, ?, ?)',
                                (title, due_date, category))
            task_id = cursor.lastrowid
        self.json_response({'id': task_id}, 201)

    def create_event(self, data):
        title = require_title(data)
        start = optional_datetime(data.get('start_at'), required=True)
        end = optional_datetime(data.get('end_at'))
        if end and end < start:
            raise ValueError('End must be after start')
        color = str(data.get('color', 'blue'))
        if color not in ('blue', 'violet', 'mint', 'amber'):
            raise ValueError('Invalid event color')
        with connect_db(self.db_file) as db:
            cursor = db.execute('INSERT INTO events (title, start_at, end_at, color) VALUES (?, ?, ?, ?)',
                                (title, start, end, color))
            event_id = cursor.lastrowid
        self.json_response({'id': event_id}, 201)

    def update_task(self, task_id, data):
        if not isinstance(data.get('completed'), bool):
            raise ValueError('completed must be true or false')
        with connect_db(self.db_file) as db:
            cursor = db.execute('UPDATE tasks SET completed = ? WHERE id = ?',
                                (int(data['completed']), task_id))
            if not cursor.rowcount:
                return self.json_response({'error': 'Task not found'}, 404)
        self.json_response({'ok': True})

    def delete_record(self, table, record_id):
        if table not in ('tasks', 'events'):
            raise ValueError('Invalid resource')
        with connect_db(self.db_file) as db:
            cursor = db.execute(f'DELETE FROM {table} WHERE id = ?', (record_id,))
            if not cursor.rowcount:
                return self.json_response({'error': 'Record not found'}, 404)
        self.json_response({'ok': True})

    def save_settings(self, data):
        if set(data) - {'home_name', 'theme', 'location_label', 'latitude', 'longitude', 'timezone'}:
            raise ValueError('Unknown setting')
        accepted = {}
        if 'home_name' in data:
            name = str(data['home_name']).strip()
            if not 1 <= len(name) <= 60:
                raise ValueError('Home name must be 1–60 characters')
            accepted['home_name'] = name
        if 'theme' in data:
            theme = str(data['theme']).strip()
            if theme not in ('standard', 'bottomland', 'bottomland-detailed',
                             'skyrim', 'skyrim-keep', 'fallout', 'fallout-retro'):
                raise ValueError('Invalid theme')
            accepted['theme'] = theme
        # Require a single, complete location selection (from city lookup).
        location_keys = {'location_label', 'latitude', 'longitude', 'timezone'}
        if location_keys.intersection(data):
            if not location_keys.issubset(data):
                raise ValueError('Choose a complete location from search results')
            label = str(data['location_label']).strip()
            if not 1 <= len(label) <= 120:
                raise ValueError('Invalid location label')
            try:
                lat = float(data['latitude']); lon = float(data['longitude'])
            except (TypeError, ValueError):
                raise ValueError('Invalid coordinates') from None
            if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                raise ValueError('Invalid coordinates')
            tz = str(data['timezone']).strip()
            if not re.fullmatch(r'[A-Za-z_+\-/]{2,80}', tz):
                raise ValueError('Invalid timezone')
            accepted.update({'location_label': label, 'latitude': str(lat),
                             'longitude': str(lon), 'timezone': tz})
        if not accepted:
            raise ValueError('No settings supplied')
        with connect_db(self.db_file) as db:
            for key, value in accepted.items():
                db.execute('INSERT INTO settings (key, value) VALUES (?, ?) '
                           'ON CONFLICT(key) DO UPDATE SET value = excluded.value', (key, value))
        self.json_response({'ok': True, 'settings': get_settings(self.db_file)})


def make_server(host='127.0.0.1', port=5000, db_file=DB_FILE, weather_service=None):
    initialize_database(db_file)
    handler = type('LocalDashboardHandler', (DashboardHandler,), {
        'db_file': Path(db_file),
        'weather_service': weather_service or WeatherService(),
    })
    return ThreadingHTTPServer((host, port), handler)


def main():
    host = os.environ.get('DASHBOARD_HOST', '127.0.0.1')
    port = int(os.environ.get('DASHBOARD_PORT', '5000'))
    server = make_server(host, port)
    print(f'Hearth dashboard: http://127.0.0.1:{server.server_address[1]}')
    if host not in ('127.0.0.1', 'localhost', '::1'):
        print('LAN mode enabled: do not forward this port to the internet.')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopping dashboard...')
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
